"""Basement Loader's old API, device routing and combined controls, without model I/O."""

import importlib
import sys
import types
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import Mock, patch


LEGACY = dict(diffusion_model_name="model.safetensors", weight_dtype="fp8_e4m3fn",
              diffusion_model_device="cuda:1", clip_name="text.safetensors",
              clip_type="krea2", clip_device="cuda:0", vae_name="vae.safetensors",
              vae_device="cpu")
DEVICES = ["default", "cuda:0", "cuda:1", "cpu"]

# Reference sizes from Aspect Ratio Size. The named buckets aren't exact fractions.
SIZES_1K = {
    "1:1": (1024, 1024), "1:2": (704, 1408), "3:5": (768, 1280),
    "5:3": (1280, 768), "2:1": (1408, 704), "3:1": (1728, 576),
    "1:3": (576, 1728), "9:16": (768, 1344), "16:9": (1344, 768),
    "3:4": (896, 1152), "4:3": (1152, 896), "2:3": (832, 1216),
    "3:2": (1216, 832), "9:21": (640, 1536), "21:9": (1536, 640),
}


class CombinedLoaderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        package = types.ModuleType("combined_loader_test")
        package.__path__ = [str(Path(__file__).resolve().parents[1] / "py")]
        files = {"diffusion_models": [LEGACY["diffusion_model_name"]], "text_encoders": [LEGACY["clip_name"]]}
        modules = {
            package.__name__: package,
            "combined_loader_test.device_utils": types.SimpleNamespace(device_list=lambda: DEVICES,
                                                                       cuda_device_guard=None),
            "folder_paths": types.SimpleNamespace(get_filename_list=files.__getitem__),
            "torch": types.ModuleType("torch"),
            "comfy": None,
            "comfy_execution.graph_utils": types.SimpleNamespace(GraphBuilder=Mock()),
            "nodes": types.SimpleNamespace(NODE_CLASS_MAPPINGS={}),
        }
        with patch.dict(sys.modules, modules):
            cls.module = importlib.import_module("combined_loader_test.diffusion_clip_vae_loader")
        cls.loader = cls.module.BasementLoader

    def setUp(self):
        self.core = types.SimpleNamespace(UNETLoader=Mock(), CLIPLoader=Mock(), VAELoader=Mock(),
                                          NODE_CLASS_MAPPINGS={})
        self.core.CLIPLoader.INPUT_TYPES.return_value = {"required": {"type": (["krea2"],)}}
        self.core.VAELoader.vae_list.return_value = [LEGACY["vae_name"]]
        self.calls = []
        self.device = None

        @contextmanager
        def guard(device):
            self.assertIsNone(self.device)
            self.device = device
            try:
                yield
            finally:
                self.device = None

        def load(kind, *args):
            self.calls.append((kind, self.device, args))
            return (kind,)

        self.core.UNETLoader.return_value.load_unet.side_effect = lambda *args: load("MODEL", *args)
        self.core.CLIPLoader.return_value.load_clip.side_effect = lambda *args: load("CLIP", *args)
        self.core.VAELoader.return_value.load_vae.side_effect = lambda *args: load("VAE", *args)
        self.enterContext(patch.dict(sys.modules, nodes=self.core))
        self.enterContext(patch.object(self.module, "cuda_device_guard", guard))
        self.enterContext(patch.object(self.loader, "RETURN_TYPES", self.loader.RETURN_TYPES))

    def test_preserves_old_slots_and_only_appends_optional_widgets(self):
        schema = self.loader.INPUT_TYPES()
        required, optional = schema["required"], schema["optional"]
        self.assertEqual(list(required), list(LEGACY))
        for key, value in LEGACY.items():
            self.assertIn(value, required[key][0])
        for key in ("diffusion_model_device", "clip_device", "vae_device"):
            self.assertEqual(required[key], (DEVICES, {"default": "cuda:0"}))
        self.assertEqual(list(optional), ["preset", "aspect_ratio", "size", "divisible_by", "batch_size"])
        self.assertEqual(optional["preset"][1]["default"], "detail")
        self.assertEqual(optional["aspect_ratio"][0], list(SIZES_1K))
        self.assertEqual(optional["size"][0], ["1k", "2k", "4k"])
        self.assertEqual(optional["divisible_by"][0], ["none", "8", "16"])
        for key, default in (("aspect_ratio", "1:1"), ("size", "1k"), ("divisible_by", "none")):
            self.assertEqual(optional[key][1]["default"], default)
        self.assertEqual(optional["batch_size"][0], "INT")
        self.assertEqual(optional["batch_size"][1]["default"], 1)
        self.assertEqual(self.loader.FUNCTION, "load_all")
        self.assertEqual(self.loader.RETURN_NAMES, ("MODEL", "CLIP", "VAE", "preset", "width", "height", "batch_size"))
        self.assertEqual(self.loader.RETURN_TYPES, ("MODEL", "CLIP", "VAE", optional["preset"][0], "INT", "INT", "INT"))

    def test_legacy_api_loads_each_component_on_its_own_device(self):
        result = self.loader().load_all(**LEGACY)
        self.assertEqual(result, ("MODEL", "CLIP", "VAE", "detail", 1024, 1024, 1))
        self.assertEqual(self.calls, [
            ("MODEL", "cuda:1", ("model.safetensors", "fp8_e4m3fn")),
            ("CLIP", "cuda:0", ("text.safetensors", "krea2")),
            ("VAE", "cpu", ("vae.safetensors",)),
        ])
        self.assertIsNone(self.device)

    def test_refreshes_preset_choices_from_installed_conditioner(self):
        self.loader.INPUT_TYPES()
        conditioner = Mock()
        self.core.NODE_CLASS_MAPPINGS["ConditioningKrea2Rebalance"] = conditioner
        for choices in (["soft", "detail", "new"], ["soft", "new"]):
            conditioner.INPUT_TYPES.return_value = {"required": {"preset": (choices,)}}
            spec = self.loader.INPUT_TYPES()["optional"]["preset"]
            self.assertEqual(spec[0], choices)
            self.assertEqual(spec[1]["default"], "detail" if "detail" in choices else choices[0])
            self.assertEqual(self.loader.RETURN_TYPES[3], choices)
            self.assertEqual(self.loader().load_all(**LEGACY)[3], spec[1]["default"])
            self.assertEqual(self.loader().load_all(**LEGACY, preset="new")[3], "new")

    def test_all_named_ratios_sizes_and_divisibility_options(self):
        loader = self.loader()
        for ratio, (width, height) in SIZES_1K.items():
            for scale in (1, 2, 4):
                for divisor in ("none", "8", "16"):
                    with self.subTest(ratio=ratio, scale=scale, divisor=divisor):
                        result = loader.load_all(**LEGACY, aspect_ratio=ratio, size=f"{scale}k",
                                                 divisible_by=divisor, batch_size=3)
                        self.assertEqual(result[4:], (width * scale, height * scale, 3))

    def test_rejects_invalid_controls_before_loading_any_weights(self):
        loader = self.loader()
        for options in ({"preset": "unknown"}, {"aspect_ratio": "auto"}, {"size": "8k"},
                        {"divisible_by": "0"}, {"batch_size": 0}, {"batch_size": 4097},
                        {"batch_size": True}, {"batch_size": 1.5}):
            with self.subTest(options=options), self.assertRaises(ValueError):
                loader.load_all(**LEGACY, **options)
        self.assertEqual(self.calls, [])

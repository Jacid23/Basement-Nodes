"""H3 graph expansion, device routing and settings without model I/O."""

import importlib
import sys
import types
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import Mock, patch


WEIGHTS = dict(
    diffusion_model_name="video/minimax_h3_fl2va_pruned_int8_convrot.safetensors",
    weight_dtype="default", diffusion_model_device="cuda:0",
    clip_name="text/qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors", clip_device="cuda:1",
    video_vae_name="minimax/minimax_h3_video_vae_int8_convrot.safetensors", video_vae_device="cuda:1",
    audio_vae_name="minimax/minimax_h3_audio_vae_fp32.safetensors", audio_vae_device="default",
)


class H3LoaderTests(unittest.TestCase):
    def setUp(self):
        package = types.ModuleType("h3_test")
        package.__path__ = [str(Path(__file__).resolve().parents[1] / "py")]
        self.devices = ["default", "cuda:0", "cuda:1", "cpu"]
        files = {
            "diffusion_models": ["other.safetensors", "minimax_h3_fl2va_bf16.safetensors", WEIGHTS["diffusion_model_name"]],
            "text_encoders": ["other.safetensors", WEIGHTS["clip_name"]],
        }
        self.core = types.SimpleNamespace(UNETLoader=Mock(), CLIPLoader=Mock(), VAELoader=Mock())
        self.core.CLIPLoader.INPUT_TYPES.return_value = {"required": {"type": (["minimax"],)}}
        self.core.VAELoader.vae_list.return_value = ["other.safetensors", WEIGHTS["video_vae_name"], WEIGHTS["audio_vae_name"]]
        self.graph = Mock()
        self.graph.node.return_value.out.side_effect = lambda i: ["child", i]
        self.enterContext(patch.dict(sys.modules, {
            package.__name__: package,
            "h3_test.device_utils": types.SimpleNamespace(device_list=lambda: self.devices, cuda_device_guard=self.guard),
            "h3_test.basementui_compare": types.SimpleNamespace(FALLBACK_PRESETS=["detail"], _conditioner_presets=Mock()),
            "folder_paths": types.SimpleNamespace(get_filename_list=files.__getitem__),
            "comfy_execution.graph_utils": types.SimpleNamespace(GraphBuilder=lambda: self.graph),
            "nodes": self.core,
        }))
        self.module = importlib.import_module("h3_test.h3_loader")
        self.loader = self.module.BasementH3Loader()
        self.device = None
        self.calls = []

        def load(*args):
            self.calls.append((self.device, *args))
            return (args[0],)

        self.core.UNETLoader.return_value.load_unet.side_effect = load
        self.core.CLIPLoader.return_value.load_clip.side_effect = load
        self.core.VAELoader.return_value.load_vae.side_effect = load

    @contextmanager
    def guard(self, device):
        self.assertIsNone(self.device)
        self.device = device
        try:
            yield
        finally:
            self.device = None

    def test_widget_order_defaults_and_output_types(self):
        schema = self.loader.INPUT_TYPES()
        self.assertEqual(list(schema["required"]), list(WEIGHTS))
        for key, value in WEIGHTS.items():
            options, attrs = schema["required"][key]
            self.assertEqual(attrs.get("default", options[0]), value)
            self.assertIn(value, options)
        self.assertEqual([spec[1]["default"] for spec in schema["optional"].values()], ["1:1 (Square)", 0.4, 5.0])
        self.assertEqual(self.loader.RETURN_NAMES, ("MODEL", "CLIP", "VIDEO_VAE", "AUDIO_VAE", "width", "height", "length", "fps"))
        self.assertEqual(self.loader.RETURN_TYPES, ("MODEL", "CLIP", "VAE", "VAE", "INT", "INT", "INT", "FLOAT"))

    def test_no_second_gpu_required(self):
        for devices, preferred in [(["default", "cpu"], "default"), (["default", "cuda:0", "cpu"], "cuda:0")]:
            self.devices = devices
            for key, spec in self.loader.INPUT_TYPES()["required"].items():
                if key.endswith("_device"):
                    self.assertEqual(spec[1]["default"], "default" if key == "audio_vae_device" else preferred)
                    self.assertNotIn("cpu", spec[0])

    def test_each_weight_uses_its_own_device_and_minimax_encoder(self):
        result = self.loader.load_all(**{**WEIGHTS, "video_vae_device": "default", "audio_vae_device": "cuda:0"})
        self.assertEqual(self.calls, [
            ("cuda:0", WEIGHTS["diffusion_model_name"], "default"),
            ("cuda:1", WEIGHTS["clip_name"], "minimax"),
            ("default", WEIGHTS["video_vae_name"]),
            ("cuda:0", WEIGHTS["audio_vae_name"]),
        ])
        self.assertIsNone(self.device)
        self.assertEqual(result[:4], tuple(call[1] for call in self.calls))
        self.assertEqual(result[4:], (640, 640, 124, 24.0))

    def test_native_resolution_selector_and_frame_rounding(self):
        expected = [(640, 640), (544, 800), (800, 544), (576, 736), (736, 576), (480, 864), (864, 480), (992, 416)]
        self.assertEqual([self.module._settings(ratio, 0.4, 5)[:2] for ratio in self.module.ASPECT_RATIOS], expected)
        for duration, frames in [(0.1, 5), (0.9375, 22), (0.94, 39), (3, 73), (5, 124), (15, 362)]:
            self.assertEqual(self.module._settings("16:9 (Widescreen)", 1, duration), (1376, 768, frames, 24.0))

    def test_changing_timing_or_size_keeps_same_child_inputs(self):
        for settings in ({"duration": 3}, {"megapixels": 1.0}, {"aspect_ratio": "3:2 (Photo)"}):
            result = self.loader.load_all(**WEIGHTS, **settings, dynprompt=object())
            self.graph.node.assert_called_with("BasementH3Loader", **WEIGHTS)
            self.assertEqual(result["result"][:4], tuple(["child", index] for index in range(4)))
            self.assertNotEqual(result["result"][4:], (640, 640, 124, 24.0))
        self.assertEqual(self.calls, [])
        # The child executes directly even though Comfy injects DYNPROMPT again.
        self.loader.load_all(**self.graph.node.call_args.kwargs, dynprompt=object())
        self.assertEqual(len(self.calls), 4)

    def test_invalid_inputs_and_old_comfy_fail_before_model_loading(self):
        for invalid in ({"aspect_ratio": "1:1"}, {"megapixels": 0}, {"megapixels": float("nan")},
                        {"duration": -1}, {"duration": 16}, {"audio_vae_name": WEIGHTS["video_vae_name"]}):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.loader.load_all(**{**WEIGHTS, **invalid})
        self.core.CLIPLoader.INPUT_TYPES.return_value = {"required": {"type": (["stable_diffusion"],)}}
        with self.assertRaisesRegex(RuntimeError, "MiniMax H3"):
            self.loader.load_all(**WEIGHTS)
        self.assertEqual(self.calls, [])

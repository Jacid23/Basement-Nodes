"""Synthetic Comfy tensors only. No files, model weights or user images are needed."""

from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from types import SimpleNamespace
import unittest

try:
    import torch
except ModuleNotFoundError as exc:
    if exc.name != "torch":
        raise
    raise unittest.SkipTest("Run box reference tests in the ComfyUI environment with PyTorch.") from exc


spec = spec_from_file_location("box_references", Path(__file__).parents[1] / "py" / "box_references.py")
box_references = module_from_spec(spec)
spec.loader.exec_module(box_references)


class Model:
    def __init__(self):
        self.callbacks = []
        self.model = SimpleNamespace(process_latent_in=lambda x: x + 1)

    def clone(self):
        clone = Model()
        clone.callbacks = self.callbacks.copy()
        return clone

    def set_model_sampler_post_cfg_function(self, callback):
        self.callbacks.append(callback)

    def get_model_object(self, name):
        return {
            "model_sampling": SimpleNamespace(percent_to_sigma=lambda p: 1 - p),
            "latent_format": SimpleNamespace(latent_dimensions=3),
        }[name]


class VAE:
    def __init__(self):
        self.sizes = []

    def encode(self, image):
        batch, h, w, _ = image.shape
        self.sizes.append((h, w))
        return image.mean().expand(batch, 16, 1, h // 8, w // 8)


class BoxReferencesTests(unittest.TestCase):
    def setUp(self):
        self.node = box_references.BasementKrea2BoxReferences()
        self.model = Model()
        self.vae = VAE()
        self.inputs = dict(
            model=self.model, enabled=True, strength=0.5, end_percent=0.5, feather=0.0,
            reference_a=torch.zeros(1, 64, 64, 3), reference_b=torch.ones(1, 64, 64, 3),
            vae=self.vae, canvas_width=1024, canvas_height=512,
            bboxes=[[{"x": 0, "y": 0, "width": 512, "height": 512},
                     {"x": 512, "y": 0, "width": 512, "height": 512}]],
        )

    def callback(self, **overrides):
        patched, = self.node.apply(**{**self.inputs, **overrides})
        self.assertIsNot(self.model, patched)
        return patched.callbacks[-1]

    def test_off_is_lazy_and_preserves_model(self):
        for settings in ({"enabled": False}, {"strength": 0}, {"end_percent": 0}):
            opts = dict(enabled=True, strength=0.3, end_percent=0.5)
            opts.update(settings)
            self.assertEqual(self.node.check_lazy_status(**opts), [])
            self.assertIs(self.node.apply(self.model, **opts)[0], self.model)
        pending = self.node.check_lazy_status(enabled=True, strength=0.3, end_percent=0.5, vae=self.vae)
        self.assertEqual(set(pending), set(self.node.LAZY) - {"vae"})
        self.assertEqual(self.node.check_lazy_status(**self.inputs), [])
        self.assertEqual(self.vae.sizes, [])

    def test_still_and_temporal_still_latents(self):
        self.model.callbacks.append("prior")
        callback = self.callback()
        self.assertEqual(self.model.callbacks, ["prior"])
        for shape in ((2, 16, 8, 16), (2, 16, 1, 12, 24)):
            frame = torch.zeros(shape, dtype=torch.float16)
            result = callback({"denoised": frame, "sigma": torch.tensor([1.0, 0.2])})
            self.assertEqual(result.shape, frame.shape)
            self.assertEqual(result.dtype, frame.dtype)
            self.assertTrue((frame == 0).all())
            self.assertTrue((result[0, ..., :shape[-1] // 2] == 0.5).all())
            self.assertTrue((result[0, ..., shape[-1] // 2:] == 1).all())
            self.assertTrue((result[1] == 0).all())
        self.assertEqual(self.vae.sizes, [(64, 64), (64, 64)])

    def test_scaling_preserves_aspect_and_leaves_outside_untouched(self):
        callback = self.callback(reference_a=torch.zeros(1, 64, 128, 3))
        frame = torch.full((1, 16, 1, 16, 32), -1.0)
        result = callback({"denoised": frame, "sigma": 0.75})
        self.assertTrue((result[..., :4, :16] == -1).all())
        self.assertTrue((result[..., 4:12, :16] == 0).all())
        self.assertTrue((result[..., 12:, :16] == -1).all())
        self.assertTrue((callback({"denoised": frame, "sigma": 0.25}) == frame).all())

    def test_overlap_and_feather(self):
        first = self.inputs["bboxes"][0][0]
        callback = self.callback(bboxes=[[first, first]], feather=0.25)
        result = callback({"denoised": torch.zeros(1, 16, 16, 32), "sigma": 1})
        self.assertAlmostEqual(result[0, 0, 8, 8].item(), 0.75)
        self.assertLess(result[0, 0, 0, 8].item(), 0.75)
        self.assertTrue((result[..., 16:] == 0).all())

    def test_bad_inputs_fail_clearly(self):
        with self.assertRaisesRegex(ValueError, "two boxes"):
            self.callback(bboxes=[[]])
        with self.assertRaisesRegex(ValueError, "box B"):
            self.callback(reference_b=None)
        with self.assertRaisesRegex(ValueError, "single-frame"):
            self.callback()({"denoised": torch.zeros(1, 16, 2, 8, 16), "sigma": 1})
        with self.assertRaisesRegex(ValueError, "16 latent channels"):
            self.callback()({"denoised": torch.zeros(1, 4, 8, 16), "sigma": 1})


if __name__ == "__main__":
    unittest.main()

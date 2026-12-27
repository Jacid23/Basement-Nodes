"""File-name resolution tests. No image decoder, model loader or ComfyUI required."""

import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


spec = importlib.util.spec_from_file_location(
    "thumbnail_sources", Path(__file__).resolve().parents[1] / "py/thumbnail_sources.py")
sources = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sources)


def touch(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch()
    return path


class ThumbnailSourceTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.root = self.base / "thumbnails"
        self.models = self.base / "models"

    def link(self, link, destination):
        link.parent.mkdir(parents=True, exist_ok=True)
        try:
            link.symlink_to(destination, target_is_directory=destination.is_dir())
        except OSError as error:
            self.skipTest(f"Symlink creation unavailable: {error}")

    def test_dedicated_tree_supports_both_separators_and_model_suffixes(self):
        weight = touch(self.models / "styles" / "ink.v2.safetensors")
        art = touch(self.root / "loras" / "styles" / "ink.v2.safetensors.png")
        touch(self.root / "loras" / "ink.v2.preview.png")
        touch(self.root / "diffusion_models" / "styles" / "ink.v2.preview.png")
        with patch.object(Path, "open", side_effect=AssertionError("Reading a file")), \
                patch.object(Path, "rglob", side_effect=AssertionError("Walking the library")):
            for name in ("styles/ink.v2.safetensors", r"styles\ink.v2.safetensors"):
                self.assertEqual(sources.find_thumbnail(self.root, "loras", name, str(weight)), art)

    def test_uses_existing_suffix_priority_and_sees_replacements(self):
        weight = touch(self.models / "model.gguf")
        folder = self.root / "diffusion_models"
        choices = [touch(folder / ("model" + suffix)) for suffix in sources._IMG_SUFFIXES]
        for image in choices:
            self.assertEqual(sources.find_thumbnail(self.root, "diffusion_models", weight.name, str(weight)), image)
            image.unlink()
        self.assertIsNone(sources.find_thumbnail(self.root, "diffusion_models", weight.name, str(weight)))

    def test_no_registered_model_or_no_specific_match(self):
        weight = touch(self.models / "second" / "ink.safetensors")
        touch(self.root / "loras" / "first" / "ink.png")
        self.assertIsNone(sources.find_thumbnail(self.root, "loras", "first/ink.safetensors", None))
        self.assertIsNone(sources.find_thumbnail(self.root, "loras", "second/ink.safetensors", str(weight)))
        self.assertIsNone(sources.find_thumbnail(self.root, "loras", "first/ink.safetensors", "relative"))
        self.assertIsNone(sources.find_thumbnail(self.root, "loras", "first/ink.safetensors", str(weight.with_name("x.pt"))))

    def test_rejects_untrusted_names_before_any_lookup(self):
        weight = touch(self.models / "ink.pt")
        with patch.object(Path, "lstat", side_effect=AssertionError("Invalid input reached filesystem")):
            for name in ("", "/ink.pt", r"\ink.pt", "../ink.pt", "a/../ink.pt", "./ink.pt",
                         "C:/ink.pt", "C:ink.pt", "nul/ink.pt", "x//ink.pt", "a./ink.pt",
                         "x /ink.pt", "x\0/ink.pt", "x:stream/ink.pt", r"\\host\share\ink.pt"):
                self.assertIsNone(sources.find_thumbnail(self.root, "loras", name, str(weight)))
            self.assertIsNone(sources.find_thumbnail(self.root, "../models", weight.name, str(weight)))

    def test_linked_model_mount_and_deeper_training_registration(self):
        for mount, inner in (("Library", Path()), ("Training", Path("outputs/Krea2"))):
            real = self.base / "shared" / mount
            weight = touch(real / inner / "styles" / "ink.pt")
            image = touch(weight.with_suffix(".webp"))
            self.link(self.root / "loras" / mount, real)
            self.link(self.models / mount, real / inner)
            name = mount + "/styles/ink.pt"
            self.assertEqual(sources.find_thumbnail(self.root, "loras", name, str(self.models / name)), image)

    def test_rejects_unrelated_mount_and_nested_or_file_links(self):
        external = touch(self.base / "outside" / "ink.png")
        weight = touch(self.models / "ink.pt")
        folder = self.root / "loras"
        self.link(folder / "Mount", external.parent)
        self.link(folder / "sub" / "nested", external.parent)
        self.link(folder / "sub" / "ink.png", external)
        for name in ("Mount/ink.pt", "sub/nested/ink.pt", "sub/ink.pt"):
            self.assertIsNone(sources.find_thumbnail(self.root, "loras", name, str(weight)))


if __name__ == "__main__":
    unittest.main()

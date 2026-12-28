"""Check reader and comparison-folder boundaries with synthetic files."""

import importlib
import json
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from PIL import Image


class SafeReaderTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for folder in ("input", "output", "temp", "stories", "config"):
            (self.base / folder).mkdir()

        def annotated(name):
            for kind in ("input", "output", "temp"):
                suffix = f" [{kind}]"
                if name.endswith(suffix):
                    return name[:-len(suffix)], str(self.base / kind)
            return name, None

        paths = types.SimpleNamespace(
            base_path=str(self.base),
            annotated_filepath=annotated,
            get_input_directory=lambda: str(self.base / "input"),
            get_output_directory=lambda: str(self.base / "output"),
            get_temp_directory=lambda: str(self.base / "temp"),
        )
        package = types.ModuleType("safe_readers_test")
        package.__path__ = [str(Path(__file__).resolve().parents[1] / "py")]
        self.enterContext(patch.dict(sys.modules, {
            package.__name__: package, "folder_paths": paths,
            "torch": types.SimpleNamespace(from_numpy=np.asarray),
        }))
        self.reader = importlib.import_module("safe_readers_test.recipe_reader")
        self.story = importlib.import_module("safe_readers_test.story_loader")
        self.compare = importlib.import_module("safe_readers_test.basementui_compare")
        self.story.STORY_DIR = self.base / "stories"
        self.enterContext(patch.object(self.reader.shutil, "which", return_value=None))
        self.enterContext(patch.dict(os.environ, LOCALAPPDATA=str(self.base)))

    def test_story_and_cache_use_only_listed_markdown(self):
        story = self.story.STORY_DIR / "01 - Intro.md"
        story.write_text("### 1. Start\n**Aspect ratio:** 1:1\n> Hello\n", encoding="utf-8")
        (self.story.STORY_DIR / "02 - Folder.md").mkdir()
        (self.story.STORY_DIR / "_notes.md").write_text("Notes", encoding="utf-8")
        self.assertEqual(self.story.story_files(), [story.name])
        self.assertEqual(self.story.load_shots(story.name, "")[0]["prompt"], "Hello")
        changed = self.story.BasementStoryLoader.IS_CHANGED
        original = changed(story.name, 1, "", 0)
        story.write_text("Edited", encoding="utf-8")
        self.assertNotEqual(original, changed(story.name, 1, "", 0))
        for invalid in (str(story), "_notes.md", "02 - Folder.md", "01/sub.md", "01.txt"):
            with self.subTest(invalid=invalid):
                with self.assertRaises((FileNotFoundError, ValueError)) as error:
                    self.story.load_shots(invalid, "")
                self.assertNotIn(str(self.base), str(error.exception))
                self.assertEqual(changed(invalid, 1, "", 0), "|1||0")

    def test_comfy_images_keep_relative_preview_only(self):
        for kind in ("input", "output", "temp"):
            path = self.base / kind / "gallery" / "test.png"
            path.parent.mkdir()
            Image.new("RGB", (8, 8)).save(path)
            name = f"gallery/test.png [{kind}]"
            self.assertEqual(self.reader.resolve_metadata_image(name), path)
            if kind == "input":
                self.assertEqual(self.reader.resolve_metadata_image("gallery/test.png"), path)
            response = self.reader.viewer_image(name)
            self.assertEqual(response["preview"]["images"], [
                {"type": kind, "filename": path.name, "subfolder": "gallery"}
            ])
            self.assertEqual(response["items"][0]["files"], {"png": path.name})
            self.assertNotIn(str(self.base), str(response))

    def test_metadata_requires_supported_content_in_a_comfy_folder(self):
        root = self.base / "input"
        (root / "unreadable.png").write_text("Test", encoding="utf-8")
        Image.new("RGB", (8, 8)).save(root / "wrong.jpg", format="PNG")
        Image.new("RGB", (8, 8)).save(root / "wrong.txt", format="PNG")
        with patch.object(self.reader, "read_recipe") as recipe:
            for name in ("unreadable.png", "wrong.jpg", "wrong.txt", "missing.png",
                         str(root / "wrong.jpg"), "../other.png [output]"):
                with self.subTest(name=name), self.assertRaises(ValueError) as error:
                    self.reader.viewer_image(name)
                self.assertNotIn(str(self.base), str(error.exception))
            recipe.assert_not_called()

    def test_compare_sheet_writes_only_to_approved_outputs(self):
        node = self.compare.BasementUICompareSheet()
        default = node.INPUT_TYPES()["required"]["folder"][1]["default"]
        self.assertEqual(default, "Compare/compare")
        approved = self.base / "approved"
        (self.base / "config" / "basement_paths.json").write_text(
            json.dumps({"outputs": [str(approved)]}), encoding="utf-8")
        with self.assertRaises(ValueError):
            node.collect(str(self.base / "other"), 1, 128)
        self.assertFalse((self.base / "other").exists())
        for folder, target in [(default, self.base / "output" / default), (str(approved), approved)]:
            with patch.object(self.compare, "_to_pil", return_value=Image.new("RGB", (8, 8))):
                result = node.collect(folder, 2, 128, image_1=[object()], label_1="Test")
            self.assertTrue((target / "Test__s2.png").is_file())
            self.assertTrue((target / "contact_sheet.png").is_file())
            self.assertEqual(result["ui"]["text"], ["contact_sheet.png"])

"""Exercise server-approved roots and registered weights with temporary files."""

import importlib.util
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import Mock, patch


spec = importlib.util.spec_from_file_location("safe_paths_test", Path(__file__).resolve().parents[1] / "py" / "safe_paths.py")
paths = importlib.util.module_from_spec(spec)
spec.loader.exec_module(paths)


class SafePathTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.config = self.base / "config" / "basement_paths.json"
        self.config.parent.mkdir()
        self.output = self.base / "output"
        self.output.mkdir()
        self.models = self.base / "models"
        self.models.mkdir()
        self.folders = types.SimpleNamespace(
            base_path=str(self.base),
            get_output_directory=lambda: str(self.output),
            supported_pt_extensions={".safetensors"},
            get_folder_paths=lambda kind: [str(self.models)],
            get_full_path=Mock(return_value=None),
        )
        self.enterContext(patch.dict(sys.modules, folder_paths=self.folders))

    def test_relative_and_absolute_destinations(self):
        self.assertEqual(paths.output_roots(), (self.output,))
        self.assertEqual(paths.output_folder("."), self.output)
        for choice in ("sets/day", r"sets\day", self.output / "sets/day"):
            self.assertEqual(paths.output_folder(choice), self.output / "sets/day")
        extra = self.base / "render library"
        self.config.write_text(json.dumps({"outputs": [str(extra)], "libraries": [str(self.models)]}), encoding="utf-8-sig")
        self.assertEqual(paths.output_roots(), (self.output, extra))
        self.assertEqual(paths.output_folder(extra / "set"), extra / "set")
        self.assertEqual(paths.configured_roots("libraries"), (self.models,))
        with self.assertRaises(ValueError):
            paths.output_folder(self.models)

    def test_reject_nonportable_or_unapproved_destinations(self):
        for raw in ("../other", "nested/../other", r"C:relative", r"\rooted", "/rooted",
                    "CON.png", "nested/AUX", "NUL", "folder.", "nested/invalid ", "a:b", "x\nname"):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                paths.child_path(self.output, raw)
        for raw in (self.base / "output-copy", self.base / "output2" / "set", r"C:relative", "../outside"):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                paths.output_folder(raw)

    def test_invalid_configuration_cannot_grant_access(self):
        for raw in ("{", "[]", '{"unknown":[]}', '{"outputs":"folder"}',
                    '{"outputs":["relative"]}', '{"outputs":[null]}'):
            self.config.write_text(raw, encoding="utf-8")
            with self.subTest(raw=raw), self.assertRaises(ValueError) as error:
                paths.output_folder("set")
            self.assertNotIn(str(self.base), str(error.exception))

    def weight(self, name):
        return paths.registered_weight(self.folders, ("diffusion_models",), name)

    def test_registered_weights_match_category_root_and_relative_name(self):
        subfolder = self.models / "set"
        subfolder.mkdir()
        for filename in ("first.safetensors", "second.gguf"):
            model = subfolder / filename
            model.touch()
            self.folders.get_full_path.return_value = str(model)
            self.assertEqual(self.weight(f"set/{filename}"), str(model.resolve()))
            self.assertEqual(self.weight(fr"set\{filename}"), str(model.resolve()))
            self.assertIsNone(self.weight(filename))
            self.assertIsNone(self.weight("set/missing.safetensors"))
        sibling = self.base / "models-copy" / "first.safetensors"
        sibling.parent.mkdir()
        sibling.touch()
        self.folders.get_full_path.return_value = str(sibling)
        self.assertIsNone(self.weight(sibling.name))
        self.folders.get_full_path.return_value = str(self.models / "missing.safetensors")
        self.assertIsNone(self.weight("missing.safetensors"))

    def test_invalid_model_names_do_not_reach_the_registry(self):
        for name in (None, "", "notes.txt", r"C:example.gguf", "LPT1.safetensors",
                     "/rooted.gguf", "../example.gguf", "sub//example.gguf"):
            with self.subTest(name=name):
                self.assertIsNone(self.weight(name))
        self.folders.get_full_path.assert_not_called()

    def test_links_cannot_extend_approved_roots(self):
        other = self.base / "other"
        other.mkdir()
        model = other / "example.safetensors"
        model.touch()
        nested = self.output / "set"
        nested.mkdir()
        try:
            (nested / "link").symlink_to(other, target_is_directory=True)
            (self.models / model.name).symlink_to(model)
        except (OSError, NotImplementedError) as error:
            self.skipTest(f"Symbolic links unavailable on test volume ({type(error).__name__})")
        with self.assertRaises(ValueError):
            paths.output_folder("set/link/child")
        self.folders.get_full_path.return_value = str(self.models / model.name)
        self.assertIsNone(self.weight(model.name))

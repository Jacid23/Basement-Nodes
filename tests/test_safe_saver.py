"""Exercise the Image Saver against a disposable, server-owned output tree."""

import importlib
import json
from pathlib import Path
import sys
import tempfile
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from aiohttp import web
from multidict import CIMultiDict
import numpy as np
from PIL import Image


class SafeSaverTests(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        package = ModuleType("safe_save_test")
        package.__path__ = [str(Path(__file__).resolve().parents[1] / "py")]
        routes = web.RouteTableDef()
        server = SimpleNamespace(PromptServer=SimpleNamespace(instance=SimpleNamespace(routes=routes)))
        cls.folders = SimpleNamespace()
        cls.enterClassContext(patch.dict(sys.modules, safe_save_test=package, folder_paths=cls.folders, server=server))
        cls.module = importlib.import_module("safe_save_test.basementui_save")
        cls.routes = {route.path: route.handler for route in routes}

    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.output = self.base / "output"
        self.output.mkdir()
        self.folders.base_path = str(self.base)
        self.folders.get_output_directory = lambda: str(self.output)
        self.enterContext(patch.object(self.module, "_lora_manager", return_value=None))
        self.enterContext(patch.object(self.module, "FINGERPRINT_DB", self.base / "fingerprints.db"))
        self.saver = self.module.BasementUISave()
        pixels = Mock()
        pixels.cpu.return_value.numpy.return_value = np.zeros((4, 4, 3), dtype=np.float32)
        self.images = Mock(shape=(1, 4, 4, 3), __iter__=lambda _: iter([pixels]))

    def allow_output(self, location):
        config = self.base / "config" / "basement_paths.json"
        config.parent.mkdir(exist_ok=True)
        config.write_text(json.dumps({"outputs": [str(location)]}), encoding="utf-8")

    async def request(self, endpoint, path="", local=True, header=True):
        headers = CIMultiDict({"Host": "localhost"})
        if header:
            headers["X-Basement-Scene"] = "1"
        peer = ("127.0.0.1" if local else "192.0.2.1", 1234)
        request = SimpleNamespace(
            headers=headers, scheme="http", transport=SimpleNamespace(get_extra_info=lambda _: peer),
            rel_url=SimpleNamespace(query={"path" if endpoint == "browse" else "root": str(path)}))
        response = await self.routes["/basementui/" + endpoint](request)
        return response.status, json.loads(response.body)

    def test_relative_default_nested_category_and_duplicate_handling(self):
        schema = self.saver.INPUT_TYPES()["required"]
        self.assertEqual(schema["save_folder"][0], "BASEMENT_FOLDER")
        self.assertEqual(schema["save_folder"][1]["default"], "BasementUI")
        for name in ("sample", "sample--DUPLICATE1"):
            result = self.saver.save(images=self.images, category="Art/Portrait", file_name="sample")
            self.assertEqual(result[4], name)
            self.assertTrue((self.output / "BasementUI" / "Art" / "Portrait" / (name + ".png")).is_file())
        self.assertEqual(self.saver.INPUT_TYPES()["required"]["category"][0], ["Uncategorized"])

    def test_generated_and_chained_files_round_trip_without_staging_artifacts(self):
        for fmt in ("png", "webp", "jpeg"):
            with self.subTest(fmt=fmt):
                result = self.saver.save(images=self.images, file_format=fmt, metadata="normalized")
                self.assertTrue(result[4].startswith("G2_"))
                child = self.saver.save(images=self.images, meta_info=result[3], file_format=fmt,
                                        metadata="title + tags", filename_suffix=".copy")
                self.assertEqual(child[4], result[4] + ".copy")
                for entry in (result, child):
                    with Image.open(entry[3][0]["files"][fmt]) as image:
                        image.load()
                        self.assertEqual(image.format, fmt.upper())
                        self.assertEqual(image.size, (4, 4))
        self.assertFalse(list(self.output.rglob(".pending-*")))

    def test_failed_write_cleans_up_staging_file(self):
        with patch.object(self.module, "_write", side_effect=OSError("write failed")), \
                self.assertRaisesRegex(OSError, "write failed"):
            self.saver.save(images=self.images, file_name="demo")
        self.assertFalse(list(self.output.rglob("*.png")))

    def test_checked_paths_for_direct_and_chained_saves(self):
        outside = self.base / "other"
        self.assertIsNot(self.saver.VALIDATE_INPUTS("Art", str(outside), {"images": "IMAGE"}), True)
        for fields in ({"save_folder": str(outside)}, {"category": "../other"}, {"file_name": "sub/leaf"},
                       {"filename_prefix": "sub/"}, {"filename_suffix": r"\sub"},
                       {"meta_info": [{"category": str(outside), "name": "copy"}]},
                       {"meta_info": [{"category": "Art", "name": r"sub\copy"}]}):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                self.saver.save(images=self.images, **fields)
        self.assertFalse(outside.exists())
        self.assertFalse(list(self.output.rglob("*.png")))

    def test_approved_legacy_folder_keeps_sibling_tags_and_categories(self):
        library = self.base / "library"
        originals = library / "originals"
        image_dir = library / "images" / "Art"
        image_dir.mkdir(parents=True)
        (image_dir / "tag.txt").write_text("Demo\n# comment\nTest\n", encoding="utf-8")
        self.allow_output(library)
        self.assertEqual(self.module.library_categories(originals), ["Uncategorized", "Art"])
        self.assertIs(self.saver.VALIDATE_INPUTS("Art", str(originals), {"images": "IMAGE"}), True)
        result = self.saver.save(images=self.images, save_folder=str(originals), category="Art", file_name="demo")
        self.assertEqual(result[7], "Demo\nTest")
        self.assertTrue((originals / "Art" / "demo.png").is_file())

    def test_unapproved_sibling_never_supplies_tags_or_categories(self):
        sibling = self.base / "images" / "Art"
        sibling.mkdir(parents=True)
        (sibling / "tag.txt").write_text("unapproved", encoding="utf-8")
        self.assertEqual(self.module.library_categories(self.output), ["Uncategorized"])
        result = self.saver.save(images=self.images, save_folder=".", category="Art", file_name="demo")
        self.assertEqual(result[7], "Art")

    def test_linked_tag_is_neither_listed_nor_read(self):
        category = self.output / "Art"
        category.mkdir()
        source = self.base / "other.txt"
        source.write_text("unapproved", encoding="utf-8")
        try:
            (category / "tag.txt").hardlink_to(source)
        except OSError:
            self.skipTest("Hard links unavailable on this filesystem")
        self.assertEqual(self.module.library_categories(self.output), ["Uncategorized"])
        with self.assertRaises(ValueError):
            self.saver.save(images=self.images, save_folder=".", category="Art", file_name="demo")

    async def test_folder_endpoints_restrict_browsing_and_never_echo_refused_paths(self):
        for endpoint in ("browse", "categories"):
            for local, header, status in ((False, True, 403), (True, False, 403), (True, True, 400)):
                with self.subTest(endpoint=endpoint, local=local, header=header):
                    code, data = await self.request(endpoint, self.base, local, header)
                    self.assertEqual(code, status)
                    self.assertNotIn(str(self.base), data["error"])

    async def test_folder_picker_stops_at_approved_roots(self):
        extra = self.base / "library"
        (extra / "Art").mkdir(parents=True)
        (extra / "Art" / "tag.txt").write_text("print", encoding="utf-8")
        self.allow_output(extra)
        code, data = await self.request("browse")
        self.assertEqual(code, 200)
        self.assertEqual(data, {"path": "", "parent": None, "folders": [str(self.output), str(extra)]})
        code, data = await self.request("browse", extra)
        self.assertEqual(data, {"path": str(extra), "parent": "", "folders": ["Art"]})
        code, data = await self.request("categories", extra)
        self.assertEqual(data, {"categories": ["Uncategorized", "Art"]})

    def test_viewer_validates_before_reading_and_hides_folders(self):
        viewer = self.module.BasementUIMetaViewer()
        with patch.object(self.module, "resolve_metadata_image", side_effect=ValueError), \
                patch.object(self.module, "read_recipe") as read, self.assertRaises(ValueError):
            viewer.show(image="unavailable.png")
        read.assert_not_called()
        selected = self.output / "example.png"
        Image.new("RGB", (8, 8)).save(selected)
        with patch.object(self.module, "resolve_metadata_image", return_value=selected):
            result = viewer.show(image="example.png")
        self.assertEqual(result["result"][-1], "png: example.png")
        item = json.loads(result["ui"]["basementui_meta"][0])
        self.assertEqual(item["files"], {"png": "example.png"})

import importlib.util
import json
import os
import sys
import tempfile
import types
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from PIL import Image, PngImagePlugin


PACK = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("visual_selectors", PACK / "py/visual_selectors.py")
visual = importlib.util.module_from_spec(spec)
spec.loader.exec_module(visual)


def write_card(path, field="location", label="Beach", text="On a sandy shore.", group="General"):
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (640, 320)).save(path, pnginfo=visual.card_info(field, label, group, text))
    return path


class SelectorTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch.object(visual, "LIBRARY_CONFIG", self.root / "prompt_library.json"))
        self.enterContext(patch.dict(os.environ, BASEMENT_VISUAL_ROOT=str(self.root)))
        self.enterContext(patch.object(visual, "_cache", None))

    def test_line_library_limits_reads_and_separates_choice_folders(self):
        self.enterContext(patch.dict(os.environ, BASEMENT_VISUAL_ROOT="", BASEMENT_THUMBNAIL_ROOT=str(self.root)))
        for folder in ("loras", "diffusion_models", "Basement Thumbnails", ".archive", "Basement Framing", "_old"):
            write_card(self.root / folder / "Ignored.png")
        groups = [f"Line 3 - Line 6/Characters/{version}/Male/Body/Hair Color" for version in ("SFW", "NSFW")]
        for group in groups:
            write_card(self.root / group / "Red.png", "custom", "Red", "Ginger", "Hair Color")
        (self.root / "Line 2" / "Scene").mkdir(parents=True)
        empty = self.root / groups[0] / "Unfinished.png"
        Image.new("RGB", (32, 32)).save(empty)
        cat = visual.load_catalog()
        self.assertIn("Line 2/Scene", cat.folders)
        self.assertCountEqual([i["group"] for i in cat.items], groups)
        self.assertEqual(len(cat.uncaptioned), 1)
        self.assertEqual(cat.warnings, [])
        info = PngImagePlugin.PngInfo()
        info.add_itxt("Comment", "Auburn hair.")
        Image.new("RGB", (32, 32)).save(empty, pnginfo=info)
        cat = visual.load_catalog()
        self.assertFalse(cat.uncaptioned)
        self.assertEqual(cat.choices["custom"][json.dumps([groups[0], "Unfinished"], separators=(",", ":"))],
                         "Auburn hair.")
        (self.root / "Line 10" / "Extra").mkdir(parents=True)
        self.assertIn("Line 10/Extra", visual.load_catalog().folders)
        self.assertLess(visual._folder_order("Line 7/Location"), visual._folder_order("Line 10/Extra"))

    def test_line_comment_formats_and_override(self):
        self.enterContext(patch.dict(os.environ, BASEMENT_VISUAL_ROOT="", BASEMENT_THUMBNAIL_ROOT=str(self.root)))
        folder = self.root / "Line 1" / "Camera Framing"
        folder.mkdir(parents=True)
        exif = Image.Exif()
        exif[0x8769] = {0x9286: b"UNICODE\0" + "A café.".encode("utf-16-be")}
        Image.new("RGB", (24, 24)).save(folder / "Wide.webp", exif=exif)
        self.assertEqual(visual.load_catalog().choices["framing"]["Wide"], "A café.")
        with patch.dict(os.environ, BASEMENT_VISUAL_ROOT=str(self.root / "Elsewhere")):
            self.assertFalse(visual.load_catalog().items)
            self.assertFalse(visual.uses_lines(self.root))

    def test_inputs_and_exact_empty_passthrough(self):
        for node, fields in [
            (visual.BasementCameraLighting(), ["framing", "camera_angle", "composition", "lighting"]),
            (visual.BasementLocation(), ["location"]),
            (visual.BasementSceneLoader(), ["framing", "camera_angle", "composition", "lighting", "location"]),
        ]:
            inputs = node.INPUT_TYPES()
            self.assertEqual(list(inputs["required"]), fields)
            for choices, config in inputs["required"].values():
                self.assertEqual(choices[0], "None")
                self.assertEqual(config["default"], "None")
            self.assertEqual(list(inputs["optional"]), ["prompt", "saved_options"])
            self.assertEqual(inputs["optional"]["prompt"], ("STRING", {"forceInput": True}))
            self.assertEqual(inputs["optional"]["saved_options"], ("STRING", {"default": "{}"}))
            for prompt in ("", "   unfinished,  \n"):
                output = getattr(node, node.FUNCTION)(*(["None"] * len(fields)), prompt=prompt)
                self.assertEqual(output, (prompt,) + ("",) * (len(node.RETURN_NAMES) - 1))
            self.assertIs(node.VALIDATE_INPUTS(**dict.fromkeys(fields, "None")), True)

    def test_combined_matches_legacy_chain(self):
        labels = ["wide shot", "low angle", "symmetry", "soft light"]
        for field, label in zip(visual.CAMERA_FIELDS, labels):
            write_card(self.root / f"{field}.png", field, label, label)
        write_card(self.root / "Scenes" / "General" / "Beach.png")
        scene, location = visual.BasementLocation().compose("Beach", "Ocean waves!")
        combined = visual.BasementSceneLoader().compose(*labels, "Beach", "Ocean waves!")
        self.assertEqual(combined, (*visual.BasementCameraLighting().compose(*labels, scene), location))
        self.assertEqual(combined, ("wide shot, low angle, symmetry. soft light. Ocean waves! On a sandy shore.",
                                    "wide shot, low angle, symmetry", "soft light", "On a sandy shore."))

    def test_detailed_frame_followed_by_short_angle_and_composition(self):
        description = "Wide full-body shot from a distance. Show both feet completely."
        write_card(self.root / "full.png", "framing", "Full", description, "Detailed")
        write_card(self.root / "eye.png", "camera_angle", "Eye", "eye level")
        write_card(self.root / "thirds.png", "composition", "Thirds", "rule of thirds")
        prompt, camera, _, _ = visual.BasementSceneLoader().compose(
            "Full", "Eye", "Thirds", "None", "None", "Walking on a beach.")
        self.assertEqual(camera, description + " eye level, rule of thirds")
        self.assertEqual(prompt, camera + ". Walking on a beach.")

    def test_snapshot_and_source_precedence(self):
        node = visual.BasementSceneLoader()
        selected = dict.fromkeys(visual.PROMPT_FIELDS, "None")
        selected.update(location="Beach", framing="Close")
        snapshot = json.dumps({"location": {"value": "Beach", "text": "Saved view."},
                               "framing": {"value": "Close", "text": "Tight framing"}})
        self.assertIs(node.VALIDATE_INPUTS(**selected, saved_options=snapshot), True)
        self.assertEqual(node.compose(**selected, saved_options=snapshot)[0], "Tight framing. Saved view.")
        self.assertEqual(visual.BasementLocation().compose("Beach", saved_options=snapshot)[1], "Saved view.")
        self.assertEqual(visual.BasementCameraLighting().compose("Close", "None", "None", "None",
                                                                 saved_options=snapshot)[1], "Tight framing")
        old = node.IS_CHANGED(**selected)
        path = write_card(self.root / "Beach.png")
        self.assertNotEqual(node.IS_CHANGED(**selected), old)
        self.assertEqual(node.compose(**selected, saved_options=snapshot)[-1], "On a sandy shore.")
        path.unlink()
        self.assertEqual(node.compose(**selected, saved_options=snapshot)[-1], "Saved view.")
        self.assertEqual(node.IS_CHANGED(**selected), old)
        for bad in ("[]", "broken", "{}", '{"location":{"value":"Other","text":"Old"}}'):
            self.assertIsInstance(visual.BasementLocation.VALIDATE_INPUTS(location="Beach", saved_options=bad), str)
            with self.assertRaises(ValueError):
                visual.BasementLocation().compose("Beach", saved_options=bad)

    def test_nested_png_metadata_and_incremental_refresh(self):
        path = write_card(self.root / "scènes" / "Café.PNG", label="Café", text="In Montréal.")
        with Image.open(path) as image:
            self.assertEqual(set(image.info), {"BasementPrompt"})
            self.assertIsInstance(image.info["BasementPrompt"], PngImagePlugin.iTXt)
            self.assertEqual(json.loads(image.info["BasementPrompt"])["version"], 1)
        with patch.object(visual, "_read", wraps=visual._read) as read:
            first = visual.load_catalog()
            self.assertIs(visual.load_catalog(), first)
            self.assertEqual(first.items[0]["folder"], "scènes")
            self.assertEqual(first.items[0]["text"], "In Montréal.")
            write_card(self.root / "second.png", label="City")
            self.assertEqual(len(visual.load_catalog().items), 2)
            self.assertEqual(read.call_count, 2)
            write_card(path, label="Café", text="Under a blue sky.")
            self.assertEqual(visual.load_catalog().choices["location"]["Café"], "Under a blue sky.")
            self.assertEqual(read.call_count, 3)

    def test_archive_and_non_cards_never_become_choices(self):
        write_card(self.root / ".archive" / "hidden.png", label="Hidden")
        write_card(self.root / "valid.png")
        write_card(self.root / "duplicate.png", label="beach")
        Image.new("RGB", (16, 16)).save(self.root / "ignored.webp")
        Image.new("RGB", (16, 16)).save(self.root / "plain.png")
        (self.root / "invalid.png").write_bytes(b"broken")
        catalog = visual.load_catalog()
        self.assertEqual(len(catalog.items), 1)
        self.assertEqual(catalog.skipped, 3)
        self.assertNotIn(str(self.root), str(catalog.warnings))
        for field, label in (("location", "None"), ("other", "Name"), ("framing", " ")):
            with self.assertRaises(ValueError):
                visual.card_info(field, label, "General", "Sample")

    def test_offline_root_keeps_saved_workflows_usable(self):
        missing = self.root / "absent"
        saved = json.dumps({"location": {"value": "Offline", "text": "Near a lake."}})
        with patch.dict(os.environ, BASEMENT_VISUAL_ROOT=str(missing)):
            catalog = visual.load_catalog()
            self.assertEqual(catalog.skipped, 0)
            self.assertTrue(catalog.warnings)
            self.assertEqual(visual.BasementLocation().compose("Offline", saved_options=saved)[1], "Near a lake.")
            self.assertFalse(missing.exists())

    def test_reject_hardlinks(self):
        path = write_card(self.root / "sample.png")
        os.link(path, self.root / "linked.png")
        self.assertFalse(visual.load_catalog().items)

    def test_reject_symlinked_folder_and_file(self):
        private = write_card(self.root / ".archive" / "sample.png")
        try:
            (self.root / "folder").symlink_to(private.parent, target_is_directory=True)
            (self.root / "linked.png").symlink_to(private)
        except OSError:
            self.skipTest("No symlink privileges")
        self.assertFalse(visual.load_catalog().items)


class ThumbnailTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch.dict(os.environ, BASEMENT_VISUAL_ROOT=str(self.root)))
        self.enterContext(patch.object(visual, "_cache", None))
        routes = web.RouteTableDef()
        server = types.SimpleNamespace(PromptServer=types.SimpleNamespace(instance=types.SimpleNamespace(routes=routes)))
        with patch.dict(sys.modules, server=server):
            visual.register_routes()
        app = web.Application()
        app.add_routes(routes)
        self.client = TestClient(TestServer(app))
        await self.client.start_server()
        self.addAsyncCleanup(self.client.close)

    async def catalog(self):
        response = await self.client.get("/basement/visual-catalog")
        return await response.json()

    async def test_skipped_file_names_are_private(self):
        for name in ("not-a-card.png", "unrelated-photo.png"):
            Image.new("RGB", (16, 16)).save(self.root / name)
        result = await self.catalog()
        self.assertEqual(result["skipped"], 2)
        self.assertEqual(result["warnings"], ["Invalid prompt card"])
        self.assertNotIn(".png", json.dumps(result))

    async def test_refresh_and_opaque_ids(self):
        self.assertEqual(await self.catalog(), {"items": [], "warnings": [], "skipped": 0})
        path = write_card(self.root / "card.png")
        item, = (await self.catalog())["items"]
        self.assertEqual(set(item), {"field", "label", "value", "group", "text", "thumb", "folder"})
        self.assertEqual(item["label"], item["value"])
        self.assertEqual(item["folder"], "")
        self.assertRegex(item["thumb"], r"^[0-9a-f]{64}$")
        path.unlink()
        for token in (item["thumb"], "0" * 64, "card.png"):
            self.assertEqual((await self.client.get("/basement/visual-thumbnail/" + token)).status, 404)
        self.assertFalse((await self.catalog())["items"])

    async def test_clean_resize_conditional_cache_and_replacement(self):
        path = write_card(self.root / "card.png")
        item, = (await self.catalog())["items"]
        url = "/basement/visual-thumbnail/" + item["thumb"]
        response = await self.client.get(url)
        self.assertEqual(response.status, 200)
        self.assertEqual(response.content_type, "image/webp")
        with Image.open(BytesIO(await response.read())) as image:
            self.assertEqual(image.size, (384, 192))
            self.assertFalse({"exif", "xmp", "icc_profile", "BasementPrompt"}.intersection(image.info))
        headers = {"If-None-Match": response.headers["ETag"]}
        self.assertEqual((await self.client.get(url, headers=headers)).status, 304)
        write_card(path, text="Replacement.")
        self.assertEqual((await self.client.get(url, headers=headers)).status, 404)
        self.assertNotEqual((await self.catalog())["items"][0]["thumb"], item["thumb"])

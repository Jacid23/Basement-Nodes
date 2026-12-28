import asyncio
import importlib
import json
import os
import sys
import tempfile
import types
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from aiohttp import FormData, web
from aiohttp.test_utils import TestClient, TestServer, make_mocked_request
from PIL import Image, PngImagePlugin


package = types.ModuleType("scene_card_tests")
package.__path__ = [str(Path(__file__).resolve().parents[1] / "py")]
with patch.dict(sys.modules, scene_card_tests=package):
    api = importlib.import_module("scene_card_tests.scene_cards")
    visual = importlib.import_module("scene_card_tests.visual_selectors")


URL = "/basement/scene-cards/"
CARD = dict(field="location", label="Café", group="Indoors", text="Light through frosted glass.")


def image_bytes(fmt="PNG", **options):
    data = BytesIO()
    Image.new("RGB", (800, 400), "skyblue").save(data, fmt, **options)
    return data.getvalue()


class SceneCardTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.root = self.tmp / "Library"
        self.enterContext(patch.multiple(
            visual, DEFAULT_ROOT=self.tmp / "Basement" / "Prompt Library",
            THUMBNAIL_CONFIG=self.tmp / "thumbnail_root.txt", LIBRARY_CONFIG=self.tmp / "Basement" / "prompt_library.json",
        ))
        self.enterContext(patch.dict(os.environ, BASEMENT_VISUAL_ROOT=str(self.root), BASEMENT_THUMBNAIL_ROOT=""))
        routes = web.RouteTableDef()
        instance = types.SimpleNamespace(routes=routes)
        server = types.SimpleNamespace(PromptServer=types.SimpleNamespace(instance=instance))
        with patch.dict(sys.modules, server=server):
            api.register_routes()
        app = web.Application()
        app.add_routes(routes)
        self.client = TestClient(TestServer(app))
        await self.client.start_server()
        self.addAsyncCleanup(self.client.close)
        self.headers = {"X-Basement-Scene": "1", "Origin": str(self.client.make_url("/").origin())}

    async def post(self, route, status=200, **params):
        response = await self.client.post(URL + route, headers=self.headers, **params)
        body = await response.json()
        self.assertEqual(response.status, status, body)
        if status == 200:
            self.assertIs(body["ok"], True)
        else:
            self.assertEqual(set(body), {"error"})
            self.assertNotIn(str(self.tmp), body["error"])
        return body

    async def upload(self, data, fields=None, status=200):
        form = FormData()
        form.add_field("image", data, filename="../../untrusted.jpg")
        for name, value in (fields or {}).items():
            form.add_field(name, value)
        return await self.post("import", status, data=form)

    def configure_library(self, *, approve_root=True):
        os.environ.pop("BASEMENT_VISUAL_ROOT", None)
        os.environ.pop("BASEMENT_THUMBNAIL_ROOT", None)
        self.enterContext(patch.dict(sys.modules, folder_paths=types.SimpleNamespace(base_path=self.tmp)))
        if approve_root:
            config = self.tmp / "config" / "basement_paths.json"
            config.parent.mkdir()
            config.write_text(json.dumps(dict(libraries=[str(self.root)], outputs=[str(self.tmp / "Output")])),
                              encoding="utf-8")
        self.shared = self.tmp / "Shared"
        (self.shared / "Line 1").mkdir(parents=True)
        visual.THUMBNAIL_CONFIG.write_text(str(self.shared) + "\n", encoding="utf-8")

    async def library(self, action="status", path=None, status=200):
        params = {"action": action}
        if path is not None:
            params["path"] = str(path)
        return await self.post("library", status, json=params)

    async def test_library_selection_persists_and_switches_first_saves_and_catalog(self):
        self.configure_library()
        initial_config = visual.THUMBNAIL_CONFIG.read_bytes()
        initial = await self.library()
        self.assertEqual(initial["source"], "shared")
        self.assertEqual(initial["path"], str(self.shared))
        self.assertEqual(initial["sharedPath"], str(self.shared))
        self.assertEqual(initial["defaultPath"], str(visual.DEFAULT_ROOT))
        self.assertIs(initial["numbered"], True)
        self.assertIs(initial["available"], True)
        self.assertFalse(visual.DEFAULT_ROOT.exists())
        default = await self.library("default")
        self.assertEqual(default["source"], "default")
        self.assertEqual(default["path"], str(visual.DEFAULT_ROOT))
        self.assertIs(default["numbered"], False)
        await self.upload(image_bytes(), CARD)
        self.assertTrue((visual.DEFAULT_ROOT / "Scenes" / "Indoors" / "Café.png").is_file())
        self.assertEqual(visual.load_catalog().choices["location"][CARD["label"]], CARD["text"])

        self.root.mkdir()
        custom = await self.library("use", self.root)
        self.assertEqual(custom["source"], "custom")
        self.assertEqual(custom["path"], str(self.root))
        self.assertIs(custom["numbered"], False)
        self.assertEqual(await self.library(), custom)
        self.assertTrue(visual.LIBRARY_CONFIG.is_file())
        self.assertFalse(visual.load_catalog().items)
        await self.upload(image_bytes(), {**CARD, "text": "Custom version."})
        self.assertTrue((self.root / "Scenes" / "Indoors" / "Café.png").is_file())
        self.assertEqual(visual.load_catalog().choices["location"][CARD["label"]], "Custom version.")
        await self.library("default")
        self.assertEqual(visual.load_catalog().choices["location"][CARD["label"]], CARD["text"])
        self.assertEqual(await self.library("shared"), initial)
        self.assertEqual(await self.library(), initial)
        self.assertFalse(visual.load_catalog().items)
        self.assertEqual(visual.THUMBNAIL_CONFIG.read_bytes(), initial_config)
        self.assertFalse(list(self.shared.rglob("*.png")))

    async def test_library_browse_lists_only_folders_and_numbered_custom_routes_saves(self):
        self.configure_library()
        (self.root / "Line 1").mkdir(parents=True)
        (self.root / "Other").mkdir()
        (self.root / "ignore.txt").write_text("not a folder", encoding="utf-8")
        listing = await self.library("browse", self.root)
        self.assertEqual(listing["path"], str(self.root))
        self.assertEqual(listing["parent"], "")
        self.assertCountEqual(listing["folders"], [
            {"name": name, "path": str(self.root / name)} for name in ("Line 1", "Other")
        ])
        self.assertEqual(visual.library_root(), self.shared)
        custom = await self.library("use", self.root)
        self.assertEqual(custom["source"], "custom")
        self.assertIs(custom["numbered"], True)
        item = (await self.upload(image_bytes(), {**CARD, "field": "lighting"}))["item"]
        self.assertEqual(item["folder"], "Line 1/Lighting")
        self.assertEqual(visual.load_catalog().items, [item])
        self.assertEqual(visual.thumbnail_root(), self.shared)

    async def test_library_browser_exposes_only_approved_roots_and_their_children(self):
        self.configure_library()
        child = self.root / "Scenes"
        child.mkdir(parents=True)
        listing = await self.library("browse", "")
        self.assertIsNone(listing["parent"])
        self.assertEqual(listing["path"], "")
        self.assertCountEqual([entry["path"] for entry in listing["folders"]],
                              list(map(str, (visual.DEFAULT_ROOT, self.shared, self.root))))
        self.assertEqual((await self.library("browse", child))["parent"], str(self.root))
        self.assertEqual((await self.library("use", child))["path"], str(child))
        saved = visual.LIBRARY_CONFIG.read_bytes()
        output = self.tmp / "Output"
        output.mkdir()
        for action in ("browse", "use"):
            for path in (self.tmp, output):
                with self.subTest(action=action, path=path):
                    result = await self.library(action, path, 403)
                    self.assertIn("basement_paths.json", result["error"])
        self.assertEqual(visual.LIBRARY_CONFIG.read_bytes(), saved)

    async def test_library_existing_custom_selection_grants_only_its_own_subtree(self):
        self.configure_library(approve_root=False)
        current = self.tmp / "Saved"
        child = current / "Landscapes"
        child.mkdir(parents=True)
        visual.LIBRARY_CONFIG.parent.mkdir()
        visual.LIBRARY_CONFIG.write_text(json.dumps(dict(path=str(current), numbered=False)), encoding="utf-8")
        self.assertEqual((await self.library())["path"], str(current))
        self.assertIn(str(current), [entry["path"] for entry in (await self.library("browse", ""))["folders"]])
        self.assertEqual((await self.library("browse", current))["parent"], "")
        await self.library("use", current.parent, 403)
        self.assertEqual((await self.library("use", child))["path"], str(child))
        await self.library("browse", current, 403)
        self.assertEqual((await self.library("browse", child))["parent"], "")

    async def test_library_invalid_paths_and_unauthorized_access_leave_selection_unchanged(self):
        self.configure_library()
        self.root.mkdir()
        initial = await self.library()
        for action in ("status", "browse", "use"):
            response = await self.client.post(URL + "library", headers={"Origin": self.headers["Origin"]},
                                              json={"action": action, "path": str(self.root)})
            self.assertEqual(response.status, 403)
        file = self.root / "notes.txt"
        file.touch()
        for path in (None, "relative", self.root / "Missing", file):
            with self.subTest(path=path):
                await self.library("use", path, 400)
        self.assertEqual(await self.library(), initial)
        self.assertFalse((self.root / "Missing").exists())

    async def test_library_environment_override_blocks_all_switches(self):
        self.configure_library()
        self.root.mkdir()
        selected = await self.library("use", self.root)
        saved = visual.LIBRARY_CONFIG.read_bytes()
        with patch.dict(os.environ, BASEMENT_VISUAL_ROOT=str(self.shared)):
            override = await self.library()
            self.assertEqual(override["source"], "environment")
            self.assertEqual(override["path"], str(self.shared))
            await self.library("browse", "", 409)
            for action in ("use", "default", "shared"):
                await self.library(action, self.root if action == "use" else None, 409)
        self.assertEqual(visual.LIBRARY_CONFIG.read_bytes(), saved)
        self.assertEqual(await self.library(), selected)

    async def test_first_card_creates_the_nested_library_on_a_clean_install(self):
        root = self.tmp / "Basement" / "Prompt Library"
        self.assertFalse(root.parent.exists())
        with patch.dict(os.environ, BASEMENT_VISUAL_ROOT=str(root)):
            await self.upload(image_bytes(), CARD)
            self.assertEqual(visual.load_catalog().choices["location"][CARD["label"]], CARD["text"])
            self.assertEqual(len(list(root.rglob("*.png"))), 1)

    async def test_numbered_imports_use_existing_groups_and_preserve_archives(self):
        self.enterContext(patch.dict(os.environ, BASEMENT_VISUAL_ROOT="", BASEMENT_THUMBNAIL_ROOT=str(self.root)))
        group = "Line 3 - Line 6/Characters/SFW/Female/Body/Hair Color"
        card = dict(field="custom", group=group, label="Gold", text="Golden hair")
        await self.upload(image_bytes(), card, 404)
        self.assertFalse(self.root.exists())
        (self.root / group).mkdir(parents=True)
        item = (await self.upload(image_bytes(), card))["item"]
        self.assertEqual(item["folder"], group)
        updated = (await self.upload(image_bytes(), {**card, "text": "Strawberry gold",
                                                    "replace_thumb": item["thumb"]}))["item"]
        self.assertEqual(updated["group"], group)
        self.assertEqual(updated["text"], "Strawberry gold")
        for bad in ("Line 3 - Line 6/Missing", "../Private", "loras/Library", "Line 2/../.archive", r"Line 2\Scene"):
            await self.upload(image_bytes(), {**card, "group": bad}, 400)
        self.assertFalse((self.root / "Custom").exists())
        for field, destination in [
            ("location", "Line 7/Location/Indoors"), ("theme", "Line 2/Themes"),
            ("framing", "Line 1/Camera Framing/Indoors"), ("lighting", "Line 1/Lighting"),
            ("composition", "Line 1/Composition"), ("camera_angle", "Line 1/Camera Angle"),
            ("custom", "Custom/Indoors"),
        ]:
            imported = (await self.upload(image_bytes(), {**CARD, "field": field}))["item"]
            self.assertEqual(imported["folder"], destination)
        self.assertEqual(visual.load_catalog().warnings, [])

    async def test_numbered_jpeg_archive_restores_original_bytes(self):
        self.enterContext(patch.dict(os.environ, BASEMENT_VISUAL_ROOT="", BASEMENT_THUMBNAIL_ROOT=str(self.root)))
        path = self.root / "Line 2" / "Scene" / "Dawn.jpg"
        path.parent.mkdir(parents=True)
        data = image_bytes("JPEG", comment=b"Pink sunrise")
        path.write_bytes(data)
        item, = visual.load_catalog().items
        self.assertEqual(item["text"], "Pink sunrise")
        token = (await self.post("archive", json={"thumb": item["thumb"]}))["token"]
        self.assertFalse(path.exists())
        await self.post("restore", json={"token": token})
        self.assertEqual(path.read_bytes(), data)
        self.assertEqual(visual.load_catalog().items[0]["group"], "Line 2/Scene")

    async def test_import_from_supported_images_strips_private_data(self):
        for fmt in ("PNG", "JPEG", "WEBP"):
            card = {**CARD, "label": "Café " + fmt}
            await self.upload(image_bytes(fmt, icc_profile=b"private"), card)
            path = self.root / "Scenes" / "Indoors" / (card["label"] + ".png")
            with Image.open(path) as image:
                self.assertEqual(image.size, (512, 256))
                self.assertEqual(set(image.info), {"BasementPrompt"})
                raw = image.info["BasementPrompt"]
                self.assertIsInstance(raw, PngImagePlugin.iTXt)
                self.assertEqual(visual.parse_card(raw), card)
        self.assertEqual(len(visual.load_catalog().items), 3)
        self.assertEqual(len([p for p in self.tmp.rglob("*") if p.is_file()]), 3)

    async def test_custom_groups_can_reuse_labels_and_round_trip(self):
        card = dict(field="custom", label="Blue", group="Hats", text="A blue hat in Montréal.")
        first = (await self.upload(image_bytes("JPEG"), card))["item"]
        self.assertEqual(first["value"], '["Hats","Blue"]')
        path = self.root / "Custom" / "Hats" / "Blue.png"
        with Image.open(path) as image:
            self.assertEqual(set(image.text), {"BasementPrompt", "Comment"})
            self.assertEqual(image.text["Comment"], card["text"])
            self.assertEqual(visual.parse_card(image.text["BasementPrompt"]), card)
        second = (await self.upload(image_bytes(), {**card, "group": "Eyes", "text": "Blue eyes"}))["item"]
        self.assertEqual(second["value"], '["Eyes","Blue"]')
        self.assertEqual(second["label"], first["label"])
        self.assertCountEqual(visual.load_catalog().items, [first, second])
        self.assertNotIn("custom", visual.BasementSceneLoader.INPUT_TYPES()["required"])
        await self.upload(image_bytes(), {**card, "group": "HATS", "label": "blue"}, 409)
        token = (await self.post("archive", json={"thumb": first["thumb"]}))["token"]
        self.assertEqual(visual.load_catalog().items, [second])
        await self.post("restore", json={"token": token})
        self.assertEqual(visual.load_catalog().choices["custom"][first["value"]], card["text"])
        other = self.tmp / "Other"
        with patch.dict(os.environ, BASEMENT_VISUAL_ROOT=str(other)):
            imported = (await self.upload(path.read_bytes()))["item"]
            self.assertEqual(imported["text"], card["text"])
            self.assertEqual(imported["value"], first["value"])

    async def test_custom_edit_returns_new_item_and_archives_exact_original(self):
        card = {**CARD, "field": "custom"}
        first = (await self.upload(image_bytes(), card))["item"]
        path = self.root / "Custom" / "Indoors" / "Café.png"
        original = path.read_bytes()
        fields = {**card, "text": "A café after dark.", "replace_thumb": first["thumb"]}
        updated = (await self.upload(image_bytes("WEBP"), fields))["item"]
        self.assertNotEqual(updated["thumb"], first["thumb"])
        self.assertEqual(updated["value"], first["value"])
        self.assertEqual(updated["text"], fields["text"])
        with Image.open(path) as image:
            self.assertEqual(image.text["Comment"], fields["text"])
            self.assertEqual(visual.parse_card(image.text["BasementPrompt"])["text"], fields["text"])
        await self.upload(image_bytes(), fields, 409)
        self.assertEqual(visual.load_catalog().items, [updated])
        self.assertEqual([p.read_bytes() for p in (self.root / ".archive").rglob("*.png")], [original])

    async def test_replace_rejects_invalid_identifiers_mismatches_and_unmanaged_files(self):
        card = {**CARD, "field": "custom", "label": "A-B"}
        data = image_bytes()
        first = (await self.upload(data, card))["item"]
        path = self.root / "Custom" / "Indoors" / "A-B.png"
        original = path.read_bytes()
        edit = {**card, "replace_thumb": first["thumb"], "text": "New text"}
        for fields in ({"replace_thumb": "../A-B.png"}, {"replace_thumb": ""}, {"field": "location"},
                       {"from_comment": "1"}):
            await self.upload(data, {**edit, **fields}, 400)
        for changes in ({"label": "A/B"}, {"group": "Outdoors"}, {"replace_thumb": "0" * 64}):
            await self.upload(data, {**edit, **changes}, 409)
        forbidden = await self.client.post(URL + "import", data={"image": BytesIO(data), **edit})
        self.assertEqual(forbidden.status, 403)
        self.assertEqual(path.read_bytes(), original)

        moved = self.root / "A-B.png"
        path.rename(moved)
        path.write_bytes(data)
        moved_id = visual.load_catalog().items[0]["thumb"]
        await self.upload(data, {**edit, "replace_thumb": moved_id}, 409)
        self.assertEqual(moved.read_bytes(), original)
        self.assertEqual(path.read_bytes(), data)
        foreign = image_bytes(pnginfo=visual.card_info(**{**card, "field": "lighting"}))
        path.write_bytes(foreign)
        wrong_id = visual.load_catalog().revisions["lighting", "A-B"]
        await self.upload(data, {**edit, "replace_thumb": wrong_id}, 409)
        self.assertEqual(path.read_bytes(), foreign)
        self.assertFalse((self.root / ".archive").exists())

    async def test_failed_custom_edit_rolls_back_without_clobbering_a_new_file(self):
        card = {**CARD, "field": "custom"}
        path = self.root / "Custom" / "Indoors" / "Café.png"
        first = (await self.upload(image_bytes(), card))["item"]
        original = path.read_bytes()
        fields = {**card, "replace_thumb": first["thumb"], "text": "New text"}
        move = api._move

        def fail_pending(source, destination, signature):
            if source.name.startswith(".card-"):
                raise OSError("save failed")
            move(source, destination, signature)

        with patch.object(api, "_move", fail_pending):
            await self.upload(image_bytes(), fields, 500)
        self.assertEqual(path.read_bytes(), original)
        self.assertFalse(list(self.root.rglob(".card-*")))
        fields["replace_thumb"] = visual.load_catalog().items[0]["thumb"]

        def collide(source, destination, signature):
            if source.name.startswith(".card-"):
                destination.write_bytes(b"intervening file")
            move(source, destination, signature)

        with patch.object(api, "_move", collide):
            await self.upload(image_bytes(), fields, 409)
        self.assertEqual(path.read_bytes(), b"intervening file")
        self.assertEqual(next((self.root / ".archive").rglob("*.png")).read_bytes(), original)
        self.assertFalse(list(self.root.rglob(".card-*")))

    async def test_explicit_comment_import_isolated_from_normal_png_scans(self):
        self.root.mkdir()
        meta = PngImagePlugin.PngInfo()
        meta.add_itxt("Description", "Dusk")
        meta.add_text("Comment", "  A warm sunset  ")
        meta.add_text("prompt", "private")
        data = image_bytes(pnginfo=meta)
        (self.root / "plain.png").write_bytes(data)
        self.assertFalse(visual.load_catalog().items)
        await self.upload(data, status=400)
        fields = dict(from_comment="1", label="Sky", group="Weather")
        item = (await self.upload(data, fields))["item"]
        self.assertEqual(item["text"], "A warm sunset")
        self.assertEqual(item["field"], "custom")
        with Image.open(self.root / item["folder"] / "Sky.png") as saved:
            self.assertEqual(set(saved.text), {"BasementPrompt", "Comment"})
            self.assertEqual(saved.text["Comment"], item["text"])
        meta = PngImagePlugin.PngInfo()
        meta.add_itxt("Description", "夕暮れ")
        item = (await self.upload(image_bytes(pnginfo=meta), {**fields, "label": "Dusk"}))["item"]
        self.assertEqual(item["text"], "夕暮れ")

    async def test_reject_invalid_comment_imports(self):
        fields = dict(from_comment="1", label="Sky", group="Weather")
        await self.upload(image_bytes("JPEG"), fields, 400)
        await self.upload(image_bytes(), fields, 400)
        for key, value, status in (("Comment", "x" * 8001, 413), ("Description", '{"nodes": []}', 400),
                                   ("workflow", "ignore", 400), ("prompt", "ignore", 400)):
            meta = PngImagePlugin.PngInfo()
            meta.add_text(key, value)
            await self.upload(image_bytes(pnginfo=meta), fields, status)
        meta = PngImagePlugin.PngInfo()
        meta.add_text("Comment", "A blue sky")
        for invalid in ({**fields, "from_comment": "0"}, {**fields, "field": "framing"},
                        {**fields, "text": "override"}, {"from_comment": "1"}):
            await self.upload(image_bytes(pnginfo=meta), invalid, 400)
        self.assertFalse(list(self.root.rglob("*.png")))

    async def test_embedded_round_trip_preserves_nested_path_and_bytes(self):
        await self.upload(image_bytes(pnginfo=visual.card_info(**CARD)))
        original = next(self.root.rglob("*.png"))
        path = self.root / "My Folder" / "Custom.png"
        path.parent.mkdir()
        original.rename(path)
        before = path.read_bytes()
        thumb = visual.load_catalog().items[0]["thumb"]
        undo = await self.post("archive", json={"thumb": thumb})
        self.assertRegex(undo["token"], r"^[0-9a-f]{64}$")
        self.assertFalse(path.exists())
        self.assertFalse(visual.load_catalog().items)
        self.assertEqual(next((self.root / ".archive").rglob("*.png")).read_bytes(), before)
        await self.post("archive", 404, json={"thumb": thumb})
        await self.post("restore", json={"token": undo["token"]})
        self.assertEqual(path.read_bytes(), before)
        self.assertFalse(list((self.root / ".archive").iterdir()))
        self.assertEqual(visual.load_catalog().choices["location"]["Café"], CARD["text"])
        await self.post("restore", 404, json={"token": undo["token"]})

    async def test_duplicate_label_and_destination_are_never_overwritten(self):
        source = image_bytes("JPEG")
        await self.upload(source, CARD)
        await self.upload(source, {**CARD, "label": "CAFÉ", "group": "Outside"}, 409)
        path = next(self.root.rglob("*.png"))
        before = path.read_bytes()
        thumb = visual.load_catalog().items[0]["thumb"]
        token = (await self.post("archive", json={"thumb": thumb}))["token"]
        path.write_bytes(b"untouched")
        await self.upload(source, CARD, 409)
        await self.post("restore", 409, json={"token": token})
        self.assertEqual(path.read_bytes(), b"untouched")
        self.assertEqual(next((self.root / ".archive").rglob("*.png")).read_bytes(), before)

    async def test_unsafe_windows_names_cannot_escape(self):
        await self.upload(image_bytes(), {**CARD, "group": "../X:\\outside", "label": "CON"})
        path = next(self.root.rglob("*.png"))
        self.assertEqual(path.name, "_CON.png")
        self.assertEqual(path.parent.parent, self.root / "Scenes")
        self.assertNotIn(":", path.parent.name)
        self.assertFalse((self.tmp / "untrusted.jpg").exists())

    async def test_invalid_input_and_size_limits(self):
        await self.upload(b"wrong format", CARD, 400)
        await self.upload(image_bytes(), status=400)
        await self.upload(image_bytes(), {"field": "framing"}, 400)
        await self.upload(image_bytes(), {**CARD, "field": "../bad"}, 400)
        await self.upload(image_bytes(), {**CARD, "label": "None"}, 400)
        with patch.object(api, "_MAX_BYTES", 32):
            await self.upload(image_bytes(), CARD, 413)
        await self.post("archive", 400, json={"thumb": "../other.png"})
        await self.post("restore", 400, json={"token": "a" * 64 + "/../file"})
        await self.post("restore", 404, json={"token": "0" * 64})
        self.assertFalse(list(self.root.rglob("*.png")))

    async def test_malformed_multipart_returns_json(self):
        response = await self.client.post(
            URL + "import", headers={**self.headers, "Content-Type": "multipart/form-data; boundary=bad"},
            data=b"--bad\r\nmalformed header\r\n\r\n--bad--\r\n",
        )
        self.assertEqual(response.status, 400)
        self.assertEqual(set(await response.json()), {"error"})

    async def test_linked_archive_cannot_be_restored(self):
        await self.upload(image_bytes(), CARD)
        thumb = visual.load_catalog().items[0]["thumb"]
        token = (await self.post("archive", json={"thumb": thumb}))["token"]
        archived = next((self.root / ".archive").rglob("*.png"))
        other = self.tmp / "outside.png"
        os.link(archived, other)
        await self.post("restore", 404, json={"token": token})
        self.assertTrue(archived.samefile(other))
        self.assertFalse(visual.load_catalog().items)

    async def test_hard_links_and_changed_cards_cannot_be_archived(self):
        await self.upload(image_bytes(), CARD)
        path = next(self.root.rglob("*.png"))
        thumb = visual.load_catalog().items[0]["thumb"]
        other = self.tmp / "outside.png"
        os.link(path, other)
        await self.post("archive", 404, json={"thumb": thumb})
        self.assertTrue(other.samefile(path))
        path.unlink()
        path.write_bytes(image_bytes(pnginfo=visual.card_info(**{**CARD, "label": "Changed"})))
        await self.post("archive", 404, json={"thumb": thumb})
        self.assertTrue(path.exists())

    async def test_linked_folders_cannot_receive_imports(self):
        self.root.mkdir()
        outside = self.tmp / "Other"
        outside.mkdir()
        try:
            (self.root / "Scenes").symlink_to(outside, target_is_directory=True)
        except OSError:
            self.skipTest("No symlink privileges")
        await self.upload(image_bytes(), CARD, 400)
        self.assertFalse(list(outside.iterdir()))

    async def test_requires_loopback_host_origin_peer_and_header(self):
        for headers in ({}, {**self.headers, "Origin": "https://other.example"},
                        {**self.headers, "Origin": "http://127.0.0.1:1"},
                        {"X-Basement-Scene": "1", "Host": "attacker.example"},
                        {"X-Basement-Scene": "1", "Host": "[::1]invalid"},
                        {**self.headers, "X-Forwarded-For": "192.0.2.1"}):
            response = await self.client.post(URL + "archive", headers=headers, json={})
            self.assertEqual(response.status, 403, headers)
        transport = types.SimpleNamespace(get_extra_info=lambda key: ("192.0.2.123", 12345))
        req = make_mocked_request("POST", "/", headers={"Host": "localhost", "X-Basement-Scene": "1"},
                                  transport=transport)
        self.assertFalse(api._local(req))

    async def test_simultaneous_imports_create_one_card(self):
        image = image_bytes()
        responses = await asyncio.gather(*(self.client.post(
            URL + "import", headers=self.headers, data={"image": BytesIO(image), **CARD},
        ) for _ in range(2)))
        self.assertEqual(sorted(response.status for response in responses), [200, 409])
        self.assertEqual(len(visual.load_catalog().items), 1)

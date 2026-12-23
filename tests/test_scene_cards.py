import asyncio
import importlib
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
        self.enterContext(patch.dict(os.environ, BASEMENT_VISUAL_ROOT=str(self.root)))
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

    async def test_first_card_creates_the_nested_library_on_a_clean_install(self):
        root = self.tmp / "Basement" / "Prompt Library"
        self.assertFalse(root.parent.exists())
        with patch.dict(os.environ, BASEMENT_VISUAL_ROOT=str(root)):
            await self.upload(image_bytes(), CARD)
            self.assertEqual(visual.load_catalog().choices["location"][CARD["label"]], CARD["text"])
            self.assertEqual(len(list(root.rglob("*.png"))), 1)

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

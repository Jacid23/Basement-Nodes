"""Exercise the thumbnail HTTP handlers without loading ComfyUI or real weights."""

import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from aiohttp import web
from PIL import Image


class ThumbnailRouteTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.library = self.base / "library"
        self.weights = {}
        self.name = "models/ink.safetensors"
        self.lookup = Mock(side_effect=lambda kind, name: self.weights.get((kind, Path(name))))
        folders = SimpleNamespace(get_full_path=self.lookup, supported_pt_extensions={".safetensors"},
                                  get_folder_paths=lambda kind: [self.base / kind])
        routes = web.RouteTableDef()
        server = SimpleNamespace(PromptServer=SimpleNamespace(instance=SimpleNamespace(routes=routes)))
        package = "test_thumbnail_nodes"
        spec = importlib.util.spec_from_file_location(package, Path(__file__).resolve().parents[1] / "__init__.py")
        self.nodes = importlib.util.module_from_spec(spec)
        modules = {package: self.nodes, "folder_paths": folders, "server": server}
        for module in ("model_quantization", "diffusion_clip_vae_loader", "h3_loader", "lora_loader", "live_preview",
                       "reference", "box_references", "visual_selectors", "scene_cards", "prompt_builder",
                       "recipe_reader", "basementui_save", "basementui_compare"):
            modules[f"{package}.py.{module}"] = Mock()
        with patch.dict(sys.modules, modules), patch.dict(os.environ, BASEMENT_LEGACY_NODES="0"):
            spec.loader.exec_module(self.nodes)
        self.nodes.CACHE_DIR = self.base / "cache"
        self.nodes.thumbnail_root.return_value = self.library
        self.handlers = {route.path: route.handler for route in routes}

    def register(self, kind):
        path = self.base / kind / self.name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
        self.weights[kind, Path(self.name)] = str(path)
        return path.with_suffix(".png")

    def picture(self, kind):
        path = (self.library / kind / self.name).with_suffix(".png")
        path.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (240, 120)).save(path)
        return path

    async def request(self, path="/unet_thumbnails/thumb", **query):
        return await self.handlers[path](SimpleNamespace(rel_url=SimpleNamespace(query={"name": self.name, **query})))

    async def test_prefers_configured_art_and_keeps_sibling_fallback(self):
        sibling = self.register("diffusion_models")
        Image.new("RGB", (32, 32)).save(sibling)
        art = self.picture("diffusion_models")
        response = await self.request(size="100")
        with Image.open(response._path) as image:
            self.assertEqual((image.format, image.size), ("WEBP", (100, 50)))
        art.unlink()
        fallback = await self.request(size="100")
        with Image.open(fallback._path) as image:
            self.assertEqual(image.size, (32, 32))

    async def test_lora_probe_requires_registration_and_does_not_generate_files(self):
        self.picture("loras")
        probe = "/basement/lora-thumbnail"
        self.assertEqual(json.loads((await self.request(probe)).body), {"available": False})
        self.register("loras")
        self.assertEqual(json.loads((await self.request(probe)).body), {"available": True})
        self.assertFalse(self.nodes.CACHE_DIR.exists())
        self.assertEqual((await self.request()).status, 404)
        self.assertEqual((await self.request(kind="loras", name=r"models\ink.safetensors")).status, 200)
        self.nodes.thumbnail_root.return_value = None
        self.assertEqual(json.loads((await self.request(probe)).body), {"available": False})

    async def test_rejects_unsupported_names_and_kinds_before_model_lookup(self):
        for name in ("../ink.safetensors", "ink.png", r"C:\other\ink.safetensors"):
            self.assertEqual((await self.request(name=name)).status, 404)
        self.assertEqual((await self.request(kind="embeddings")).status, 400)
        self.lookup.assert_not_called()

    async def test_corrupt_image_never_exposes_original(self):
        self.register("loras")
        self.picture("loras").write_bytes(b"bad preview")
        with self.assertLogs(self.nodes.logger, level="WARNING"):
            self.assertEqual((await self.request(kind="loras")).status, 404)
        self.assertFalse(self.nodes.CACHE_DIR.exists())

    async def test_quantization_uses_only_registered_weights(self):
        route = "/unet_thumbnails/quant"
        self.register("diffusion_models")
        self.nodes.model_quantization.return_value = "FP8"
        self.assertEqual(json.loads((await self.request(route)).body)["quantization"], "FP8")
        self.assertEqual((await self.request(route, name="other.txt")).status, 404)
        self.lookup.side_effect = None
        other = self.base / "elsewhere" / "ink.safetensors"
        other.parent.mkdir()
        other.touch()
        self.lookup.return_value = str(other)
        self.assertEqual((await self.request(route)).status, 404)
        self.nodes.model_quantization.assert_called_once()

    async def test_metadata_errors_do_not_return_paths(self):
        self.nodes.viewer_image.side_effect = ValueError(str(self.base))
        response = await self.request("/basementui/image-metadata", image="sample.png")
        self.assertEqual(response.status, 400)
        self.assertNotIn(str(self.base), json.loads(response.body)["error"])

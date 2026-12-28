# comfyui-basement-loaders
# Frontend picker + a small server-side thumbnail route.
#
# The JS (web/unet_thumbnails_v3.js) adds a thumbnail grid picker to any node that
# has a `unet_name` widget (UNETLoaderMultiGPU, UNETLoader, UnetLoaderGGUF,
# "Unet Loader (LoraManager)", etc.). It never touches loading or devices.
#
# This module adds  /unet_thumbnails/thumb?name=<model>&size=256  which finds a
# model's preview image on disk, downscales it, and disk-caches the result so
# the grid loads fast (the built-in preview endpoint only serves full-size art).

import os
import hashlib
import logging
import asyncio
import subprocess
import tempfile

import folder_paths

from .py.model_quantization import model_quantization

from .py.diffusion_clip_vae_loader import BasementLoader
from .py.h3_loader import BasementH3Loader
from .py.lora_loader import BasementLoraLoader, BasementLoraDealer
from .py.live_preview import BasementLivePreview
from .py.reference import BasementReference
from .py.box_references import BasementKrea2BoxReferences
from .py.visual_selectors import BasementCameraLighting, BasementLocation, BasementSceneLoader, thumbnail_root, register_routes as _register_visual_routes
from .py.thumbnail_sources import _IMG_SUFFIXES, _valid_part, find_thumbnail
from .py.scene_cards import register_routes as _register_card_routes
from .py.prompt_builder import BasementPromptBuilder, BasementPresetImporter, BasementWildcardLever
from .py.recipe_reader import viewer_image
from .py.basementui_save import BasementUISave, BasementUIMetaViewer
from .py.basementui_compare import BasementUICompareSheet, BasementUISamplerControl

logger = logging.getLogger(__name__)

NODE_CLASS_MAPPINGS = {
    "BasementLoader": BasementLoader,
    "BasementH3Loader": BasementH3Loader,
    "BasementLoraLoader": BasementLoraLoader,
    "BasementLoraDealer": BasementLoraDealer,
    "BasementLivePreview": BasementLivePreview,
    "BasementReference": BasementReference,
    "BasementKrea2BoxReferences": BasementKrea2BoxReferences,
    "BasementSceneLoader": BasementSceneLoader,
    "BasementPromptBuilder": BasementPromptBuilder,
    "BasementWildcardLever": BasementWildcardLever,
    "BasementPresetImporter": BasementPresetImporter,
    "BasementCameraLighting": BasementCameraLighting,
    "BasementLocation": BasementLocation,
    "BasementUISave": BasementUISave,
    "BasementUIMetaViewer": BasementUIMetaViewer,
    "BasementUICompareSheet": BasementUICompareSheet,
    "BasementUISamplerControl": BasementUISamplerControl,
}
NODE_DISPLAY_NAME_MAPPINGS = {
    "BasementLoader": "Basement Loader",
    "BasementH3Loader": "Basement H3 Loader",
    "BasementLoraLoader": "Basement LoRA Loader",
    "BasementLoraDealer": "Basement Lora Dealer",
    "BasementLivePreview": "Basement Live Preview",
    "BasementReference": "Basement Reference Image",
    "BasementKrea2BoxReferences": "Basement Krea 2 Box References",
    "BasementSceneLoader": "Basement Scene Loader",
    "BasementPromptBuilder": "Basement Prompt Builder",
    "BasementWildcardLever": "Basement Wildcard Lever",
    "BasementPresetImporter": "Basement Preset Importer",
    "BasementCameraLighting": "Basement Camera & Lighting",
    "BasementLocation": "Basement Location",
    "BasementUISave": "Basement Image Saver",
    "BasementUIMetaViewer": "BasementUI Metadata Viewer",
    "BasementUICompareSheet": "BasementUI Compare Sheet",
    "BasementUISamplerControl": "BasementUI Sampler Control",
}
WEB_DIRECTORY = "./web"

CACHE_DIR = os.path.join(os.path.dirname(__file__), "cache")

# Folders to search for a given model name (covers unet/diffusion aliases).
_FOLDERS = ["diffusion_models", "unet", "checkpoints"]


def _find_preview(name, kind="diffusion_models"):
    """Look up one registered weight. LoRA Manager handles its own fallback."""
    if kind not in ("diffusion_models", "loras") or not name:
        return None
    parts = name.replace("\\", "/").split("/")
    if not all(map(_valid_part, parts)):
        return None
    suffix = os.path.splitext(parts[-1])[1].lower()
    if suffix not in folder_paths.supported_pt_extensions and suffix != ".gguf":
        return None
    try:
        root = thumbnail_root()
    except (OSError, ValueError):
        root = None
    if kind == "loras" and not root:
        return None
    folders = ("loras",) if kind == "loras" else _FOLDERS
    relative = os.path.join(*parts)
    full = next((p for folder in folders if (p := folder_paths.get_full_path(folder, relative))), None)
    if not full:
        return None
    preview = find_thumbnail(root, kind, name, full) if root else None
    if preview or kind == "loras":
        return preview
    base = os.path.splitext(full)[0]
    for suf in _IMG_SUFFIXES:
        p = base + suf
        if os.path.isfile(p) and not os.path.islink(p):
            return p
    return None


def _cached_thumbnail(name, kind, size):
    from PIL import Image

    src = _find_preview(name, kind)
    if not src:
        return None
    info = os.stat(src)
    signature = f"{kind}|{src}|{info.st_mtime_ns}|{info.st_size}|{size}"
    key = hashlib.sha256(signature.encode("utf-8")).hexdigest()
    cache_path = os.path.join(CACHE_DIR, key + ".webp")
    if os.path.isfile(cache_path):
        return cache_path

    # Decode only the first frame and never send the full original or its metadata.
    with Image.open(src, formats=("PNG", "JPEG", "WEBP", "GIF")) as image:
        image.thumbnail((size, size))
        thumb = image.convert("RGB")
    os.makedirs(CACHE_DIR, exist_ok=True)
    # Concurrent tabs can request the same file. Publish only a complete WebP.
    with tempfile.NamedTemporaryFile(dir=CACHE_DIR, delete=False) as output:
        temporary = output.name
    try:
        thumb.save(temporary, "WEBP", quality=80, method=4)
        if not os.path.isfile(cache_path):
            os.replace(temporary, cache_path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    return cache_path


def _register_routes():
    try:
        from server import PromptServer
        from aiohttp import web
    except Exception as e:
        logger.warning("[unet-thumbnails] could not import server/aiohttp: %s", e)
        return

    @PromptServer.instance.routes.get("/basement/lora-thumbnail")
    async def lora_thumbnail(request):
        # Probe by filename only so the browser can lazy-load visible cards.
        name = request.rel_url.query.get("name")
        preview = await asyncio.to_thread(_find_preview, name, "loras")
        return web.json_response({"available": bool(preview)}, headers={"Cache-Control": "no-store"})

    @PromptServer.instance.routes.get("/unet_thumbnails/thumb")
    async def _thumb(request):
        name = request.rel_url.query.get("name")
        kind = request.rel_url.query.get("kind", "diffusion_models")
        if not name or kind not in ("diffusion_models", "loras"):
            return web.Response(status=400)
        try:
            size = int(request.rel_url.query.get("size", "256"))
        except ValueError:
            size = 256
        size = max(64, min(size, 1024))

        try:
            cache_path = await asyncio.to_thread(_cached_thumbnail, name, kind, size)
        except Exception as error:
            logger.warning("[unet-thumbnails] thumbnail unavailable: %s", error)
            return web.Response(status=404)
        if not cache_path:
            return web.Response(status=404)

        # no-cache (not no-store): the browser may still keep the bytes, but
        # must revalidate with the server each time via If-Modified-Since/
        # ETag (aiohttp's FileResponse handles that against cache_path's own
        # mtime). So swapping a source image, or clearing cache/ so a file
        # regenerates, is picked up on the next load -- no more stale
        # thumbnails surviving a source-image update.
        return web.FileResponse(
            cache_path, headers={"Cache-Control": "no-cache"}
        )

    @PromptServer.instance.routes.get("/unet_thumbnails/quant")
    async def quantization(request):
        name = request.rel_url.query.get("name")
        if not name:
            return web.json_response({"quantization": "Unknown"}, status=400)
        path = next((path for folder in _FOLDERS if (path := folder_paths.get_full_path(folder, name))), None)
        if not path:
            return web.json_response({"quantization": "Unknown"}, status=404)
        try:
            label = await asyncio.to_thread(model_quantization, path)
        except (OSError, ValueError, KeyError, TypeError):
            label = "Unknown"
        return web.json_response({"quantization": label})

    @PromptServer.instance.routes.get("/basementui/image-metadata")
    async def viewer_metadata(request):
        try:
            result = await asyncio.to_thread(viewer_image, request.rel_url.query.get("image", ""))
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            return web.json_response({"error": str(error)}, status=400)
        return web.json_response(result, headers={"Cache-Control": "no-store"})

    @PromptServer.instance.routes.get("/basementui/metadata-loras")
    async def metadata_loras(request):
        names = await asyncio.to_thread(folder_paths.get_filename_list, "loras")
        return web.json_response(names)

    logger.info("[unet-thumbnails] registered /unet_thumbnails/thumb")


_register_routes()
_register_visual_routes()
_register_card_routes()

# ComfyUI loads deprecated IDs from old graphs but hides them from normal search.
_legacy = os.environ.get("BASEMENT_LEGACY_NODES")
if _legacy != "0":
    from .py.model_picker import BasementModelPicker
    from .py.story_loader import BasementStoryLoader, register_routes as _register_story_routes
    from .py.scene_prompts import BasementScenePreset, BasementActionBatcher, BasementSceneComposer, register_routes as _register_scene_routes
    from .py.basementui_compare import BasementUIConditioningPreset

    _legacy_nodes = {
        "BasementModelPicker": BasementModelPicker,
        "BasementUIConditioningPreset": BasementUIConditioningPreset,
        "BasementStoryLoader": BasementStoryLoader,
        "BasementScenePreset": BasementScenePreset,
        "BasementActionBatcher": BasementActionBatcher,
        "BasementSceneComposer": BasementSceneComposer,
    }
    # The three V3 scene nodes declare deprecation in their schemas instead.
    for _cls in (BasementModelPicker, BasementUIConditioningPreset, BasementStoryLoader):
        _cls.DEPRECATED = _legacy != "1"
    NODE_CLASS_MAPPINGS.update(_legacy_nodes)
    NODE_DISPLAY_NAME_MAPPINGS.update({
        "BasementModelPicker": "Basement Model Picker",
        "BasementUIConditioningPreset": "BasementUI Conditioning Preset",
        "BasementStoryLoader": "Basement Story Loader",
        "BasementScenePreset": "Basement Scene Preset",
        "BasementActionBatcher": "Basement Action Batcher",
        "BasementSceneComposer": "Basement Scene Composer",
    })
    _register_story_routes()
    _register_scene_routes()

__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS", "WEB_DIRECTORY"]

# Basement Image Saver: saves one generation the way the BasementUI Prompt
# Organizer library expects it, so no field-kit pass is needed afterwards.
#
# One general saver. Chain several, passing meta_info into the next meta_info, to write
# the library's three files under one G2 name:
#   saver 1  png,  metadata full,         -> originals\<category>\G2_XXXX.png
#   saver 2  webp, metadata normalized,   -> images\<category>\G2_XXXX.webp
#   saver 3  webp, title + tags, 512 px,  suffix .thumb -> thumbnails\...\G2_XXXX.thumb.webp
# The first saver names the image (recipe + its saved byte size); later ones
# reuse that name and add their own prefix/suffix.
#
# The recipe is read from LoRA Manager's runtime metadata collector (what the
# nodes actually ran with), narrowed to the nodes that feed THIS save node, so
# a canvas generating several variations side by side never mixes up their
# samplers, prompts or LoRAs. The G2 name uses g2_fingerprint.py, a verbatim
# copy of the field kit's duplicate_fingerprint_lab.py: keep the two identical
# or the node and the kit will name the same recipe differently.

import importlib
import json
import logging
import math
import os
import re
import sys
import time
import uuid
from decimal import Decimal, InvalidOperation
from pathlib import Path
from xml.sax.saxutils import escape

import numpy as np
import folder_paths  # pyright: ignore[reportMissingImports]
import piexif  # pyright: ignore[reportMissingTypeStubs]
from PIL import Image, PngImagePlugin
from safetensors import SafetensorError, safe_open
from comfy_execution.graph_utils import ExecutionBlocker

from .g2_fingerprint import FingerprintDatabase

logger = logging.getLogger(__name__)

PACK_DIR = Path(__file__).resolve().parent.parent
FINGERPRINT_DB = PACK_DIR / "cache" / "generation-fingerprints.db"
DEFAULT_DROP = os.path.join(folder_paths.get_output_directory(), "BasementUI")

# Fields the Prompt Organizer's reports carry, in report order.
NORMALIZED_FIELDS = (
    "prompt", "negative", "model", "base_model", "vae", "clip", "txt_encoder", "loras", "tags",
    "steps", "cfg", "sampler", "scheduler", "seed", "width", "height", "original_size_bytes",
)


# ---------------------------------------------------------------------
# LoRA Manager runtime metadata, narrowed to this node's own branch
# ---------------------------------------------------------------------

def _lora_manager():
    """LoRA Manager's metadata collector modules, found among loaded packs."""
    for name, module in list(sys.modules.items()):
        path = getattr(module, "__file__", None) or ""
        if path and os.path.basename(os.path.dirname(path)).lower() == "comfyui-lora-manager" and path.endswith("__init__.py"):
            collector = importlib.import_module(f"{name}.py.metadata_collector")
            processor = importlib.import_module(f"{name}.py.metadata_collector.metadata_processor")
            constants = importlib.import_module(f"{name}.py.metadata_collector.constants")
            return collector, processor, constants
    return None


def _ancestors(original_prompt, node_id):
    """Every node that feeds `node_id`, following input links upstream."""
    seen, stack = set(), [str(node_id)]
    while stack:
        current = stack.pop()
        for value in (original_prompt.get(current, {}).get("inputs") or {}).values():
            if isinstance(value, list) and len(value) == 2 and isinstance(value[0], (str, int)):
                source = str(value[0])
                if source not in seen:
                    seen.add(source)
                    stack.append(source)
    return seen


def _branch_metadata(metadata, keep, categories, original_prompt, overwrite_category="overwrite"):
    """A copy of the collector's metadata holding only this branch's nodes:
    entries keyed by some other node of the graph are dropped, bookkeeping
    keys (not node ids) are kept.

    Metadata Overwrite (LoraManager) is a standalone node: one that feeds this
    branch applies to this image only; when none does, every overwrite node on
    the canvas applies, exactly as with LoRA Manager's own save node."""
    narrowed = dict(metadata)
    for category in categories:
        entries = metadata.get(category)
        if isinstance(entries, dict):
            if category == overwrite_category and not any(str(key) in keep for key in entries):
                narrowed[category] = dict(entries)
                continue
            narrowed[category] = {key: value for key, value in entries.items() if str(key) in keep or str(key) not in original_prompt}
    order = metadata.get("execution_order")
    if isinstance(order, list):
        narrowed["execution_order"] = [node for node in order if str(node) in keep]
    return narrowed


MODEL_FIELDS = ("diffusion_model_name", "unet_name", "ckpt_name", "model_name", "gguf_name", "model_path", "checkpoint_name")


def _linked_text(original_prompt, value, depth=0):
    """A widget value, or the string a linked primitive/picker node carries."""
    if isinstance(value, str):
        return value
    if isinstance(value, list) and len(value) == 2 and depth < 4:
        inputs = original_prompt.get(str(value[0]), {}).get("inputs") or {}
        for key in ("value", "string", "text", "name", "vae_name", "clip_name") + MODEL_FIELDS:
            if key in inputs:
                return _linked_text(original_prompt, inputs[key], depth + 1)
    return None


def _branch_model(original_prompt, keep):
    """The diffusion model file loaded on this branch, found directly in the
    graph. Used when LoRA Manager recorded none: it only knows loaders whose
    input is ckpt_name/unet_name/..., not this pack's diffusion_model_name."""
    for node_id in sorted(keep, key=lambda item: (len(item), item)):
        inputs = original_prompt.get(node_id, {}).get("inputs") or {}
        for field in MODEL_FIELDS:
            name = _linked_text(original_prompt, inputs.get(field))
            if name and name.lower().endswith(MODEL_EXTENSIONS):
                return name
    return None


def _cached_base_model(model_file):
    """LoRA Manager's own base model for a model file (e.g. "Flux.1 D"), from
    its checkpoint cache; None when unknown."""
    if not model_file:
        return None
    try:
        for name, module in list(sys.modules.items()):
            path = getattr(module, "__file__", None) or ""
            if path and os.path.basename(os.path.dirname(path)).lower() == "comfyui-lora-manager" and path.endswith("__init__.py"):
                registry = importlib.import_module(f"{name}.py.services.service_registry").ServiceRegistry
                scanner = registry.get_service_sync("checkpoint_scanner")
                cache = getattr(scanner, "_cache", None)
                wanted = {model_file, os.path.basename(model_file), _model_name(model_file)}
                for entry in list(getattr(cache, "raw_data", []) or []):
                    label = str(entry.get("base_model") or "").strip()
                    if entry.get("file_name") in wanted and label.lower() not in ("", "unknown", "n/a", "none"):
                        return label
    except Exception as error:  # the cache is optional; the name guess still works
        logger.debug("[Basement Image Saver] base model lookup failed: %s", error)
    return None


def _file_base_model(model_file):
    if not model_file or not model_file.lower().endswith(".safetensors"):
        return None
    path = next((path for folder in ("diffusion_models", "unet", "checkpoints")
                 if (path := folder_paths.get_full_path(folder, model_file))), None)
    if not path:
        return None
    try:
        with safe_open(path, framework="np") as model:
            if any(key.endswith("txtfusion.projector.weight") for key in model.keys()):
                return "Krea 2"
    except (OSError, SafetensorError) as error:
        logger.debug("[Basement Image Saver] base model header lookup failed: %s", error)
    return None


def _encoders(original_prompt, keep):
    """VAE, CLIP and text-encoder file names used on this branch."""
    vae = clip = encoder = None
    encoder_hint = re.compile(r"t5|umt5|qwen|llama|gemma|mistral|glm", re.I)
    for node_id in sorted(keep, key=lambda item: (len(item), item)):
        inputs = original_prompt.get(node_id, {}).get("inputs") or {}
        if vae is None and "vae_name" in inputs:
            vae = _linked_text(original_prompt, inputs["vae_name"])
        for key in ("clip_name", "clip_name1", "clip_name2", "clip_name3"):
            name = _linked_text(original_prompt, inputs.get(key))
            if not name:
                continue
            if encoder_hint.search(name):
                encoder = encoder or name
            else:
                clip = clip or name
    return _model_name(vae), _model_name(clip), _model_name(encoder)


# ---------------------------------------------------------------------
# Normalized fields (the same forms Universal-MetaPuller writes)
# ---------------------------------------------------------------------

MODEL_EXTENSIONS = (".safetensors", ".ckpt", ".pt", ".pth", ".bin", ".gguf", ".sft")


def _model_name(path):
    """File name without folder or model extension. Only real model
    extensions are removed: names like "Lexi v1.02" keep their dots."""
    if not path:
        return None
    name = re.split(r"[\\/]", str(path))[-1]
    for extension in MODEL_EXTENSIONS:
        if name.lower().endswith(extension):
            return name[: -len(extension)]
    return name


def _number(value):
    try:
        number = Decimal(str(value).strip())
    except (InvalidOperation, ValueError):
        return str(value).strip()
    return str(number.quantize(Decimal("1"))) if number == number.to_integral_value() else format(number.normalize(), "f")


def _clean_prompt(text):
    text = re.sub(r"(?is)<\s*lora\b[^>]*>", "", text or "")
    text = re.split(r"(?i)\r?\nNegative prompt:", text, maxsplit=1)[0]
    return re.sub(r"\s+", " ", text).strip(" ,")


def _base_model(model):
    lowered = (model or "").lower()
    for needle, label in (("krea2", "Krea 2"), ("krea 2", "Krea 2"), ("flux", "Flux"), ("chroma", "Chroma"), ("qwen", "Qwen"), ("z-image", "ZImage"),
                          ("zimage", "ZImage"), ("hidream", "HiDream"), ("pony", "Pony"), ("illustrious", "Illustrious"),
                          ("noob", "Illustrious"), ("sdxl", "SDXL"), ("xl", "SDXL"), ("sd3", "SD3"), ("1.5", "SD1.5"), ("wan", "Wan")):
        if needle in lowered:
            return label
    return "N/A"


def _loras(text):
    entries = []
    for name, strength in re.findall(r"<lora:([^:>]+):([^>]+)>", text or ""):
        weight = _number(strength)
        if weight in ("0", "-0"):
            continue
        entry = f"{_model_name(name.strip())} x{weight}"
        if entry not in entries:
            entries.append(entry)
    return entries


def _fields(params, encoders, width, height, tags):
    checkpoint = params.get("checkpoint") or ""
    model = _model_name(checkpoint) or "N/A"
    cfg = params.get("guidance") if params.get("guidance") not in (None, "", "None") else params.get("cfg_scale")
    negative = _clean_prompt(params.get("negative_prompt"))
    vae, clip, encoder = encoders
    loras = _loras(params.get("loras"))
    value = lambda item: "N/A" if item in (None, "", "None") else str(item)
    return {
        "prompt": _clean_prompt(params.get("prompt")) or "N/A",
        "negative": negative or "Not used",
        "model": model,
        "base_model": params.get("base_model") or _base_model(model),
        "vae": value(vae),
        "clip": value(clip),
        "txt_encoder": value(encoder),
        "loras": "; ".join(loras) if loras else "N/A",
        "tags": "; ".join(tags) if tags else "N/A",
        "steps": _number(params["steps"]) if params.get("steps") not in (None, "None") else "N/A",
        "cfg": _number(cfg) if cfg not in (None, "None") else "N/A",
        "sampler": value(params.get("sampler")),
        "scheduler": value(params.get("scheduler")),
        "seed": _number(params["seed"]) if params.get("seed") not in (None, "None") else "N/A",
        "width": str(width),
        "height": str(height),
    }


def _parameters_text(fields):
    """A1111 "parameters" text, as Embed-WebpMetadata.ps1 writes it."""
    lines = [fields["prompt"]]
    if fields["negative"] not in ("N/A", "Not used"):
        lines.append(f"Negative prompt: {fields['negative']}")
    pairs = []
    for label, key in (("Steps", "steps"), ("Sampler", "sampler"), ("Schedule type", "scheduler"), ("CFG scale", "cfg"),
                       ("Seed", "seed"), ("Model", "model"), ("Base model", "base_model"), ("VAE", "vae"), ("CLIP", "clip"),
                       ("Text encoder", "txt_encoder"), ("Lora", "loras"), ("Original size", "original_size_bytes")):
        item = fields.get(key)
        if item and item not in ("N/A", "Not used"):
            pairs.append(f"{label}: {str(item).replace(',', ';')}")
    pairs.append(f"Size: {fields['width']}x{fields['height']}")
    lines.append(", ".join(pairs))
    return "\n".join(lines)


# ---------------------------------------------------------------------
# Metadata writers
# ---------------------------------------------------------------------

def _xmp(entries):
    """An XMP packet. entries: (element, kind, value) with kind alt|bag|seq|text."""
    body = []
    for element, kind, value in entries:
        if value in (None, "", []):
            continue
        if kind == "text":
            body.append(f"<{element}>{escape(str(value))}</{element}>")
            continue
        items = value if isinstance(value, list) else [value]
        container = {"alt": "rdf:Alt", "bag": "rdf:Bag", "seq": "rdf:Seq"}[kind]
        lang = " xml:lang='x-default'" if kind == "alt" else ""
        lis = "".join(f"<rdf:li{lang}>{escape(str(item))}</rdf:li>" for item in items)
        body.append(f"<{element}><{container}>{lis}</{container}></{element}>")
    return (
        "<?xpacket begin='﻿' id='W5M0MpCehiHzreSzNTczkc9d'?>"
        "<x:xmpmeta xmlns:x='adobe:ns:meta/'><rdf:RDF xmlns:rdf='http://www.w3.org/1999/02/22-rdf-syntax-ns#'>"
        "<rdf:Description rdf:about='' xmlns:dc='http://purl.org/dc/elements/1.1/' xmlns:xmp='http://ns.adobe.com/xap/1.0/'"
        " xmlns:exif='http://ns.adobe.com/exif/1.0/' xmlns:tiff='http://ns.adobe.com/tiff/1.0/' xmlns:exifEX='http://cipa.jp/exif/1.0/'>"
        + "".join(body)
        + "</rdf:Description></rdf:RDF></x:xmpmeta><?xpacket end='w'?>"
    )


def _exif(user_comment=None):
    # No Software tag: Explorer would show it as Program name ahead of the
    # XMP steps_ value that belongs in that slot.
    if not user_comment:
        return None
    try:
        encoded = b"ASCII\0\0\0" + user_comment.encode("ascii")
    except UnicodeEncodeError:
        encoded = b"UNICODE\0" + user_comment.encode("utf-16be")
    return piexif.dump({"Exif": {piexif.ExifIFD.UserComment: encoded}})


def _explorer_xmp(fields, tags):
    """The kit's Explorer slots: Title model, Copyright seed_, Program name
    steps_, Authors cfg_, camera/lens makers and models the LoRAs."""
    loras = [] if fields["loras"] == "N/A" else fields["loras"].split("; ")
    slot = lambda index: loras[index] if index < len(loras) else None
    known = lambda key, prefix="": None if fields[key] in ("N/A", "Not used") else f"{prefix}{fields[key]}"
    return _xmp([
        ("dc:title", "alt", known("model")),
        ("dc:rights", "alt", known("seed", "seed_")),
        ("xmp:CreatorTool", "text", known("steps", "steps_")),
        ("dc:creator", "seq", known("cfg", "cfg_")),
        ("exif:UserComment", "alt", known("prompt")),
        ("tiff:Make", "text", slot(0)),
        ("tiff:Model", "text", slot(1)),
        ("exifEX:LensMake", "text", slot(2)),
        ("exifEX:LensModel", "text", slot(3)),
        ("dc:subject", "bag", tags),
    ])


# ---------------------------------------------------------------------
# The node
# ---------------------------------------------------------------------

def _category_parts(category):
    parts = [part.strip() for part in re.split(r"[\\/]+", category or "") if part.strip() and part.strip() not in (".", "..")]
    return [re.sub(r'[<>:"|?*]', "_", part) for part in parts]


def _free_name(code, targets):
    """code, or code--DUPLICATEn when any of the files it would write already exists."""
    candidate, number = code, 0
    while any(folder.joinpath(candidate + suffix).exists() for folder, suffix in targets):
        number += 1
        candidate = f"{code}--DUPLICATE{number}"
    return candidate


def _safe_name_part(text):
    return re.sub(r'[<>:"|?*\\/]', "_", (text or "").strip())


UNCATEGORIZED = "Uncategorized"
# The Prompt Organizer library's images folder, where the category folders
# and their tag.txt files live. Falls back to this node's default folder.
LIBRARY_IMAGES = r"Z:\AI-Generations\images"
IMAGE_SUFFIXES = (".webp", ".png", ".jpg", ".jpeg")
FILE_FORMATS = ["png", "webp", "jpeg"]
METADATA_LEVELS = ["full", "normalized", "title + tags", "none"]
# Lossless WebP encoder effort (see _write).
LOSSLESS_EFFORT = 25
LOSSLESS_METHOD = 1
RESIZE_OPTIONS = ["original", "256", "384", "512", "768", "1024", "1280", "1536", "2048"]
# Frontend widget type: a text field with an inline folder-explorer icon.
FOLDER = "BASEMENT_FOLDER"


def _default_library():
    return LIBRARY_IMAGES if os.path.isdir(LIBRARY_IMAGES) else os.path.join(DEFAULT_DROP, "images")


def library_categories(root):
    """Every category folder under the library's images folder, as
    forward-slash paths (NSFW/Animals_NSFW). A folder counts when it holds a
    tag.txt or images; underscore/dot folders (kit working folders) are skipped."""
    found = []
    base = Path(root) if root else None
    if not base or not base.is_dir():
        return [UNCATEGORIZED]

    def walk(folder, depth):
        if depth > 4:
            return
        try:
            entries = sorted(folder.iterdir(), key=lambda entry: entry.name.lower())
        except OSError:
            return
        if folder != base and any(entry.is_file() and (entry.name.lower() == "tag.txt" or entry.suffix.lower() in IMAGE_SUFFIXES) for entry in entries):
            found.append(folder.relative_to(base).as_posix())
        for entry in entries:
            if entry.is_dir() and not entry.name.startswith(("_", ".")):
                walk(entry, depth + 1)

    walk(base, 0)
    return [UNCATEGORIZED] + sorted(found, key=str.lower)


def _startup_categories():
    """The dropdown's list when ComfyUI loads: the library's categories plus any
    in the default save folder. The browser re-reads it from save_folder too."""
    merged = []
    for root in (_default_library(), DEFAULT_DROP):
        for item in library_categories(root):
            if item not in merged:
                merged.append(item)
    return [UNCATEGORIZED] + sorted((item for item in merged if item != UNCATEGORIZED), key=str.lower)


def _category_tags(save_root, parts, extra_text):
    """Tags from the category's tag.txt (in the save folder, else in the
    library's images folder beside it: the originals and thumbnails folders
    mirror images, which holds the tag.txt files), else the folder names,
    plus anything typed in the tags box."""
    tags = []
    if save_root and parts:
        root = Path(save_root)
        for candidate in (root.joinpath(*parts, "tag.txt"), root.parent.joinpath("images", *parts, "tag.txt")):
            if candidate.is_file():
                tags = [line.strip() for line in candidate.read_text(encoding="utf-8-sig").splitlines() if line.strip() and not line.strip().startswith("#")]
                break
    if not tags:
        tags = list(reversed(parts))  # e.g. NSFW/Animals_NSFW -> Animals_NSFW, NSFW
    tags += [tag.strip() for tag in re.split(r"[\r\n,;]+", extra_text or "") if tag.strip()]
    unique = []
    for tag in tags:
        if tag.lower() not in (seen.lower() for seen in unique):
            unique.append(tag)
    return unique


def _resized(picture, option):
    if option in (None, "", "original"):
        return picture
    longest = int(option)
    if max(picture.size) <= longest:
        return picture
    copy = picture.copy()
    copy.thumbnail((longest, longest), Image.LANCZOS)
    return copy


def _metadata_blocks(level, file_format, name, fields, tags, prompt, extra_pnginfo, embed_workflow):
    """What to embed for one file. Returns (png_info or None, exif bytes or None, xmp text or None)."""
    if level == "none":
        return None, None, None
    parameters = _parameters_text(fields)
    if level == "full":
        xmp = _explorer_xmp(fields, tags)
    elif level == "normalized":
        xmp = _xmp([("dc:title", "alt", name), ("dc:description", "alt", fields["prompt"]), ("dc:subject", "bag", tags)])
    else:  # title + tags
        xmp = _xmp([("dc:title", "alt", name), ("dc:subject", "bag", tags)])
    if file_format == "png":
        info = PngImagePlugin.PngInfo()
        if level in ("full", "normalized"):
            info.add_text("parameters", parameters)
        if level == "full" and embed_workflow:
            if prompt is not None:
                info.add_text("prompt", json.dumps(prompt))
            if isinstance(extra_pnginfo, dict):
                for key, value in extra_pnginfo.items():
                    info.add_text(key, json.dumps(value))
        info.add_itxt("XML:com.adobe.xmp", xmp)
        return info, None, None
    exif = _exif(parameters if level in ("full", "normalized") else None)
    return None, exif, xmp


def _write(picture, path, file_format, quality, lossless_webp, webp_method, png_info, exif, xmp):
    if file_format == "png":
        picture.save(path, format="PNG", pnginfo=png_info, compress_level=4)
        return
    options = {}
    if exif:
        options["exif"] = exif
    if xmp:
        options["xmp"] = xmp.encode("utf-8")
    if file_format == "webp":
        if lossless_webp:
            # Lossless: Pillow reads quality/method as compression effort, not
            # image quality; 90/6 took ~15 s per 2688x1536 image inside ComfyUI.
            # Low effort gives the same pixels, ~4% larger, several times faster.
            picture.save(path, format="WEBP", lossless=True, quality=LOSSLESS_EFFORT, method=min(webp_method, LOSSLESS_METHOD), **options)
        else:
            picture.save(path, format="WEBP", quality=quality, method=webp_method, **options)
        return
    rgb = picture.convert("RGB") if picture.mode != "RGB" else picture
    try:
        rgb.save(path, format="JPEG", quality=quality, optimize=True, subsampling=0, **options)
    except TypeError:  # an older Pillow without JPEG XMP support
        options.pop("xmp", None)
        rgb.save(path, format="JPEG", quality=quality, optimize=True, subsampling=0, **options)


def _retry_locked(action, path, give_up_quietly=False, seconds=10.0):
    """Windows refuses to rename/delete a file another process has open
    (WinError 32): gallery and thumbnail watchers briefly open every new file
    in the output folder, the .pending one included. Retry until they let go."""
    deadline = time.monotonic() + seconds
    while True:
        try:
            return action()
        except PermissionError:
            if time.monotonic() >= deadline:
                if give_up_quietly:
                    logger.warning("[BasementUI Save] could not remove %s (still in use); delete it later", path)
                    return None
                raise
            time.sleep(0.2)


class BasementUISave:
    NAME = "Basement Image Saver"
    SEARCH_ALIASES = ["Save for BasementUI"]
    CATEGORY = "Basement/Save"
    SOURCE_REQUIRED = "Connect images or both latent and vae to Basement Image Saver."
    DESCRIPTION = ("Save images directly or decode a latent with a VAE. The first saver names each image with its G2 "
                   "code (recipe + saved byte size); chain more savers through meta_info to save other versions "
                   "(full WebP, thumbnail) under the same name plus their own prefix/suffix.")
    # category and file_format are typed as their input lists so they plug
    # straight into the next saver's category / file_format; tags is one tag
    # per line for a tags box. New outputs go last so saved links keep their slots.
    RETURN_TYPES = ("LATENT", "VAE", "IMAGE", "BASEMENTUI_META", "STRING", _startup_categories(), FILE_FORMATS, "STRING")
    RETURN_NAMES = ("latent", "vae", "images", "meta_info", "file_name", "category", "file_format", "tags")
    OUTPUT_TOOLTIPS = ("Available when latent is connected.", "Available when vae is connected.",
                       "Original images before resizing.", "", "", "The category this saver used (the first saver's when meta_info is connected).",
                       "This saver's file format.", "The tags written into the image, one per line.")
    FUNCTION = "save"
    OUTPUT_NODE = True

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "save_folder": (FOLDER, {"default": DEFAULT_DROP, "tooltip": "Where this saver writes. Its folders fill the category list; the category folder is created inside it."}),
                "category": (_startup_categories(), {"tooltip": "Folder inside the save folder. Its tag.txt (or the matching one in the library's images folder) tags the image. Ignored when meta_info is connected: the first saver's category is used."}),
                "file_format": (FILE_FORMATS, {"default": "png"}),
                "metadata": (METADATA_LEVELS, {"default": "full", "tooltip": "full: generation graph + parameters + Explorer slots (originals). normalized: the clean recipe only (library WebP). title + tags: name and tags only (thumbnails). none: nothing."}),
                "resize_longest": (RESIZE_OPTIONS, {"default": "original", "tooltip": "Shrink so the longest side is at most this many pixels. Never enlarges."}),
                "filename_prefix": ("STRING", {"default": "", "tooltip": "Added in front of the name. The Prompt Organizer imports plain G2_ names only."}),
                "filename_suffix": ("STRING", {"default": "", "tooltip": "Added after the name, before the extension, e.g. .thumb for thumbnails."}),
            },
            "optional": {
                "latent": ("LATENT", {"tooltip": "Connect with vae to decode when images is empty."}),
                "vae": ("VAE", {"tooltip": "Decodes the latent when images is empty."}),
                "meta_info": ("BASEMENTUI_META", {"tooltip": "meta_info from an earlier saver: reuse its name, category, tags and recipe instead of naming again."}),
                "file_name": ("STRING", {"forceInput": True, "tooltip": "Use this name (one per line for a batch) instead of naming; prefix/suffix still apply."}),
                "tags": ("STRING", {"default": "", "multiline": True, "tooltip": "Extra tags, one per line, added to the category's tag.txt tags."}),
                "quality": ("INT", {"default": 90, "min": 1, "max": 100, "tooltip": "WebP / JPEG quality."}),
                "lossless_webp": ("BOOLEAN", {"default": False}),
                "webp_method": ("INT", {"default": 6, "min": 0, "max": 6, "tooltip": "Lossy WebP: 0 = fastest/largest, 6 = slowest/smallest. Lossless WebP always uses a fast setting (same pixels)."}),
                "embed_workflow": ("BOOLEAN", {"default": True, "tooltip": "PNG with full metadata: keep the ComfyUI prompt and workflow."}),
                "loaded_loras": ("STRING", {"forceInput": True, "tooltip": "Final loader's loaded_loras list. Replaces automatically collected LoRAs in the saved recipe. Later savers inherit the first saver's recipe through meta_info."}),
                "images": ("IMAGE", {"tooltip": "Save an image or batch directly. Takes priority over latent and vae, skipping decoding."}),
            },
            "hidden": {"id": "UNIQUE_ID", "prompt": "PROMPT", "extra_pnginfo": "EXTRA_PNGINFO"},
        }

    @classmethod
    def VALIDATE_INPUTS(cls, category, save_folder, input_types=None):
        # The category list is re-read from save_folder in the browser, so a
        # folder added after ComfyUI started is valid too. Only reject path tricks.
        # Asking for input_types makes ComfyUI skip its own link type check,
        # which compares combo lists exactly: a category linked from another
        # saver would fail as soon as the folder list changed. The other links
        # are checked here instead.
        if ".." in re.split(r"[\\/]+", category or ""):
            return "category may not contain '..'"
        if save_folder is not None and not str(save_folder).strip():
            return "save_folder is empty"
        expected = {
            "latent": "LATENT", "vae": "VAE", "images": "IMAGE", "meta_info": "BASEMENTUI_META", "file_name": "STRING", "tags": "STRING",
            "filename_prefix": "STRING", "filename_suffix": "STRING", "quality": "INT", "webp_method": "INT",
            "lossless_webp": "BOOLEAN", "embed_workflow": "BOOLEAN", "loaded_loras": "STRING",
        }
        # Lists these combo inputs accept values from (their own options).
        choices = {"file_format": FILE_FORMATS, "metadata": METADATA_LEVELS, "resize_longest": RESIZE_OPTIONS}
        input_types = input_types or {}
        for name, received in input_types.items():
            if name == "category":
                if not isinstance(received, (list, str)):
                    return "category must come from a list or text output"
                continue
            if name in choices:
                if not (isinstance(received, list) and set(received) <= set(choices[name])):
                    return f"{name} must come from a {name} output"
                continue
            if name == "save_folder":
                if received not in (FOLDER, "STRING", "*"):
                    return "save_folder must come from a folder or text output"
                continue
            # The core lazy Switch reports a generic type until the selected branch runs.
            if name == "images" and received == "COMFY_MATCHTYPE_V3":
                continue
            wanted = expected.get(name)
            if wanted and received != wanted and received != "*":
                return f"{name} expects {wanted}, got {received}"
        if "images" not in input_types and not {"latent", "vae"} <= input_types.keys():
            return cls.SOURCE_REQUIRED
        return True

    def save(self, latent=None, vae=None, save_folder=DEFAULT_DROP, category=UNCATEGORIZED,
             file_format="png", metadata="full", resize_longest="original", filename_prefix="", filename_suffix="", meta_info=None,
             file_name=None, tags="", quality=90, lossless_webp=False, webp_method=6, embed_workflow=True,
             id=None, prompt=None, extra_pnginfo=None, loaded_loras=None, images=None):
        decode = images is None
        if decode:
            if latent is None or vae is None:
                raise ValueError(self.SOURCE_REQUIRED)
            images = vae.decode(latent["samples"])
        if len(getattr(images, "shape", ())) not in (4, 5):
            raise ValueError("The selected branch must provide an IMAGE batch to the saver.")
        if len(images.shape) == 5:  # video VAEs return frames
            images = images.reshape(-1, images.shape[-3], images.shape[-2], images.shape[-1])
        name_from = meta_info
        given_names = [line.strip() for line in str(file_name or "").splitlines() if line.strip()]
        upstream = name_from if isinstance(name_from, list) else ([name_from] if name_from else [])
        prefix = _safe_name_part(filename_prefix)
        suffix = _safe_name_part(filename_suffix)
        extension = {"png": ".png", "webp": ".webp", "jpeg": ".jpg"}[file_format]
        root = Path(save_folder or DEFAULT_DROP).expanduser()

        if not upstream:
            manager = _lora_manager()
            collected = {}
            if manager is not None:
                collector, processor, constants = manager
                collected = collector.get_metadata() or {}
            elif decode:
                raise RuntimeError("Basement Image Saver needs the LoRA Manager node pack (comfyui-lora-manager) for its metadata collector.")
            prompt_object = collected.get("current_prompt")
            original_prompt = getattr(prompt_object, "original_prompt", None) or prompt or {}
            keep = _ancestors(original_prompt, id) | {str(id)}
            params = {}
            if manager is not None:
                branch = _branch_metadata(collected, keep, constants.METADATA_CATEGORIES, original_prompt)
                params = processor.MetadataProcessor.extract_generation_params(branch, str(id))
            if loaded_loras is not None:
                params["loras"] = loaded_loras
            if not params.get("checkpoint"):
                params["checkpoint"] = _branch_model(original_prompt, keep)
            params["base_model"] = _cached_base_model(params.get("checkpoint")) or _file_base_model(_branch_model(original_prompt, keep))
            encoders = _encoders(original_prompt, keep)
            own_parts = [] if category == UNCATEGORIZED else _category_parts(category)
            own_tags = _category_tags(save_folder, own_parts, tags)

        fingerprints = None
        meta_info = []
        names = []
        try:
            for index, image in enumerate(images):
                pixels = np.clip(255.0 * image.cpu().numpy(), 0, 255).astype(np.uint8)
                source = Image.fromarray(pixels[..., 0] if pixels.shape[-1] == 1 else pixels)
                picture = _resized(source, resize_longest)
                parent = upstream[min(index, len(upstream) - 1)] if upstream else None
                given = given_names[min(index, len(given_names) - 1)] if given_names else None

                if parent:
                    parts = [part for part in str(parent.get("category", "")).split("/") if part] or [UNCATEGORIZED]
                    tag_list = list(parent.get("tags") or [])
                    fields = dict(parent.get("fields") or {})
                    base = parent.get("base") or parent.get("name")
                    files = dict(parent.get("files") or {})
                else:
                    parts = own_parts or [UNCATEGORIZED]
                    tag_list = own_tags
                    fields = _fields(params, encoders, source.width, source.height, tag_list)
                    base = None
                    files = {}

                folder = root.joinpath(*parts)
                folder.mkdir(parents=True, exist_ok=True)

                if given and base is None:
                    base = given  # a name was wired in: no G2 naming here
                    parent = parent or {"name": given}

                if base is None:
                    # First saver: write under a temporary name, measure, then
                    # name it G2 from recipe + this file's byte size (as the kit does).
                    pending = folder / f".pending-{uuid.uuid4().hex}{extension}"
                    png_info, exif, xmp = _metadata_blocks(metadata, file_format, "", fields, tag_list, prompt, extra_pnginfo, embed_workflow)
                    _write(picture, pending, file_format, quality, lossless_webp, webp_method, png_info, exif, xmp)
                    fields["original_size_bytes"] = str(pending.stat().st_size)
                    if fingerprints is None:
                        fingerprints = FingerprintDatabase(FINGERPRINT_DB)
                    result = fingerprints.create_fingerprint(fields)
                    fingerprints.save_fingerprint(result)
                    base = result.filename_code
                    name = _free_name(f"{prefix}{base}{suffix}", [(folder, extension)])
                    target = folder / f"{name}{extension}"
                    if metadata in ("normalized", "title + tags"):
                        # The title carries the final name, known only now: rewrite once.
                        png_info, exif, xmp = _metadata_blocks(metadata, file_format, name, fields, tag_list, prompt, extra_pnginfo, embed_workflow)
                        _write(picture, pending, file_format, quality, lossless_webp, webp_method, png_info, exif, xmp)
                        _retry_locked(lambda: os.replace(pending, target), pending)
                    else:
                        _retry_locked(lambda: os.replace(pending, target), pending)
                else:
                    # Later saver: the upstream saver's whole name (its prefix and
                    # suffix included) plus this saver's own prefix/suffix.
                    carried = given or parent.get("name") or base
                    name = _free_name(f"{prefix}{carried}{suffix}", [(folder, extension)])
                    target = folder / f"{name}{extension}"
                    png_info, exif, xmp = _metadata_blocks(metadata, file_format, name, fields, tag_list, prompt, extra_pnginfo, embed_workflow)
                    # Written under a temporary name and renamed once complete, so a
                    # folder watcher (AI-Toolkit's Samples tab) never reads half a file.
                    pending = folder / f".pending-{uuid.uuid4().hex}{extension}"
                    _write(picture, pending, file_format, quality, lossless_webp, webp_method, png_info, exif, xmp)
                    _retry_locked(lambda: os.replace(pending, target), pending)

                label = file_format if resize_longest in ("", "original") else f"{file_format} {resize_longest}"
                files[f"{label}{' ' + suffix if suffix else ''}"] = str(target)
                meta_info.append({
                    "base": base,
                    "name": name,
                    "category": "/".join(parts),
                    "tags": tag_list,
                    "fields": fields,
                    "files": files,
                })
                names.append(name)
                logger.info("[Basement Image Saver] %s", target)
        finally:
            if fingerprints is not None:
                fingerprints.close()

        used_category = meta_info[0]["category"] if meta_info else UNCATEGORIZED
        used_tags = "\n".join(meta_info[0]["tags"]) if meta_info else ""
        return (latent if latent is not None else ExecutionBlocker(None),
                vae if vae is not None else ExecutionBlocker(None),
                images, meta_info, "\n".join(names), used_category, file_format, used_tags)


META_OUTPUTS = (
    ("prompt", "STRING"), ("negative", "STRING"), ("seed", "INT"),
    ("steps", "INT"), ("cfg", "FLOAT"), ("sampler", "STRING"), ("scheduler", "STRING"),
    ("model", "STRING"), ("base_model", "STRING"), ("loras", "STRING"),
    ("width", "INT"), ("height", "INT"), ("vae", "STRING"), ("clip", "STRING"),
    ("txt_encoder", "STRING"), ("name", "STRING"), ("category", "STRING"),
    ("tags", "STRING"), ("original_size_bytes", "INT"), ("files", "STRING"),
)


def _meta_outputs(item):
    fields = {**item.get("fields", {}), "name": item.get("name", ""), "category": item.get("category", "")}
    fields["files"] = "\n".join(f"{kind}: {path}" for kind, path in item.get("files", {}).items())
    result = []
    for name, kind in META_OUTPUTS:
        value = fields.get(name, "")
        if value is None or str(value) in ("N/A", "Not used"):
            value = ""
        if kind == "STRING":
            result.append(str(value))
            continue
        try:
            number = Decimal(str(value))
            valid = number.is_finite() and (kind != "INT" or number == number.to_integral_value())
            converted = int(number) if valid and kind == "INT" else float(number) if valid else None
            result.append(converted if valid and (kind == "INT" or math.isfinite(converted)) else ExecutionBlocker(None))
        except InvalidOperation:
            result.append(ExecutionBlocker(None))
    return tuple(result)


class BasementUIMetaViewer:
    """Shows what Basement Image Saver wrote: name, recipe, tags and files."""
    NAME = "BasementUI Metadata Viewer"
    CATEGORY = "Basement/Save"
    DESCRIPTION = "Drop/upload an image to read its metadata and set Basement Loader, LoRA stack and Sampler Control widgets without control links. Choose targets when multiple nodes exist. Missing settings are left unchanged; unavailable files are reported. Also accepts meta_info from Save or Image Metadata."
    RETURN_TYPES = tuple(kind for _, kind in META_OUTPUTS)
    RETURN_NAMES = tuple(name for name, _ in META_OUTPUTS)
    FUNCTION = "show"
    OUTPUT_NODE = True

    @classmethod
    def INPUT_TYPES(cls):
        return {"optional": {"meta_info": ("BASEMENTUI_META",), "image": ("STRING", {"default": ""})}}

    def show(self, meta_info=None, image=""):
        if meta_info is None and image:
            # The image reader imports the resaver, which imports this module.
            from .image_metadata import read_image_metadata
            path = folder_paths.get_annotated_filepath(image)
            if not folder_paths.exists_annotated_filepath(image):
                raise ValueError('Choose an existing image.')
            meta_info = [read_image_metadata(path)[0]]
        if meta_info is None:
            meta_info = []
        items = meta_info if isinstance(meta_info, list) else [meta_info]
        return {"ui": {"basementui_meta": [json.dumps(item, ensure_ascii=False) for item in items]},
                "result": _meta_outputs(items[-1] if items else {})}


# ---------------------------------------------------------------------
# Browser helpers: folder explorer and category list for the node's JS
# ---------------------------------------------------------------------

def _list_folders(path):
    if not path:
        drives = [f"{letter}:\\" for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ" if os.path.isdir(f"{letter}:\\")]
        return {"path": "", "parent": None, "folders": drives}
    folder = Path(path)
    if not folder.is_dir():
        raise FileNotFoundError(path)
    names = []
    try:
        for entry in sorted(folder.iterdir(), key=lambda item: item.name.lower()):
            try:
                if entry.is_dir() and not entry.name.startswith(("$", ".")) and entry.name != "System Volume Information":
                    names.append(entry.name)
            except OSError:
                continue
    except PermissionError:
        pass
    parent = str(folder.parent) if folder.parent != folder else ""
    return {"path": str(folder), "parent": parent, "folders": names}


def _register_routes():
    try:
        from server import PromptServer  # pyright: ignore[reportMissingImports]
        from aiohttp import web
    except Exception as error:  # outside ComfyUI (tests)
        logger.debug("[Basement Image Saver] routes not registered: %s", error)
        return

    @PromptServer.instance.routes.get("/basementui/browse")
    async def _browse(request):
        try:
            return web.json_response(_list_folders(request.rel_url.query.get("path", "")))
        except FileNotFoundError:
            return web.json_response({"error": "That folder does not exist."}, status=404)

    @PromptServer.instance.routes.get("/basementui/categories")
    async def _categories(request):
        return web.json_response({"categories": library_categories(request.rel_url.query.get("root", ""))})


_register_routes()

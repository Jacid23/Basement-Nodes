"""Read-only native ComfyUI selectors for self-contained Basement PNG prompt cards."""

import asyncio
import hashlib
import json
import os
import stat
from io import BytesIO
from pathlib import Path
from threading import Lock

from aiohttp import web
from PIL import Image, PngImagePlugin


DEFAULT_ROOT = Path(__file__).resolve().parents[3] / "Basement" / "Prompt Library"
CAMERA_FIELDS = ("framing", "camera_angle", "composition", "lighting")
PROMPT_FIELDS = (*CAMERA_FIELDS, "location")
CARD_FIELDS = (*PROMPT_FIELDS, "theme")
CARD_KEY = "BasementPrompt"
_LOCK = Lock()
_cache = None


def library_root():
    return Path(os.environ.get("BASEMENT_VISUAL_ROOT", DEFAULT_ROOT))


def parse_card(raw):
    if not isinstance(raw, str) or len(raw) > 65536:
        raise ValueError("Missing or oversized BasementPrompt metadata")
    data = json.loads(raw)
    if not isinstance(data, dict) or type(data.get("version")) is not int or data["version"] != 1:
        raise ValueError("Unsupported prompt card version")
    card = {}
    for name in ("field", "label", "group", "text"):
        value = data.get(name)
        if not isinstance(value, str) or not value.strip() or "\0" in value:
            raise ValueError(f"Invalid {name}")
        value.encode("utf-8")
        card[name] = value.strip()
    if card["field"] not in CARD_FIELDS or card["label"].casefold() == "none":
        raise ValueError("Unsupported field or reserved label")
    return card


def card_info(field, label, group, text):
    raw = json.dumps(dict(version=1, field=field, label=label, group=group, text=text),
                     ensure_ascii=False, separators=(",", ":"))
    parse_card(raw)
    info = PngImagePlugin.PngInfo()
    info.add_itxt(CARD_KEY, raw)
    return info


def _linked(info):
    return (stat.S_ISLNK(info.st_mode)
            or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _check_directory(folder):
    if not folder.is_absolute() or ".." in folder.parts:
        raise ValueError("Invalid library directory")
    for path in (*reversed(folder.parents), folder):
        info = path.lstat()
        if _linked(info) or not stat.S_ISDIR(info.st_mode):
            raise ValueError("Linked or invalid library directory")


def _signature(info):
    # On Windows lstat and fstat disagree about creation time for copied files.
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def _scan(root):
    paths, warnings = {}, []
    pending = [root]
    while pending:
        directory = pending.pop()
        try:
            _check_directory(directory)
            entries = list(directory.iterdir())
        except (ValueError, OSError):
            warnings.append("Prompt library unavailable" if directory == root else "Skipped unreadable folder")
            continue
        for path in entries:
            if path.name.startswith("."):
                continue
            relative = path.relative_to(root)
            try:
                info = path.lstat()
            except OSError:
                warnings.append(f"Unreadable entry: {relative.as_posix()}")
                continue
            if _linked(info):
                warnings.append(f"Skipped link: {relative.as_posix()}")
            elif stat.S_ISDIR(info.st_mode):
                pending.append(path)
            elif path.suffix.casefold() == ".png":
                if stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size <= 16_000_000:
                    paths[relative] = _signature(info)
                else:
                    warnings.append(f"Skipped unsafe or oversized file: {relative.as_posix()}")
    return paths, sorted(warnings)


def _read(root, relative, signature, *, thumbnail=False):
    if relative.anchor or ".." in relative.parts or relative.suffix.casefold() != ".png":
        raise ValueError("Invalid card path")
    path = root / relative
    _check_directory(path.parent)
    info = path.lstat()
    if (_linked(info) or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
            or _signature(info) != signature):
        raise ValueError("Card changed")
    with path.open("rb") as handle:
        if _signature(os.fstat(handle.fileno())) != signature:
            raise ValueError("Card changed")
        with Image.open(handle, formats=("PNG",)) as image:
            if image.width * image.height > 12_000_000 or image.is_animated:
                raise ValueError("Expected a single small PNG")
            raw = image.text.get(CARD_KEY)
            if not isinstance(raw, PngImagePlugin.iTXt):
                raise ValueError("Missing BasementPrompt iTXt")
            card = parse_card(raw)
            if not thumbnail:
                return card
            pixels = image.convert("RGBA")
            pixels.thumbnail((384, 384), Image.Resampling.LANCZOS)
            pixels.info.clear()
            buffer = BytesIO()
            pixels.save(buffer, "WEBP", quality=82)
            return buffer.getvalue()


class Catalog:
    def __init__(self, root, signatures, issues, previous):
        self.root, self.signatures, self.issues = root, signatures, issues
        self.items, self.paths, self.cards = [], {}, {}
        self.choices = {field: {"None": ""} for field in CARD_FIELDS}
        self.revisions = {}
        self.warnings = issues.copy()
        seen = set()
        for path in sorted(signatures, key=lambda p: (p.as_posix().casefold(), p.as_posix())):
            signature = signatures[path]
            if previous and previous.signatures.get(path) == signature:
                card = previous.cards[path]
            else:
                try:
                    card = _read(root, path, signature)
                except (OSError, SyntaxError, ValueError, RecursionError, Image.DecompressionBombError):
                    card = None
            self.cards[path] = card
            if card is None:
                self.warnings.append(f"Invalid prompt card: {path.as_posix()}")
                continue
            field, label = card["field"], card["label"]
            key = field, label.casefold()
            if key in seen:
                self.warnings.append(f"Duplicate {field} label: {path.as_posix()}")
                continue
            seen.add(key)
            thumb = hashlib.sha256(f"{path.as_posix()}:{signature}".encode()).hexdigest()
            self.items.append(dict(card, value=label, thumb=thumb,
                                   folder=path.parent.as_posix() if path.parent.parts else ""))
            self.paths[thumb] = path
            self.choices[field][label] = card["text"]
            self.revisions[field, label] = thumb
        self.skipped = sum(issue != "Prompt library unavailable" for issue in self.warnings)


def load_catalog():
    global _cache
    root = library_root()
    with _LOCK:
        previous = _cache if _cache and _cache.root == root else None
        signatures, issues = _scan(root)
        if previous and previous.signatures == signatures and previous.issues == issues:
            return previous
        _cache = Catalog(root, signatures, issues, previous)
        return _cache


def _resolve(fields, selected, saved_options):
    catalog = load_catalog()
    try:
        saved = json.loads(saved_options)
    except (TypeError, ValueError, RecursionError):
        saved = {}
    result = []
    for field in fields:
        value = selected.get(field, "None")
        if isinstance(value, str) and value in catalog.choices[field]:
            result.append(catalog.choices[field][value])
            continue
        entry = saved.get(field) if isinstance(saved, dict) else None
        if (isinstance(value, str) and value and isinstance(entry, dict) and entry.get("value") == value
                and isinstance(entry.get("text"), str) and entry["text"].strip()):
            result.append(entry["text"])
        else:
            raise ValueError(f"Missing {field} card. Choose an available option or None.")
    return result


def _sentences(*parts):
    sentences = []
    for part in parts:
        phrase = part.strip().rstrip(",;:").rstrip()
        if phrase:
            sentences.append(phrase if phrase.endswith((".", "!", "?", "…")) else phrase + ".")
    return " ".join(sentences)


def _combine(camera_parts, light, location, prompt):
    camera = ""
    for part in camera_parts:
        phrase = part.strip().rstrip(",;:").rstrip()
        if phrase:
            if camera:
                camera += " " if camera.endswith((".", "!", "?", "…")) else ", "
            camera += phrase
    if location:
        prompt = _sentences(prompt, location)
    if camera or light:
        prompt = _sentences(camera, light, prompt)
    return prompt, camera, light, location


class _Selector:
    CATEGORY = "Basement/Prompt"
    FUNCTION = "compose"

    @classmethod
    def INPUT_TYPES(cls):
        catalog = load_catalog()
        return {
            "required": {field: (list(catalog.choices[field]), {"default": "None"}) for field in cls.FIELDS},
            "optional": {"prompt": ("STRING", {"forceInput": True}),
                         "saved_options": ("STRING", {"default": "{}"})},
        }

    @classmethod
    def VALIDATE_INPUTS(cls, saved_options="{}", **inputs):
        # Connected values arrive as None during native validation.
        try:
            _resolve(cls.FIELDS, {k: v for k, v in inputs.items() if v is not None}, saved_options)
        except ValueError as error:
            return str(error)
        return True

    @classmethod
    def IS_CHANGED(cls, **inputs):
        catalog = load_catalog()
        return tuple(catalog.revisions.get((field, inputs.get(field))) for field in cls.FIELDS)


class BasementSceneLoader(_Selector):
    FIELDS = PROMPT_FIELDS
    RETURN_TYPES = ("STRING",) * 4
    RETURN_NAMES = ("prompt", "camera", "lighting", "location")

    def compose(self, framing, camera_angle, composition, lighting, location, prompt="", saved_options="{}"):
        *camera, light, scene = _resolve(self.FIELDS, locals(), saved_options)
        return _combine(camera, light, scene, prompt)


class BasementCameraLighting(_Selector):
    DEPRECATED = True
    FIELDS = CAMERA_FIELDS
    RETURN_TYPES = ("STRING",) * 3
    RETURN_NAMES = ("prompt", "camera", "lighting")

    def compose(self, framing, camera_angle, composition, lighting, prompt="", saved_options="{}"):
        *camera, light = _resolve(self.FIELDS, locals(), saved_options)
        return _combine(camera, light, "", prompt)[:3]


class BasementLocation(_Selector):
    DEPRECATED = True
    FIELDS = ("location",)
    RETURN_TYPES = ("STRING", "STRING")
    RETURN_NAMES = ("prompt", "location")

    def compose(self, location, prompt="", saved_options="{}"):
        text, = _resolve(self.FIELDS, locals(), saved_options)
        return (_sentences(prompt, text) if text else prompt), text


async def visual_catalog(request):
    catalog = await asyncio.to_thread(load_catalog)
    # Do not publish the paths of ignored files, which may be unrelated to the library.
    warnings = sorted({warning.split(":", 1)[0] for warning in catalog.warnings})
    return web.json_response(dict(items=catalog.items, warnings=warnings, skipped=catalog.skipped),
                             headers={"Cache-Control": "private, no-cache"})


async def visual_thumbnail(request):
    thumb = request.match_info["thumb"]
    catalog = _cache
    if not catalog or catalog.root != library_root() or thumb not in catalog.paths:
        raise web.HTTPNotFound()
    path = catalog.paths[thumb]
    headers = {"ETag": f'"{thumb}"', "Cache-Control": "private, no-cache",
               "X-Content-Type-Options": "nosniff"}
    try:
        if any(tag.value in {thumb, "*"} for tag in request.if_none_match or ()):
            _check_directory((catalog.root / path).parent)
            info = (catalog.root / path).lstat()
            if not _linked(info) and info.st_nlink == 1 and _signature(info) == catalog.signatures[path]:
                return web.Response(status=304, headers=headers)
            raise web.HTTPNotFound()
        data = await asyncio.to_thread(_read, catalog.root, path, catalog.signatures[path], thumbnail=True)
    except (OSError, SyntaxError, ValueError, RecursionError, Image.DecompressionBombError):
        raise web.HTTPNotFound() from None
    return web.Response(body=data, content_type="image/webp", headers=headers)


def register_routes():
    from server import PromptServer

    routes = PromptServer.instance.routes
    routes.get("/basement/visual-catalog")(visual_catalog)
    routes.get("/basement/visual-thumbnail/{thumb}")(visual_thumbnail)

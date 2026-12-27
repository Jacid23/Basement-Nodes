"""Loopback-only imports and reversible moves for the local scene card library."""

import asyncio
import json
import os
import re
import secrets
import tempfile
from io import BytesIO
from ipaddress import ip_address
from pathlib import Path, PureWindowsPath
from threading import Lock
from urllib.parse import urlsplit

from aiohttp import BodyPartReader, web
from aiohttp.http_exceptions import HttpProcessingError
from PIL import Image, ImageOps, PngImagePlugin

from . import library_folders
from .visual_selectors import (
    CARD_KEY, _check_directory, _linked, _read, _scan, _signature, card_info, card_value, library_root,
    LINE_PATHS, load_catalog, parse_card, uses_lines,
)


_LOCK = Lock()
_MAX_BYTES = 16_000_000
_FIELDS = {"field", "label", "group", "text"}
_FOLDERS = {
    "framing": "Camera/Framing",
    "camera_angle": "Camera/Angle",
    "composition": "Camera/Composition",
    "lighting": "Lighting",
    "location": "Scenes",
    "theme": "Themes",
    "custom": "Custom",
}


class CardError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def _loopback(address):
    ip = ip_address(address)
    if ip.version == 6 and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_loopback


def _local(request):
    headers = request.headers
    peer = request.transport and request.transport.get_extra_info("peername")
    if (not isinstance(peer, tuple) or not peer
            or headers.getall("X-Basement-Scene", []) != ["1"]
            or len(headers.getall("Host", [])) != 1
            or any(h in headers for h in ("Forwarded", "X-Forwarded-For", "X-Real-IP"))):
        return False
    try:
        host = headers["Host"].lower()
        authority = urlsplit("//" + host)
        if (not _loopback(peer[0]) or authority.netloc != host or authority.username is not None
                or authority.port == 0 or not authority.hostname or "%" in host
                or (authority.hostname != "localhost" and not _loopback(authority.hostname))):
            return False
    except ValueError:
        return False
    origins = headers.getall("Origin", [])
    return not origins or origins == [f"{request.scheme}://{host}"]


async def _multipart(request):
    if request.content_type != "multipart/form-data":
        raise CardError(400, "Choose an image to import.")
    if (request.content_length or 0) > _MAX_BYTES + 300_000:
        raise CardError(413, "The upload is too large.")
    parts = {}
    reader = await request.multipart()
    async for part in reader:
        if (not isinstance(part, BodyPartReader) or part.name not in _FIELDS | {"image", "from_comment", "replace_thumb"}
                or part.name in parts):
            raise CardError(400, "Use one image and one set of card details.")
        data = bytearray()
        limit = _MAX_BYTES if part.name == "image" else 262_144
        while chunk := await part.read_chunk(65536):
            data.extend(chunk)
            if len(data) > limit:
                raise CardError(413, "Use an image up to 16 MB and shorter card details.")
        parts[part.name] = data if part.name == "image" else data.decode("utf-8")
    image = parts.pop("image", None)
    replace_thumb = parts.pop("replace_thumb", None)
    if replace_thumb is not None and (
            set(parts) != _FIELDS or parts["field"] != "custom" or not re.fullmatch(r"[0-9a-f]{64}", replace_thumb)):
        raise CardError(400, "Editing requires a custom card and its current thumbnail identifier.")
    comment = set(parts) == {"from_comment", "label", "group"} and parts["from_comment"] == "1"
    if not image or (parts and set(parts) != _FIELDS and not comment):
        raise CardError(400, "Choose a PNG card or supply an image and all four card details.")
    return image, parts, replace_thumb


async def _json_body(request, limit):
    if request.content_type != "application/json":
        raise CardError(400, "Expected a JSON request.")
    data = bytearray()
    async for chunk in request.content.iter_chunked(2048):
        data.extend(chunk)
        if len(data) > limit:
            raise CardError(413, "The request is too large.")
    return json.loads(data)


async def _identifier(request, key):
    obj = await _json_body(request, 2048)
    if (not isinstance(obj, dict) or set(obj) != {key} or not isinstance(obj[key], str)
            or not re.fullmatch(r"[0-9a-f]{64}", obj[key])):
        raise CardError(400, "Invalid card identifier.")
    return obj[key]


def _png_comment(source):
    if source.format != "PNG":
        raise CardError(400, "Choose a PNG with a Comment or Description.")
    for key in ("Comment", "Description"):
        value = source.text.get(key)
        if not isinstance(value, str) or not value.strip():
            continue
        text = value.strip()
        if len(text) > 8000:
            raise CardError(413, "Use a PNG comment up to 8,000 characters.")
        if text.startswith(("{", "[")):
            try:
                json.loads(text)
            except json.JSONDecodeError:
                pass
            else:
                raise CardError(400, "Enter the prompt as plain text instead of JSON.")
        return text
    raise CardError(400, "No PNG Comment or Description found. Enter the prompt on a new card.")


def _prepare(image, fields):
    try:
        with Image.open(BytesIO(image), formats=("PNG", "JPEG", "WEBP")) as source:
            if source.width * source.height > 12_000_000:
                raise CardError(413, "Choose an image up to 12 megapixels.")
            if getattr(source, "is_animated", False):
                raise CardError(400, "Choose a still image.")
            if "from_comment" in fields:
                fields = dict(field="custom", label=fields["label"], group=fields["group"],
                              text=_png_comment(source))
            if fields:
                raw = json.dumps({"version": 1, **fields}, ensure_ascii=False, separators=(",", ":"))
            else:
                raw = source.text.get(CARD_KEY) if source.format == "PNG" else None
                if not isinstance(raw, PngImagePlugin.iTXt):
                    raise CardError(400, "No embedded prompt card. Enter the card details.")
            card = parse_card(raw)
            pixels = ImageOps.exif_transpose(source)
            pixels.thumbnail((512, 512), Image.Resampling.LANCZOS)
            pixels = pixels.convert("RGBA" if pixels.has_transparency_data else "RGB")
            pixels.info.clear()
            return pixels, card
    except (OSError, SyntaxError, ValueError, RecursionError, Image.DecompressionBombError) as exc:
        raise CardError(400, "Check the card details and use a valid PNG, JPEG or WebP.") from exc


def _component(value):
    clean = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "-", value)[:80].strip(". ")
    if not clean:
        raise CardError(400, "Choose a name with letters or numbers.")
    return "_" + clean if PureWindowsPath(clean).is_reserved() else clean


def _folder(root, relative):
    _check_directory(root)
    for name in relative.parts:
        if name in (".", "..") or PureWindowsPath(name).anchor or "/" in name or "\\" in name:
            raise CardError(400, "Invalid card folder.")
        root /= name
        root.mkdir(exist_ok=True)
        _check_directory(root)
    return root


def _move(source, destination, signature):
    _check_directory(source.parent)
    _check_directory(destination.parent)
    info = source.lstat()
    if _linked(info) or info.st_nlink != 1 or _signature(info) != signature:
        raise CardError(409, "Card changed. Refresh the library.")
    # Windows rename fails on a collision. POSIX rename would replace the file.
    if os.name == "nt":
        source.rename(destination)
    else:
        os.link(source, destination, follow_symlinks=False)
        source.unlink()


def _unique(catalog, card):
    key = card_value(card).casefold()
    if any(value.casefold() == key for value in catalog.choices[card["field"]]):
        raise CardError(409, "That label already exists in this group." if card["field"] == "custom"
                        else "That label already exists in this category.")


def _destination(root, card):
    field, group = card["field"], card["group"]
    if uses_lines(root):
        # A disconnected library must not turn into a new, empty local tree.
        _check_directory(root)
        if field == "custom":
            if group in load_catalog().folders:
                return Path(group)
            if "/" in group or "\\" in group:
                raise CardError(400, "Select an existing numbered folder or enter a single group name.")
        else:
            folder = Path(LINE_PATHS[field])
            if field == "location" or (field == "framing" and group != "General"):
                folder /= _component(group)
            return folder
    folder = Path(_FOLDERS[field])
    if field in ("location", "custom"):
        folder /= _component(group)
    return folder


def _import(root, image, fields, replace_thumb=None):
    pixels, card = _prepare(image, fields)
    if not root.is_absolute() or ".." in root.parts:
        raise CardError(400, "Invalid card library path.")
    folder = _destination(root, card)
    relative = folder / (_component(card["label"]) + ".png")
    if replace_thumb is None:
        # A new installation has neither Basement nor its Prompt Library yet.
        parent = root.parent
        while parent != parent.parent and not parent.exists():
            parent = parent.parent
        _folder(parent, root.relative_to(parent))
        _unique(load_catalog(), card)
        _folder(root, folder)
    else:
        catalog = load_catalog()
        if card["field"] != "custom" or catalog.paths.get(replace_thumb) != relative:
            raise CardError(409, "Card missing, moved or changed. Refresh the library.")
        current = _read(root, relative, catalog.signatures[relative])
        # Different names can sanitize to the same Windows filename.
        if current["field"] != "custom" or card_value(current) != card_value(card):
            raise CardError(409, "Editing requires the same custom group and label.")
    destination = root / relative
    handle = tempfile.NamedTemporaryFile(dir=destination.parent, prefix=".card-", delete=False)
    pending = Path(handle.name)
    try:
        with handle:
            pixels.save(handle, "PNG", pnginfo=card_info(**card))
        # Stage first, then preserve the original and refuse to replace any intervening file.
        token = _archive(root, replace_thumb) if replace_thumb is not None else None
        try:
            _move(pending, destination, _signature(pending.lstat()))
        except (CardError, OSError, ValueError):
            if token:
                _restore(root, token)
            raise
    finally:
        pending.unlink(missing_ok=True)
    return relative


def _archive(root, thumb):
    catalog = load_catalog()
    relative = catalog.paths.get(thumb)
    if relative is None:
        raise CardError(404, "Card missing or changed. Refresh the library.")
    signature = catalog.signatures[relative]
    _read(root, relative, signature)
    token = secrets.token_hex(32)
    archived = _folder(root, Path(".archive")) / token
    archived.mkdir()
    folder = _folder(archived, relative.parent)
    _move(root / relative, folder / relative.name, signature)
    return token


def _restore(root, token):
    archived = root / ".archive" / token
    _check_directory(archived)
    files, warnings = _scan(archived)
    if len(files) != 1 or warnings:
        raise CardError(404, "Archived card missing or changed.")
    relative, signature = next(iter(files.items()))
    card = _read(archived, relative, signature)
    _unique(load_catalog(), card)
    folder = _folder(root, relative.parent)
    _move(archived / relative, folder / relative.name, signature)
    for empty in (archived / relative).parents:
        if empty == archived.parent:
            break
        try:
            _check_directory(empty)
            empty.rmdir()
        except (OSError, ValueError):
            break


def _mutate(operation, *args):
    with _LOCK:
        if operation is library_folders.manage:
            return operation(*args)
        root = library_root()
        result = operation(root, *args)
        catalog = load_catalog()
        if operation is _import:
            for item in catalog.items:
                if catalog.paths[item["thumb"]] == result:
                    return {"ok": True, "item": item}
            raise CardError(409, "The saved card changed. Refresh the library.")
        return {"ok": True, **({"token": result} if result else {})}


def _handler(operation, key=None):
    async def handle(request):
        try:
            if not _local(request):
                raise CardError(403, "Manage cards from ComfyUI on localhost.")
            if operation is library_folders.manage:
                args = (await _json_body(request, 16384),)
            else:
                args = (await _identifier(request, key),) if key else await _multipart(request)
            return web.json_response(await asyncio.to_thread(_mutate, operation, *args))
        except (CardError, library_folders.FolderError) as exc:
            status, message = exc.status, str(exc)
        except FileExistsError:
            status, message = 409, "A file with that name already exists."
        except FileNotFoundError:
            status, message = 404, "Card or folder missing. Refresh the library."
        except web.HTTPRequestEntityTooLarge:
            status, message = 413, "The upload is too large."
        except (ValueError, SyntaxError, RecursionError, HttpProcessingError, Image.DecompressionBombError):
            status, message = 400, "Invalid request, card or library path."
        except OSError:
            status, message = 500, "Cannot update the card library. Check folder permissions."
        return web.json_response({"error": message}, status=status)
    return handle


def register_routes():
    from server import PromptServer

    routes = PromptServer.instance.routes
    routes.post("/basement/scene-cards/library")(_handler(library_folders.manage))
    routes.post("/basement/scene-cards/import")(_handler(_import))
    routes.post("/basement/scene-cards/archive")(_handler(_archive, "thumb"))
    routes.post("/basement/scene-cards/restore")(_handler(_restore, "token"))

# BasementUI Re-save Library: gives images already in the Prompt Organizer
# library the same metadata "Basement Image Saver" writes for a new
# generation, without touching their pixels or their names.
#
# For each finished G2_ WebP under <library>\images\<folder> (and its
# thumbnail under thumbnails\), only the EXIF and XMP chunks inside the WebP
# container are replaced; the image data chunks are copied byte for byte, so
# lossless and lossy files alike keep exactly the same pixels. The recipe is
# read from the file itself (its EXIF "parameters" text, else the PNG
# original's), tags come from the folder's tag.txt, and the metadata blocks
# are built by basementui_save._metadata_blocks, the saver's own code, so a
# re-saved file and a fresh generation cannot drift apart.
#
# Never renames anything (the G2 name is the record's identity), never
# touches PNG originals, never writes outside the library. Dry run is the
# default: it reports what would change and writes nothing.

import logging
import os
import re
import struct
import time
from pathlib import Path

from .basementui_save import METADATA_LEVELS, UNCATEGORIZED, _category_tags, _metadata_blocks

logger = logging.getLogger(__name__)

G2_NAME = re.compile(r"^G2_[A-Z0-9]{24}$")
PARAMETER_KEYS = {
    "Steps": "steps", "Sampler": "sampler", "Schedule type": "scheduler", "CFG scale": "cfg", "Seed": "seed",
    "Model": "model", "Base model": "base_model", "VAE": "vae", "CLIP": "clip", "Text encoder": "txt_encoder",
    "Lora": "loras", "Original size": "original_size_bytes", "Size": "size",
}
IMAGE_CHUNKS = (b"VP8 ", b"VP8L", b"ALPH", b"ANIM", b"ANMF", b"ICCP")


# ---------------------------------------------------------------------
# WebP container (RIFF) read / write
# ---------------------------------------------------------------------

def _read_chunks(data):
    if len(data) < 12 or data[:4] != b"RIFF" or data[8:12] != b"WEBP":
        raise ValueError("not a WebP file")
    chunks, index = [], 12
    while index + 8 <= len(data):
        fourcc = data[index:index + 4]
        size = struct.unpack("<I", data[index + 4:index + 8])[0]
        payload = data[index + 8:index + 8 + size]
        if len(payload) != size:
            raise ValueError("truncated WebP chunk")
        chunks.append((fourcc, payload))
        index += 8 + size + (size & 1)
    return chunks


def _write_chunks(chunks):
    body = b"WEBP" + b"".join(fourcc + struct.pack("<I", len(payload)) + payload + (b"\0" if len(payload) & 1 else b"") for fourcc, payload in chunks)
    return b"RIFF" + struct.pack("<I", len(body)) + body


def _canvas_size(chunks):
    for fourcc, payload in chunks:
        if fourcc == b"VP8X" and len(payload) >= 10:
            return 1 + int.from_bytes(payload[4:7], "little"), 1 + int.from_bytes(payload[7:10], "little")
        if fourcc == b"VP8L" and len(payload) >= 5:
            bits = int.from_bytes(payload[1:5], "little")
            return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
        if fourcc == b"VP8 " and len(payload) >= 10:
            return int.from_bytes(payload[6:8], "little") & 0x3FFF, int.from_bytes(payload[8:10], "little") & 0x3FFF
    raise ValueError("no image data in WebP")


def _with_metadata(chunks, exif, xmp):
    """Same image chunks, new EXIF/XMP, VP8X flags set to match."""
    kept = [(fourcc, payload) for fourcc, payload in chunks if fourcc not in (b"EXIF", b"XMP ")]
    width, height = _canvas_size(chunks)
    vp8x = next((payload for fourcc, payload in kept if fourcc == b"VP8X"), None)
    flags = vp8x[0] if vp8x else 0
    if not vp8x:
        for fourcc, payload in kept:
            if fourcc == b"VP8L" and len(payload) >= 5 and (int.from_bytes(payload[1:5], "little") >> 28) & 1:
                flags |= 0x10  # alpha
            if fourcc == b"ALPH":
                flags |= 0x10
    flags = (flags & ~0x0C) | (0x08 if exif else 0) | (0x04 if xmp else 0)
    header = bytes([flags, 0, 0, 0]) + (width - 1).to_bytes(3, "little") + (height - 1).to_bytes(3, "little")
    rest = [(fourcc, payload) for fourcc, payload in kept if fourcc != b"VP8X"]
    out = [(b"VP8X", header)] + rest
    if exif:
        out.append((b"EXIF", exif))
    if xmp:
        out.append((b"XMP ", xmp))
    return out


# ---------------------------------------------------------------------
# Recipe from the file itself
# ---------------------------------------------------------------------

def _exif_user_comment(exif):
    """EXIF (TIFF) -> ExifIFD -> UserComment, decoded by its 8-byte prefix."""
    tiff = exif[6:] if exif.startswith(b"Exif\0\0") else exif
    if len(tiff) < 8 or tiff[:2] not in (b"II", b"MM"):
        return None
    order = "<" if tiff[:2] == b"II" else ">"
    u16 = lambda at: struct.unpack(order + "H", tiff[at:at + 2])[0]
    u32 = lambda at: struct.unpack(order + "I", tiff[at:at + 4])[0]

    def entries(offset):
        if offset + 2 > len(tiff):
            return
        for n in range(u16(offset)):
            at = offset + 2 + n * 12
            if at + 12 > len(tiff):
                return
            yield u16(at), u32(at + 4), u32(at + 8)

    exif_ifd = next((value for tag, _, value in entries(u32(4)) if tag == 0x8769), None)
    if exif_ifd is None:
        return None
    for tag, count, value in entries(exif_ifd):
        if tag == 0x9286 and value + count <= len(tiff):
            raw = tiff[value:value + count]
            prefix, text = raw[:8], raw[8:]
            if prefix.startswith(b"UNICODE"):
                try:
                    return text.decode("utf-16-be" if order == ">" else "utf-16-le")
                except UnicodeDecodeError:
                    return text.decode("utf-16-be", errors="replace")
            return text.decode("utf-8", errors="replace").rstrip("\0")
    return None


def _png_parameters(path):
    try:
        data = Path(path).read_bytes()
    except OSError:
        return None
    index = 8
    while index + 8 <= len(data):
        size = struct.unpack(">I", data[index:index + 4])[0]
        kind = data[index + 4:index + 8]
        payload = data[index + 8:index + 8 + size]
        if kind == b"tEXt" and payload.startswith(b"parameters\0"):
            return payload[len(b"parameters\0"):].decode("latin-1")
        if kind == b"iTXt" and payload.startswith(b"parameters\0"):
            # keyword\0 flag method language\0 translated\0 text
            at = len(b"parameters\0")
            compressed = payload[at] == 1
            language_end = payload.index(b"\0", at + 2)
            translated_end = payload.index(b"\0", language_end + 1)
            text = payload[translated_end + 1:]
            if compressed:
                import zlib
                text = zlib.decompress(text)
            return text.decode("utf-8", errors="replace")
        if kind == b"IEND":
            break
        index += 12 + size
    return None


def _parse_parameters(text):
    """A1111 "parameters" text -> the saver's normalized field names."""
    fields = {}
    lines = text.splitlines()
    parameter_index = None
    for n in range(len(lines) - 1, -1, -1):
        if lines[n].lstrip().startswith("Steps:") or ", Seed: " in lines[n]:
            parameter_index = n
            break
    body = lines[:parameter_index] if parameter_index is not None else lines
    prompt_lines = []
    for line in body:
        if line.startswith("Negative prompt:"):
            fields["negative"] = line[len("Negative prompt:"):].strip()
        else:
            prompt_lines.append(line)
    prompt = "\n".join(prompt_lines).strip()
    if prompt:
        fields["prompt"] = prompt
    if parameter_index is not None:
        for pair in lines[parameter_index].split(", "):
            if ": " not in pair:
                continue
            key, value = pair.split(": ", 1)
            name = PARAMETER_KEYS.get(key.strip())
            if name:
                fields[name] = value.strip()
    return fields


def _saver_fields(parsed, width, height, tags):
    """The same dict `basementui_save._fields` builds for a generation."""
    get = lambda key, default="N/A": parsed.get(key) or default
    size = parsed.get("size", "")
    if "x" in size:
        width, height = (part.strip() for part in size.split("x", 1))
    fields = {
        "prompt": get("prompt"),
        "negative": parsed.get("negative") or "Not used",
        "model": get("model"),
        "base_model": get("base_model"),
        "vae": get("vae"),
        "clip": get("clip"),
        "txt_encoder": get("txt_encoder"),
        "loras": get("loras"),
        "tags": "; ".join(tags) if tags else "N/A",
        "steps": get("steps"),
        "cfg": get("cfg"),
        "sampler": get("sampler"),
        "scheduler": get("scheduler"),
        "seed": get("seed"),
        "width": str(width),
        "height": str(height),
    }
    if parsed.get("original_size_bytes"):
        fields["original_size_bytes"] = parsed["original_size_bytes"]
    return fields


# ---------------------------------------------------------------------
# One image
# ---------------------------------------------------------------------

def _replace_file(path, data):
    temporary = path.with_name(f".{path.name}.resave-tmp")
    temporary.write_bytes(data)
    os.replace(temporary, path)


def resave_image(root, webp, webp_level, thumb_level, write):
    """Re-writes one library image (and its thumbnail). Returns (changed_files, detail)."""
    images = root / "images"
    relative_dir = webp.parent.relative_to(images)
    parts = [part for part in relative_dir.parts if part]
    name = webp.stem
    data = webp.read_bytes()
    chunks = _read_chunks(data)
    exif_chunk = next((payload for fourcc, payload in chunks if fourcc == b"EXIF"), b"")
    text = _exif_user_comment(exif_chunk) if exif_chunk else None
    source = "webp"
    if not text or "Steps:" not in text:
        original = root / "originals" / relative_dir / f"{name}.png"
        text = _png_parameters(original)
        source = "png"
    if not text:
        raise ValueError("no recipe in the WebP or its PNG original")
    parsed = _parse_parameters(text)
    if not parsed.get("prompt"):
        raise ValueError(f"recipe from the {source} has no prompt")
    width, height = _canvas_size(chunks)
    tags = _category_tags(str(images), parts or [UNCATEGORIZED], "")
    fields = _saver_fields(parsed, width, height, tags)

    planned = []
    _, exif, xmp = _metadata_blocks(webp_level, "webp", name, fields, tags, None, None, False)
    planned.append((webp, chunks, exif, xmp))
    thumb = root / "thumbnails" / relative_dir / f"{name}.thumb.webp"
    if thumb.is_file() and thumb_level:
        thumb_chunks = _read_chunks(thumb.read_bytes())
        _, t_exif, t_xmp = _metadata_blocks(thumb_level, "webp", f"{name}.thumb", fields, tags, None, None, False)
        planned.append((thumb, thumb_chunks, t_exif, t_xmp))

    changed = 0
    for path, old_chunks, new_exif, new_xmp in planned:
        exif_bytes = (new_exif[6:] if new_exif and new_exif.startswith(b"Exif\0\0") else new_exif) or b""
        xmp_bytes = new_xmp.encode("utf-8") if new_xmp else b""
        new_chunks = _with_metadata(old_chunks, exif_bytes, xmp_bytes)
        # Pixels must be untouched: every image chunk identical, in order.
        before = [(fourcc, payload) for fourcc, payload in old_chunks if fourcc in IMAGE_CHUNKS]
        after = [(fourcc, payload) for fourcc, payload in new_chunks if fourcc in IMAGE_CHUNKS]
        if before != after:
            raise ValueError(f"image data would change in {path.name}; skipped")
        out = _write_chunks(new_chunks)
        if out == path.read_bytes():
            continue
        # Read back what we are about to write before replacing the file.
        check = _read_chunks(out)
        if [(f, p) for f, p in check if f in IMAGE_CHUNKS] != before:
            raise ValueError(f"verification failed for {path.name}; skipped")
        changed += 1
        if write:
            _replace_file(path, out)
    return changed, f"{source} recipe"


class BasementUIResaveLibrary:
    NAME = "BasementUI Re-save Library"
    CATEGORY = "Basement/Save"
    DESCRIPTION = ("Gives images already in the Prompt Organizer library the same metadata Basement Image Saver writes "
                   "for a new generation. Only the metadata inside each WebP is replaced; pixels and names never "
                   "change and PNG originals are not touched. Dry run first.")
    RETURN_TYPES = ("STRING",)
    RETURN_NAMES = ("report",)
    FUNCTION = "run"
    OUTPUT_NODE = True

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "library_root": ("STRING", {"default": r"Z:\AI-Generations", "tooltip": "The library folder that holds images\\, thumbnails\\ and originals\\."}),
                "folder": ("STRING", {"default": "", "tooltip": "Part of the library under images\\: a tier (XX) or a category (XX/Cyborg_XX). Empty = the whole library."}),
                "webp_metadata": (METADATA_LEVELS, {"default": "full", "tooltip": "Metadata for the full-size WebP, as on the saver."}),
                "thumbnail_metadata": (METADATA_LEVELS, {"default": "title + tags", "tooltip": "Metadata for the .thumb.webp next to it."}),
                "dry_run": ("BOOLEAN", {"default": True, "tooltip": "On: only report what would change. Off: write the files."}),
                "limit": ("INT", {"default": 0, "min": 0, "max": 1000000, "tooltip": "Stop after this many images (0 = all). Handy for a first test."}),
            },
        }

    @classmethod
    def IS_CHANGED(cls, **kwargs):
        return float("nan")  # always run: the files on disk are the input

    def run(self, library_root, folder, webp_metadata, thumbnail_metadata, dry_run, limit):
        root = Path(library_root.strip().strip('"'))
        images = root / "images"
        if not images.is_dir():
            raise ValueError(f"Not a BasementUI library (no images folder): {root}")
        scope = images.joinpath(*[part for part in re.split(r"[\\/]+", folder or "") if part and part not in (".", "..")])
        if not scope.is_dir():
            raise ValueError(f"Folder not found in the library: {scope}")
        files = sorted(path for path in scope.rglob("*.webp") if G2_NAME.match(path.stem) and not path.name.endswith(".thumb.webp"))
        if limit:
            files = files[:limit]
        progress = None
        try:
            import comfy.utils  # pyright: ignore[reportMissingImports]
            progress = comfy.utils.ProgressBar(len(files))
        except Exception:
            pass
        started = time.time()
        done = changed = unchanged = 0
        skipped = []
        for webp in files:
            try:
                count, _ = resave_image(root, webp, webp_metadata, None if thumbnail_metadata == "none" else thumbnail_metadata, not dry_run)
                done += 1
                changed += count
                unchanged += 1 if count == 0 else 0
            except Exception as error:  # one bad file never stops the run
                skipped.append(f"{webp.relative_to(images)}: {error}")
            if progress:
                progress.update(1)
            if (done + len(skipped)) % 500 == 0:
                logger.info("[BasementUI Re-save] %d / %d", done + len(skipped), len(files))
        mode = "DRY RUN - nothing written" if dry_run else "WRITTEN"
        lines = [
            f"{mode} | {scope}",
            f"{len(files)} images | {changed} files {'would change' if dry_run else 'changed'} | {unchanged} already matching | {len(skipped)} skipped | {time.time() - started:.1f}s",
            f"WebP metadata: {webp_metadata} | thumbnails: {thumbnail_metadata}",
        ]
        if skipped:
            lines.append("Skipped:")
            lines.extend(skipped[:50])
            if len(skipped) > 50:
                lines.append(f"... and {len(skipped) - 50} more")
        report = "\n".join(lines)
        logger.info("[BasementUI Re-save] %s", report.replace("\n", " | "))
        return {"ui": {"text": [report]}, "result": (report,)}

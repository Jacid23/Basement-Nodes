"""Locate preview art for a registered model without opening model weights."""

import re
import stat
from pathlib import Path, PureWindowsPath


_IMG_SUFFIXES = (
    ".preview.png", ".preview.jpg", ".preview.jpeg", ".preview.webp",
    ".preview.gif", ".png", ".jpg", ".jpeg", ".webp", ".gif",
)


def _linked(info):
    return (stat.S_ISLNK(info.st_mode)
            or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _valid_part(name):
    return (name and name not in (".", "..") and not name.endswith((" ", "."))
            and not re.search(r'[<>:"/\\|?*\x00-\x1f]', name) and not PureWindowsPath(name).is_reserved())


def _find_image(folder, filename):
    # Prefer the existing basename convention over files retaining the weight suffix.
    for stem in (Path(filename).stem, filename):
        for suffix in _IMG_SUFFIXES:
            image = folder / (stem + suffix)
            try:
                info = image.lstat()
            except FileNotFoundError:
                continue
            if stat.S_ISREG(info.st_mode) and not _linked(info):
                return image
    return None


def find_thumbnail(root: Path, kind: str, name: str, registered_file: str | None) -> Path | None:
    """Search one mirrored model path or a first-level mount containing its weight.

    The caller obtains registered_file from ComfyUI, never from the HTTP client.
    A mount can point higher up the tree than ComfyUI's model directory.
    """
    if kind not in ("loras", "diffusion_models") or not registered_file or not isinstance(name, str):
        return None
    parts = name.replace("\\", "/").split("/")
    if not all(map(_valid_part, parts)):
        return None
    registered = Path(registered_file)
    if not registered.is_absolute() or registered.name.casefold() != parts[-1].casefold():
        return None
    try:
        folder = Path(root) / kind
        if not folder.is_absolute() or _linked(folder.lstat()):
            return None
        parents = parts[:-1]
        if parents:
            folder /= parents[0]
            parents = parents[1:]
            if _linked(folder.lstat()):
                # Resolve only this configured mount. Derive its subpath from the
                # registered model, rejecting unrelated destinations and loops.
                folder = folder.resolve(strict=True)
                actual = registered.resolve(strict=True).relative_to(folder)
                if actual.name.casefold() != parts[-1].casefold():
                    return None
                parents = actual.parts[:-1]
        for part in parents:
            folder /= part
            if _linked(folder.lstat()):
                return None
        return _find_image(folder, parts[-1])
    except (OSError, RuntimeError, ValueError):
        # A missing, unmounted or inaccessible library is a preview miss.
        return None

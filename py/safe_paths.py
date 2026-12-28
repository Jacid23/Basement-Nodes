"""Server-owned roots for local libraries, uploads and generated files."""

import json
import re
import stat
from pathlib import Path, PureWindowsPath


CONFIG_NAME = "basement_paths.json"


def _linked(info):
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def _text(value):
    if not isinstance(value, (str, Path)):
        raise ValueError("Expected a folder or file name.")
    text = str(value)
    if any(ord(char) < 32 for char in text):
        raise ValueError("Invalid path.")
    return text


def _root(value):
    text = _text(value)
    path = Path(text)
    if (not path.is_absolute() or path.parent == path or ".." in path.parts
            or text.replace("/", "\\").startswith(("\\\\?\\", "\\\\.\\"))):
        raise ValueError("Choose a dedicated absolute folder as the root.")
    return path


def child_path(root, relative):
    """Reject nonportable names and links beneath a server-chosen directory.

    The administrator can mount the root itself on another volume. Check each
    descendant (including dangling links) before resolving the final path.
    """
    base = _root(root)
    text = _text(relative).replace("\\", "/")
    if text.startswith("/") or PureWindowsPath(text).anchor:
        raise ValueError("Expected a relative path.")
    parts = [] if text in ("", ".") else text.split("/")
    if any(not part or part.endswith((".", " ")) or re.search(r'[<>:"|?*]', part)
           or PureWindowsPath(part).is_reserved() for part in parts):
        raise ValueError("Invalid path component.")
    candidate = base
    try:
        for part in parts:
            candidate /= part
            try:
                info = candidate.lstat()
            except FileNotFoundError:
                continue
            if _linked(info) or (stat.S_ISREG(info.st_mode) and info.st_nlink > 1):
                raise ValueError("Linked files and folders are not allowed here.")
            if not (stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode)):
                raise ValueError("Expected a folder or a regular file.")
        actual_root = base.resolve()
        if actual_root == actual_root.parent or not candidate.resolve().is_relative_to(actual_root):
            raise ValueError("Path is outside the allowed folder.")
    except (OSError, RuntimeError) as error:
        raise ValueError("Cannot access this path.") from error
    return candidate


def configured_roots(key):
    """Optional grants are read from a fixed server file, never from the graph."""
    import folder_paths

    config = Path(folder_paths.base_path) / "config" / CONFIG_NAME
    try:
        raw = config.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        return ()
    except OSError as error:
        raise ValueError("Cannot read basement_paths.json.") from error
    try:
        settings = json.loads(raw)
        if not isinstance(settings, dict) or set(settings) - {"outputs", "libraries"}:
            raise ValueError
        entries = settings.get(key, [])
        if not isinstance(entries, list):
            raise ValueError
        return tuple(_root(entry) for entry in entries)
    except ValueError as error:
        raise ValueError("Check the allowed folders in basement_paths.json.") from error


def output_roots():
    import folder_paths

    default = _root(folder_paths.get_output_directory())
    return tuple(dict.fromkeys((default, *configured_roots("outputs"))))


def output_folder(raw):
    """Accept relative names or legacy absolute names under approved roots."""
    text = _text(raw).strip().strip('"')
    path = Path(text)
    roots = output_roots()
    if not path.is_absolute():
        return child_path(roots[0], text)
    for root in roots:
        if path.is_relative_to(root):
            return child_path(root, path.relative_to(root))
    raise ValueError("Choose a ComfyUI output folder or one approved in basement_paths.json.")


def registered_weight(folders, kinds, name):
    """Only use weights resolved by ComfyUI within the declared model roots."""
    if not isinstance(name, str) or not name:
        return None
    parts = name.replace("\\", "/").split("/")
    if any(not part or part.endswith((".", " ")) or re.search(r'[<>:"|?*\x00-\x1f]', part)
           or PureWindowsPath(part).is_reserved() for part in parts):
        return None
    relative = Path(*parts)
    if relative.suffix.lower() not in folders.supported_pt_extensions and relative.suffix.lower() != ".gguf":
        return None
    for kind in kinds:
        try:
            found = folders.get_full_path(kind, str(relative))
            if not found:
                continue
            path = Path(found)
            if not path.is_absolute() or path.name != relative.name:
                continue
            real = path.resolve(strict=True)
            if real.name != path.name or not real.is_file():
                continue
            for folder in folders.get_folder_paths(kind):
                root = _root(folder)
                if real.is_relative_to(root.resolve()) and (root / relative).resolve() == real:
                    return str(real)
        except (KeyError, OSError, RuntimeError, ValueError):
            continue
    return None

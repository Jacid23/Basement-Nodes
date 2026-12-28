"""Folder selection for the loopback-only Add to library window."""

import json
import os
import stat
import tempfile
from pathlib import Path

from . import visual_selectors as visual
from .safe_paths import child_path, configured_roots


class FolderError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def _path(raw):
    if not isinstance(raw, str) or any(ord(c) < 32 for c in raw):
        raise FolderError(400, "Enter a full folder path.")
    text = raw.strip().removeprefix('"').removesuffix('"')
    folder = Path(text)
    if (not folder.is_absolute() or ".." in folder.parts
            or (os.name == "nt" and str(folder).startswith(("\\\\?\\", "\\\\.\\")))):
        raise FolderError(400, "Enter a full folder path without parent references.")
    return folder


def _shared_root():
    try:
        shared = visual.thumbnail_root()
    except (ValueError, OSError):
        return None
    return shared if shared and shared != shared.parent else None


def _roots():
    roots = [visual.DEFAULT_ROOT, _shared_root(), *configured_roots("libraries")]
    current, _, source = visual.library_settings()
    if source == "custom":
        # Keep an existing selection usable without granting access to its parent.
        roots.append(current)
    return tuple(dict.fromkeys(root for root in roots if root and root != root.parent))


def _authorized(raw, roots):
    folder = _path(raw)
    if any(part.casefold() == ".archive" for part in folder.parts):
        raise FolderError(400, "Choose a library outside archives.")
    # Match against server-owned paths before doing any filesystem lookups.
    for root in roots:
        if folder.is_relative_to(root):
            try:
                return child_path(root, folder.relative_to(root))
            except (OSError, ValueError) as exc:
                raise FolderError(400, "Choose a library folder without links or invalid names.") from exc
    raise FolderError(403, "Choose an allowed library or add its folder to the libraries list "
                           "in ComfyUI/config/basement_paths.json on the server.")


def _entries(folder):
    try:
        visual._check_directory(folder)
        with os.scandir(folder) as entries:
            for entry in entries:
                if entry.name.startswith("."):
                    continue
                try:
                    info = entry.stat(follow_symlinks=False)
                except OSError:
                    continue
                if stat.S_ISDIR(info.st_mode) and not visual._linked(info):
                    yield entry.name
    except (OSError, ValueError) as exc:
        raise FolderError(400, "Choose an existing, accessible folder without links.") from exc


def _browse(raw):
    roots = _roots()
    if raw == "":
        return dict(ok=True, path="", parent=None,
                    folders=[dict(name=str(root), path=str(root)) for root in roots])
    folder = _authorized(raw, roots)
    parent = str(folder.parent) if any(folder.parent.is_relative_to(root) for root in roots) else ""
    folders = [dict(name=name, path=str(folder / name))
               for name in sorted(_entries(folder), key=str.casefold)]
    return dict(ok=True, path=str(folder), parent=parent, folders=folders)


def _status():
    root, numbered, source = visual.library_settings()
    try:
        visual._check_directory(root)
        available = True
    except (ValueError, OSError):
        available = False
    shared = _shared_root()
    return dict(ok=True, path=str(root), numbered=numbered, source=source, available=available,
                defaultPath=str(visual.DEFAULT_ROOT), sharedPath=str(shared) if shared else "")


def _store(settings):
    config = visual.LIBRARY_CONFIG
    # Keep settings outside custom_nodes. Do not write into the chosen library.
    visual._check_directory(config.parent.parent)
    config.parent.mkdir(exist_ok=True)
    visual._check_directory(config.parent)
    if config.is_symlink() or (config.exists() and visual._linked(config.lstat())):
        raise FolderError(400, "The library settings file cannot be a link.")
    if settings is None:
        config.unlink(missing_ok=True)
        return
    stream = tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=config.parent,
                                         prefix=".prompt-library-", delete=False)
    temp = Path(stream.name)
    try:
        with stream:
            json.dump(settings, stream, ensure_ascii=False)
        os.replace(temp, config)
    finally:
        temp.unlink(missing_ok=True)


def manage(data):
    if not isinstance(data, dict):
        raise FolderError(400, "Expected a library action.")
    action = data.get("action")
    if action not in ("status", "browse", "use", "default", "shared"):
        raise FolderError(400, "Unknown library action.")
    if set(data) != ({"action", "path"} if action in ("browse", "use") else {"action"}):
        raise FolderError(400, "Check the library action and path.")
    if action == "status":
        return _status()
    if os.environ.get("BASEMENT_VISUAL_ROOT"):
        raise FolderError(409, "BASEMENT_VISUAL_ROOT controls this library.")
    if action == "browse":
        return _browse(data["path"])
    if action == "use":
        folder = _authorized(data["path"], _roots())
        numbered = any(visual._LINE.fullmatch(name) for name in _entries(folder))
        settings = dict(path=str(folder), numbered=numbered)
    elif action == "shared":
        shared = _shared_root()
        if shared is None:
            raise FolderError(400, "No shared thumbnail folder is configured.")
        visual._check_directory(shared)
        settings = None
    else:
        settings = dict(source="default")
    # The caller holds the card write lock. A scan must finish using the
    # previous layout before a new one becomes visible.
    with visual._LOCK:
        _store(settings)
        visual._cache = None
    return _status()

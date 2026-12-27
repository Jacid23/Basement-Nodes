"""Folder selection for the loopback-only Add to library window."""

import json
import os
import stat
import tempfile
from pathlib import Path

from . import visual_selectors as visual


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
    if raw == "" and os.name == "nt":
        drives = os.listdrives() if hasattr(os, "listdrives") else [
            letter + ":\\" for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ" if os.path.isdir(letter + ":\\")]
        return dict(ok=True, path="", parent=None, folders=[dict(name=d, path=d) for d in drives])
    folder = _path("/" if raw == "" else raw)
    parent = str(folder.parent) if folder != folder.parent else ("" if os.name == "nt" else None)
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
    try:
        shared = visual.thumbnail_root()
    except (ValueError, OSError):
        shared = None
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
        folder = _path(data["path"])
        if folder == folder.parent or ".archive" in folder.parts:
            raise FolderError(400, "Choose a library folder inside a drive, outside archives.")
        numbered = any(visual._LINE.fullmatch(name) for name in _entries(folder))
        settings = dict(path=str(folder), numbered=numbered)
    elif action == "shared":
        shared = visual.thumbnail_root()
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

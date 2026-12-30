"""Per-run temporary folders. Only folders this tool created are ever deleted."""
from __future__ import annotations

import shutil
import tempfile
import time
from pathlib import Path

from .errors import WatchError

PREFIX = "watch-any-video-"
MARKER = ".created-by-watch-any-video"
MAX_AGE_S = 24 * 3600


def create() -> Path:
    path = Path(tempfile.mkdtemp(prefix=PREFIX)).resolve()
    (path / MARKER).touch()
    return path


def is_own(path: Path) -> bool:
    root = Path(tempfile.gettempdir()).resolve()
    return (not path.is_symlink() and path.is_dir() and path.resolve().parent == root
            and path.name.startswith(PREFIX) and (path / MARKER).is_file())


def remove(path: Path) -> None:
    if not is_own(path):
        raise WatchError("not_own_folder", f"Refusing to delete {path}: this tool did not create it.",
                         "Pass the work_dir value from a previous result.")
    shutil.rmtree(path, ignore_errors=True)


def sweep(max_age_s: float = MAX_AGE_S) -> None:
    """Delete this tool's folders from earlier runs once they are old enough."""
    for path in Path(tempfile.gettempdir()).glob(PREFIX + "*"):
        try:
            if is_own(path) and time.time() - (path / MARKER).stat().st_mtime > max_age_s:
                remove(path)
        except OSError:
            continue

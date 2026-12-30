"""Finding and running external programs. Commands are always lists, never shell strings."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path


def log(message: str) -> None:
    print(f"[watch-any-video] {message}", file=sys.stderr, flush=True)


def find(name: str) -> str | None:
    """Locate a program on PATH, ignoring one planted in the current folder (a Windows habit)."""
    os.environ["NoDefaultCurrentDirectoryInExePath"] = "1"
    path = shutil.which(name)
    if path and Path(path).resolve().parent == Path.cwd().resolve():
        return None
    return path and os.path.abspath(path)


def run(cmd: list, cwd: Path | None = None, stdin: str | None = None) -> subprocess.CompletedProcess:
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}
    source = {"stdin": subprocess.DEVNULL} if stdin is None else {"input": stdin}
    return subprocess.run([str(c) for c in cmd], cwd=cwd, env=env, capture_output=True,
                          encoding="utf-8", errors="replace", **source)


def version_of(cmd: list) -> tuple[int, ...] | None:
    """First dotted number a program prints, or None if it does not run."""
    try:
        proc = run(cmd)
    except OSError:
        return None
    match = re.search(r"(\d+(?:\.\d+)+)", proc.stdout or proc.stderr)
    return tuple(int(x) for x in match.group(1).split(".")) if match else None

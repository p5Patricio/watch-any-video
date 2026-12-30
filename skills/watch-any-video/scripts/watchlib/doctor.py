"""Environment check. Reports what is missing and how to install it; installs nothing."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

from . import tools, transcribe, ytdlp
from .errors import STALE_DAYS, WatchError

VENV_WIN = r'& "$HOME\.watch-any-video\venv\Scripts\python.exe" -m pip install -U '
VENV_NIX = "~/.watch-any-video/venv/bin/python -m pip install -U "


def _pip(package: str) -> dict:
    return {"windows": VENV_WIN + package, "macos": VENV_NIX + package, "linux": VENV_NIX + package}


CREATE_VENV = {
    "windows": r'python -m venv "$HOME\.watch-any-video\venv"',
    "macos": "python3 -m venv ~/.watch-any-video/venv",
    "linux": "python3 -m venv ~/.watch-any-video/venv",
}
INSTALL = {
    "python": {"windows": "winget install Python.Python.3.12", "macos": "brew install python",
               "linux": "sudo apt install python3 python3-venv"},
    "yt-dlp": _pip('"yt-dlp[default,curl-cffi]"'),
    "browser-impersonation": _pip('"yt-dlp[default,curl-cffi]"'),
    "youtube-solver": _pip('"yt-dlp[default,curl-cffi]"'),
    "ffmpeg": {"windows": "winget install Gyan.FFmpeg", "macos": "brew install ffmpeg",
               "linux": "sudo apt install ffmpeg"},
    "javascript-runtime": {"windows": "winget install DenoLand.Deno", "macos": "brew install deno",
                           "linux": "curl -fsSL https://deno.land/install.sh | sh"},
    "faster-whisper": _pip("faster-whisper"),
}
NEEDED_FOR = {
    "python": "everything", "yt-dlp": "links (not local files)",
    "browser-impersonation": "reliable Instagram access",
    "youtube-solver": "reliable YouTube downloads", "ffmpeg": "frames and local transcription",
    "javascript-runtime": "reliable YouTube downloads",
    "faster-whisper": "speech when there are no subtitles",
}


def _dotted(version) -> str | None:
    return ".".join(map(str, version)) if version else None


def check(managed_venv: bool) -> dict:
    checks = []

    def add(name, status, version=None, note=None, **extra):
        item = {"name": name, "status": status, "version": version, "needed_for": NEEDED_FOR[name], **extra}
        if note:
            item["note"] = note
        if status != "ok":
            item["install"] = INSTALL[name]
        checks.append(item)

    add("python", "ok" if sys.version_info >= (3, 10) else "outdated",
        _dotted(sys.version_info[:3]), managed_venv=managed_venv)

    try:
        version = tools.version_of([*ytdlp.base_command(), "--version"])
        age = ytdlp.version_age_days()
        stale = age is not None and age > STALE_DAYS
        add("yt-dlp", "outdated" if stale else "ok", _dotted(version),
            f"{age} days old; platforms may have changed" if stale else None)
        if importlib.util.find_spec("yt_dlp"):
            add("youtube-solver", "ok" if importlib.util.find_spec("yt_dlp_ejs") else "missing")
            add("browser-impersonation",
                "ok" if importlib.util.find_spec("curl_cffi") else "missing")
    except WatchError:
        add("yt-dlp", "missing")

    paths = [tools.find("ffmpeg"), tools.find("ffprobe")]
    add("ffmpeg", "ok" if all(paths) else "missing",
        _dotted(tools.version_of([paths[0], "-version"])) if paths[0] else None)

    runtimes = ytdlp.installed_runtimes()
    usable = ytdlp.js_runtime_args(runtimes) is not None
    add("javascript-runtime", "ok" if usable else "outdated" if runtimes else "missing",
        ", ".join(f"{k} {_dotted(v)}" for k, v in runtimes.items()) or None,
        None if usable else "Deno 2.3+ or Node.js 22+")

    add("faster-whisper", "ok" if transcribe.available() else "missing")

    ok = all(c["status"] == "ok" for c in checks)
    for item in checks:
        tools.log(f"{item['status']:<9}{item['name']} {item['version'] or ''}")
    report = {"ok": ok, "system": sys.platform, "python": str(Path(sys.executable)), "checks": checks}
    if not ok and not managed_venv:
        report["create_environment_first"] = CREATE_VENV
    return report

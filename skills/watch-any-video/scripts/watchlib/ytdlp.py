"""Everything that talks to yt-dlp."""
from __future__ import annotations

import datetime as dt
import importlib.util
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from . import subtitles, tools
from .errors import WatchError, classify

PLATFORMS = {
    "youtube": ("youtube.com", "youtu.be", "youtube-nocookie.com"),
    "instagram": ("instagram.com", "instagr.am"),
    "tiktok": ("tiktok.com",),
    "facebook": ("facebook.com", "fb.watch", "fb.com"),
}
BROWSERS = {"brave", "chrome", "chromium", "edge", "firefox", "opera", "safari", "vivaldi", "whale"}
MIN_RUNTIME = {"deno": (2, 3, 0), "node": (22, 0, 0)}  # yt-dlp wiki, "EJS"


@dataclass
class Source:
    platform: str
    url: str | None = None
    path: Path | None = None


def resolve_source(value: str) -> Source:
    """Accept an http(s) URL or an existing file, nothing else."""
    if re.match(r"https?://", value, re.I):
        try:
            host = (urlsplit(value).hostname or "").lower()
        except ValueError:
            host = ""
        if not host or re.search(r"[\s\x00-\x1f\x7f]", value):
            raise WatchError("invalid_source", "That is not a valid web address.",
                             "Copy the full link from the browser.")
        platform = next((name for name, domains in PLATFORMS.items()
                         if any(host == d or host.endswith("." + d) for d in domains)), "other")
        return Source(platform, url=value)
    try:
        path = Path(value).expanduser()
        if value and path.is_file():
            return Source("local", path=path.resolve())
    except (OSError, ValueError, RuntimeError):
        pass
    if not value or value.startswith("-") or re.match(r"[a-z][a-z0-9+.-]+:", value, re.I):
        raise WatchError("invalid_source", "The source must be an http(s) link or a video file.",
                         "Pass a full https:// link or the path of an existing file.")
    raise WatchError("file_not_found", f"File not found: {value}",
                     "Check the path. Links must start with https://.")


def base_command() -> list[str]:
    if importlib.util.find_spec("yt_dlp"):
        return [sys.executable, "-m", "yt_dlp"]
    binary = tools.find("yt-dlp")
    if binary:
        return [binary]
    raise WatchError("missing_ytdlp", "yt-dlp is not installed.",
                     'Install it with: python -m pip install -U "yt-dlp[default,curl-cffi]". '
                     "Run watch.py --doctor for every option.")


def version_age_days() -> int | None:
    try:
        version = tools.version_of([*base_command(), "--version"])
        return (dt.date.today() - dt.date(*version[:3])).days
    except (WatchError, TypeError, ValueError):
        return None


def installed_runtimes() -> dict[str, tuple[int, ...]]:
    found = {}
    for name in MIN_RUNTIME:
        path = tools.find(name)
        version = tools.version_of([path, "--version"]) if path else None
        if version:
            found[name] = version
    return found


def js_runtime_args(found: dict[str, tuple[int, ...]]) -> list[str] | None:
    """Options that enable a usable JavaScript runtime, or None if there is none."""
    usable = [name for name in MIN_RUNTIME if found.get(name, ()) >= MIN_RUNTIME[name]]
    if not usable:
        return None
    return [] if usable[0] == "deno" else ["--js-runtimes", usable[0]]


def cookie_args(browser: str | None, file: str | None) -> list[str]:
    """Cookies are used only when the user asked for them on the command line."""
    if browser is not None:
        name = re.split(r"[+:]", browser)[0].lower()
        if name not in BROWSERS or re.search(r"[\x00-\x1f]", browser):
            raise WatchError("invalid_argument", "Unknown browser for --cookies-from-browser.",
                             "Use one of: " + ", ".join(sorted(BROWSERS)) + ".")
        return [f"--cookies-from-browser={browser}"]
    if file is not None:
        path = Path(file).expanduser()
        if not path.is_file():
            raise WatchError("file_not_found", "The cookies file does not exist.", "Check the path.")
        return ["--cookies", str(path.resolve())]
    return []


class Client:
    """One video on one platform."""

    def __init__(self, url: str, workdir: Path, cookies: list[str], runtime: list[str] | None):
        self.url, self.workdir = url, workdir
        self.common = [*base_command(), "--ignore-config", "--no-playlist", "--no-progress",
                       "--socket-timeout", "30", *(runtime or []), *cookies]
        self.info: dict = {}
        self.missing_solver = False

    def _run(self, *args: str, reuse_info: bool = True):
        # Metadata can carry session cookies, so it travels through stdin and never touches disk.
        if reuse_info:
            cmd = [*self.common, *args, "--load-info-json", "-"]
            proc = tools.run(cmd, cwd=self.workdir, stdin=json.dumps(self.info))
        else:
            proc = tools.run([*self.common, *args, "--", self.url], cwd=self.workdir)
        if re.search(r"challenge solver|No supported JavaScript runtime", proc.stderr, re.I):
            self.missing_solver = True
        return proc

    def _extract(self) -> dict:
        proc = self._run("--playlist-items", "1", "-J", reuse_info=False)
        try:
            info = json.loads(proc.stdout)
        except ValueError:
            info = None
        if proc.returncode or not info:
            raise classify(proc.stderr, version_age_days())
        return info

    def fetch_info(self) -> dict:
        try:
            info = self._extract()
        except WatchError as exc:
            if exc.code != "instagram_unreadable":
                raise
            # The unreadable layout varies from one request to the next, so ask once more.
            tools.log("Instagram sent a page yt-dlp cannot read; asking once more")
            info = self._extract()
        if info.get("_type") in ("playlist", "multi_video"):
            info = next((e for e in info.get("entries") or [] if e), None)
            if not info:
                raise WatchError("no_video", "This link has no video.",
                                 "Photo posts and profile pages are not supported; use a video link.")
        if info.get("is_live") or info.get("live_status") in ("is_live", "is_upcoming"):
            raise WatchError("live_stream", "Live and upcoming streams are not supported.",
                             "Try again once the stream has ended.")
        self.info = info
        return info

    def fetch_subtitles(self, track: subtitles.Track) -> list[subtitles.Segment]:
        flag = "--write-subs" if track.kind == "manual" else "--write-auto-subs"
        proc = self._run("--skip-download", flag, "--sub-langs", re.escape(track.key),
                         "--sub-format", "json3/vtt/srt/best", "-o", "subs.%(ext)s")
        for path in sorted(self.workdir.glob("subs.*")):
            try:
                segments = subtitles.parse(path.read_text(encoding="utf-8-sig"), path.suffix[1:])
            except (ValueError, AttributeError):
                continue
            finally:
                path.unlink()
            if segments:
                return segments
        raise classify(proc.stderr or "ERROR: empty subtitles", None)

    def download(self, *, video: bool, audio: bool, resolution: int,
                 section: tuple[float, float | None] | None) -> Path:
        if video:
            fmt = "bv*+ba/b/bv*" if audio else "bv/bv*/b"
            args = ["-f", fmt, "-S", f"res:{resolution}", "--merge-output-format", "mkv"]
        else:
            args = ["-f", "ba/b", "-S", "lang,+size,+br"]
        args += ["-o", "media.%(ext)s"]
        attempts = [args]
        if section:
            # Re-encoding at the cuts makes the clip start exactly at the requested second.
            end = "inf" if section[1] is None else f"{section[1]:.3f}"
            attempts.insert(0, [*args, "--download-sections", f"*{section[0]:.3f}-{end}",
                                "--force-keyframes-at-cuts"])
        proc = None
        for attempt in attempts:
            proc = self._run(*attempt)
            if proc.returncode:  # stale media links: extract again from the page
                proc = self._run(*attempt, reuse_info=False)
            files = [p for p in self.workdir.glob("media.*") if p.suffix not in (".part", ".ytdl")]
            if proc.returncode == 0 and files:
                self.section_applied = section is not None and attempt is not args
                return files[0]
            for leftover in self.workdir.glob("media.*"):
                leftover.unlink()
        raise classify(proc.stderr, version_age_days())

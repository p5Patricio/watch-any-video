#!/usr/bin/env python3
"""Turn a video link or file into contact sheets, a transcript and its description.

stdout is exactly one JSON object; progress goes to stderr.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.dont_write_bytecode = True

from watchlib import doctor, frames, subtitles, tools, transcribe, workspace, ytdlp  # noqa: E402
from watchlib.errors import UPDATE_FIX, WatchError  # noqa: E402

MAX_SHEETS = 6        # 6 sheets x 16 frames x 2 s = the first 192 s at full density
SHEET_TOKENS = 1500   # fits every Claude model without being downscaled
CHARS_PER_TOKEN = 3.5


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise WatchError("invalid_argument", message, "Run watch.py --help to see the options.")


def parse_time(text: str) -> float:
    parts = text.split(":")
    if not 1 <= len(parts) <= 3:
        raise ValueError(text)
    total = 0.0
    for part in parts:
        value = float(part)
        if not 0 <= value < float("inf"):
            raise ValueError(text)
        total = total * 60 + value
    return total


def parse_grid(text: str) -> tuple[int, int]:
    cols, rows = (int(x) for x in text.lower().split("x"))
    if not (1 <= cols <= 6 and 1 <= rows <= 6):
        raise ValueError(text)
    return cols, rows


def bounded(low: int, high: int):
    def number(text: str) -> int:
        value = int(text)
        if not low <= value <= high:
            raise argparse.ArgumentTypeError(f"must be between {low} and {high}")
        return value
    return number


def build_parser() -> Parser:
    p = Parser(prog="watch.py", description=__doc__)
    p.add_argument("source", nargs="?", help="video link or local file")
    p.add_argument("--mode", choices=["info", "transcript", "frames", "full"], default="full",
                   help="info: metadata only; transcript: no images; frames: no speech")
    p.add_argument("--start", type=parse_time, metavar="TIME", help="zoom start: 90, 1:30 or 1:02:03")
    p.add_argument("--end", type=parse_time, metavar="TIME", help="zoom end")
    p.add_argument("--max-sheets", type=bounded(1, 20), default=MAX_SHEETS, metavar="N",
                   help=f"image limit (default {MAX_SHEETS})")
    p.add_argument("--grid", type=parse_grid, metavar="CxR",
                   help="frames per sheet; fewer means larger (default 4x4, or 2x2 with --start/--end)")
    p.add_argument("--sheet-tokens", type=bounded(200, 4784), default=SHEET_TOKENS, metavar="N",
                   help=f"token budget per sheet (default {SHEET_TOKENS})")
    p.add_argument("--cpu", action="store_true", help="never use the GPU")
    p.add_argument("--whisper-model", metavar="NAME", help="faster-whisper model to use")
    cookies = p.add_mutually_exclusive_group()
    cookies.add_argument("--cookies-from-browser", metavar="BROWSER",
                         help="use this browser's session; off by default")
    cookies.add_argument("--cookies", metavar="FILE", help="use a cookies.txt file; off by default")
    p.add_argument("--doctor", action="store_true", help="check dependencies; installs nothing")
    p.add_argument("--cleanup", metavar="WORK_DIR", help="delete the folder of a previous run")
    return p


class Run:
    """State of one analysis."""

    def __init__(self, args):
        self.args = args
        self.warnings: list[dict] = []
        self.source = ytdlp.resolve_source(args.source)
        self.cookies = ytdlp.cookie_args(args.cookies_from_browser, args.cookies)
        self.zoom = args.start is not None or args.end is not None
        self.grid = args.grid or ((2, 2) if self.zoom else (4, 4))
        self.client = self.media = self.track = None
        self.info: dict = {}
        self.work = workspace.create()
        self.result: dict = {"ok": True, "mode": args.mode, "platform": self.source.platform}

    def warn(self, code: str, message: str, fix: str = "", detail: str = "") -> None:
        tools.log(f"warning: {message}")
        self.warnings.append(WatchError(code, message, fix, detail).as_dict())

    # ---------------------------------------------------------------- source

    def open_source(self) -> None:
        if self.source.path:
            self.media = frames.probe(self.source.path)
            self.duration = self.media.duration
            self.size = (self.media.width, self.media.height)
            self.result["untrusted"] = {"title": self.source.path.name}
            return
        runtime = None
        if self.source.platform in ("youtube", "other"):
            runtime = ytdlp.js_runtime_args(ytdlp.installed_runtimes())
            if runtime is None and self.source.platform == "youtube":
                self.warn("missing_js_runtime", "No JavaScript runtime found; YouTube may fail.",
                          "Install Deno 2.3+ or Node.js 22+; run watch.py --doctor for the commands.")
        self.client = ytdlp.Client(self.source.url, self.work, self.cookies, runtime)
        tools.log("reading video information")
        info = self.info = self.client.fetch_info()
        if self.client.missing_solver and runtime is not None:
            self.warn("missing_youtube_solver", "yt-dlp lacks its YouTube solver scripts; "
                      "some formats may be missing.", UPDATE_FIX)
        self.duration = float(info.get("duration") or 0)  # 0: not reported (Instagram)
        self.size = (int(info.get("width") or 0), int(info.get("height") or 0))
        self.track = subtitles.pick_track(info)
        self.result["untrusted"] = {"title": info.get("title"),
                                    "uploader": info.get("uploader") or info.get("channel")}
        text = (info.get("description") or "").strip()
        if text:
            path = self.work / "description.txt"
            path.write_text(text, encoding="utf-8")
            self.result["description_path"] = str(path)

    def set_range(self) -> None:
        self.start = self.args.start or 0.0
        self.end = self.args.end  # None: until the end, when the length is still unknown
        if self.duration:
            self.end = min(self.end or self.duration, self.duration)
        if self.end is not None and self.start >= self.end:
            raise WatchError("invalid_argument", "The requested range is empty or past the end "
                             f"(video length: {self.duration:.0f} s).", "Use --start before --end.")

    # ---------------------------------------------------------------- pieces

    def describe(self) -> None:
        self.result["duration_seconds"] = round(self.duration, 2) or None
        self.result["resolution"] = list(self.size) if all(self.size) else None
        if self.zoom:
            self.result["range_seconds"] = [self.start, self.end]
        if self.args.mode == "info":
            track = self.track
            self.result["subtitles"] = track and {"kind": track.kind, "language": track.language}
            if self.duration and all(self.size):
                cols, rows = self.grid
                count = frames.plan_sheets(self.end - self.start, cols * rows, self.args.max_sheets)
                tile = frames.plan_tile(*self.size, cols, rows, self.args.sheet_tokens)
                cost = frames.image_tokens(*frames.sheet_size(*tile, cols, rows))
                self.result["full_mode_estimate"] = {"sheets": count, "image_tokens": count * cost}

    def subtitle_segments(self) -> list | None:
        if not self.track:
            return None
        tools.log(f"downloading {self.track.kind} subtitles ({self.track.language})")
        try:
            segments = self.client.fetch_subtitles(self.track)
        except WatchError as exc:
            self.warn("subtitles_failed", "The platform's subtitles could not be downloaded.",
                      exc.fix, exc.detail)
            return None
        return subtitles.clip(segments, self.start, self.end or float("inf"))

    def save_transcript(self, segments: list, source: str, language: str | None, device=None) -> None:
        if not segments:
            self.warn("no_speech", "No speech was found in this part of the video.")
            return
        text = subtitles.render(segments)
        path = self.work / "transcript.txt"
        path.write_text(text, encoding="utf-8")
        self.result["transcript"] = {
            "path": str(path), "source": source, "language": language,
            "lines": text.count("\n") + 1, "estimated_tokens": round(len(text) / CHARS_PER_TOKEN)}
        if device:
            self.result["transcript"]["device"] = device

    def speech(self, begin: float, length: float, offset: float) -> None:
        if not self.media.has_audio:
            self.warn("no_audio", "The video has no audio track.")
            return
        wav = transcribe.extract_audio(self.media.path, self.work, begin, length)
        if not wav:
            self.warn("no_audio", "The video has no usable audio.")
            return
        try:
            segments, language, device = transcribe.transcribe_wav(
                wav, self.work, self.args.cpu, self.args.whisper_model)
        except WatchError as exc:
            self.warn(exc.code, exc.message, exc.fix, exc.detail)
            return
        finally:
            wav.unlink(missing_ok=True)
        shifted = [(a + begin + offset, b + begin + offset, t) for a, b, t in segments]
        self.save_transcript(shifted, "whisper", language, device)

    def pictures(self, begin: float, length: float, offset: float) -> None:
        try:
            self.result["sheets"], self.result["sheet_layout"] = frames.extract_sheets(
                self.media.path, self.work, start=begin, end=begin + length, offset=offset,
                grid=self.grid, max_sheets=self.args.max_sheets,
                sheet_tokens=self.args.sheet_tokens, media=self.media)
        except WatchError as exc:
            self.warn(exc.code, exc.message, exc.fix, exc.detail)
            return
        tools.log(f"{len(self.result['sheets'])} contact sheet(s) ready")

    # ---------------------------------------------------------------- main flow

    def execute(self) -> dict:
        self.open_source()
        self.set_range()
        self.describe()
        if self.args.mode == "info":
            return self.finish()

        self.result.update(sheets=[], transcript=None)
        want_frames = self.args.mode in ("frames", "full")
        want_speech = self.args.mode in ("transcript", "full")

        if want_speech:
            segments = self.subtitle_segments()
            if segments is not None:
                self.save_transcript(segments, f"{self.track.kind}_subtitles", self.track.language)
                want_speech = False
        if (want_frames or want_speech) and not (tools.find("ffmpeg") and tools.find("ffprobe")):
            self.warn("missing_ffmpeg", "ffmpeg was not found, so frames and local transcription "
                      "are not possible.", "Install ffmpeg; run watch.py --doctor for the commands.")
            want_frames = want_speech = False
        if want_speech and not transcribe.available():
            if self.media is None or self.media.has_audio:
                self.warn("missing_faster_whisper", "There are no usable subtitles and "
                          "faster-whisper is not installed, so speech was not transcribed.",
                          "Install it with: python -m pip install -U faster-whisper. "
                          "Run watch.py --doctor for the exact command.")
            else:
                self.warn("no_audio", "The video has no audio track.")
            want_speech = False
        if want_frames or want_speech:
            self.process_media(want_frames, want_speech)
        return self.finish()

    def process_media(self, want_frames: bool, want_speech: bool) -> None:
        begin, offset = self.start, 0.0
        if self.client:
            width, height = self.size if all(self.size) else (1920, 1080)
            tile = frames.plan_tile(max(width, 2), max(height, 2), *self.grid, self.args.sheet_tokens)
            tools.log("downloading " + ("video" if want_frames else "audio"))
            path = self.client.download(
                video=want_frames, audio=want_speech, resolution=frames.needed_resolution(tile),
                section=(self.start, self.end) if self.zoom else None)
            self.media = frames.probe(path)
            self.result["video_path"] = str(path)
            if self.zoom and self.client.section_applied:
                begin, offset = 0.0, self.start
            elif not self.duration:
                self.result["duration_seconds"] = round(self.media.duration, 2)
        length = self.media.duration - begin
        if self.end is not None:
            length = min(length, self.end - self.start)
        if length <= 0:
            raise WatchError("invalid_argument", "The requested range is past the end of the video "
                             f"({self.media.duration:.0f} s).", "Use an earlier --start.")
        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs = []
            if want_frames:
                jobs.append(pool.submit(self.pictures, begin, length, offset))
            if want_speech:
                jobs.append(pool.submit(self.speech, begin, length, offset))
            for job in jobs:
                job.result()

    def finish(self) -> dict:
        self.result["warnings"] = self.warnings
        self.result["work_dir"] = str(self.work)
        answered = {"no_speech", "no_audio"} & {w["code"] for w in self.warnings}
        if self.args.mode != "info" and not (
                self.result["sheets"] or self.result["transcript"] or answered):
            cause = self.warnings[-1] if self.warnings else WatchError(
                "nothing_extracted", "Nothing could be extracted from this video.",
                "Check that the video plays.").as_dict()
            self.result.update(ok=False, error=cause)
        return self.result


def respond(data: dict) -> int:
    print(json.dumps(data, ensure_ascii=False, separators=(",", ":")))
    return 0 if data["ok"] else 1


def managed_python() -> Path:
    root = Path(os.environ.get("WATCH_ANY_VIDEO_VENV") or Path.home() / ".watch-any-video" / "venv")
    return root / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def main(argv: list[str]) -> int:
    started = time.perf_counter()
    run = None
    try:
        args = build_parser().parse_args(argv)
        if args.doctor:
            return respond(doctor.check(in_managed_venv()))
        if args.cleanup:
            workspace.remove(Path(args.cleanup))
            return respond({"ok": True, "removed": args.cleanup})
        if not args.source:
            raise WatchError("invalid_argument", "A video link or file is required.",
                             "Run watch.py --help to see the options.")
        workspace.sweep()
        run = Run(args)
        result = run.execute()
        result["elapsed_seconds"] = round(time.perf_counter() - started, 1)
        return respond(result)
    except WatchError as exc:
        error = exc.as_dict()
    except Exception as exc:  # noqa: BLE001 - stdout must stay valid JSON
        error = WatchError("internal_error", f"Unexpected failure: {type(exc).__name__}: {exc}",
                           "Please report it with the command you ran.").as_dict()
    if run:
        workspace.remove(run.work)
    return respond({"ok": False, "error": error, "warnings": run.warnings if run else []})


def in_managed_venv() -> bool:
    return Path(sys.prefix).resolve() == managed_python().parent.parent.resolve()


def launch() -> int:
    """Run inside the tool's own virtual environment when the user created one."""
    python = managed_python()
    if python.exists() and not in_managed_venv():
        return subprocess.run([str(python), os.path.abspath(__file__), *sys.argv[1:]]).returncode
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    return main(sys.argv[1:])


if __name__ == "__main__":
    sys.exit(launch())

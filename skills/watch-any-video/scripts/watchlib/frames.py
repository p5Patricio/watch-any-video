"""Contact sheets with a fixed token cost and the exact time of every frame."""
from __future__ import annotations

import json
import math
import os
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from . import tools
from .errors import WatchError

PATCH = 28           # Claude charges one token per 28x28 px block
MAX_LONG_EDGE = 1568  # larger images are downscaled on standard-tier models
PADDING = 4
TARGET_INTERVAL_S = 2.0
# Local files only: a crafted playlist cannot make ffmpeg open network addresses.
LOCAL_ONLY = ["-protocol_whitelist", "file"]


@dataclass
class Media:
    path: Path
    duration: float
    start_time: float
    width: int = 0
    height: int = 0
    video_index: int | None = None
    has_audio: bool = False


def image_tokens(width: int, height: int) -> int:
    return math.ceil(width / PATCH) * math.ceil(height / PATCH)


def sheet_size(tile_w: int, tile_h: int, cols: int, rows: int) -> tuple[int, int]:
    return cols * tile_w + (cols - 1) * PADDING, rows * tile_h + (rows - 1) * PADDING


def plan_tile(width: int, height: int, cols: int, rows: int, max_tokens: int) -> tuple[int, int]:
    """Largest even tile, never upscaled, whose sheet fits the token budget."""
    edge = MAX_LONG_EDGE if max_tokens <= 1568 else 2576
    for tile_w in range(width - width % 2, 1, -2):
        tile_h = max(2, round(tile_w * height / width / 2) * 2)
        w, h = sheet_size(tile_w, tile_h, cols, rows)
        if max(w, h) <= edge and image_tokens(w, h) <= max_tokens:
            return tile_w, tile_h
    return 2, 2


def plan_sheets(duration: float, per_sheet: int, max_sheets: int) -> int:
    """One frame every ~2 s until the cap; after that, frames spread out instead."""
    return max(1, min(max_sheets, math.ceil(duration / TARGET_INTERVAL_S / per_sheet)))


def sample_times(start: float, end: float, count: int) -> list[float]:
    """Evenly spaced times that include the first and (almost) the last instant."""
    if count == 1:
        return [(start + end) / 2]
    last = max(start, end - min(0.2, (end - start) / count))
    return [start + (last - start) * i / (count - 1) for i in range(count)]


def needed_resolution(tile: tuple[int, int]) -> int:
    """Smallest common resolution that still leaves margin over the tile size."""
    ladder = [360, 480, 720, 1080, 1440, 2160]
    return next((r for r in ladder if r >= min(tile) * 1.3), ladder[-1])


def display_size(stream: dict) -> tuple[int, int]:
    width, height = int(stream.get("width") or 0), int(stream.get("height") or 0)
    num, _, den = (stream.get("sample_aspect_ratio") or "1:1").partition(":")
    if num.isdigit() and den.isdigit() and int(num) and int(den):
        width = round(width * int(num) / int(den))
    rotation = next((d["rotation"] for d in stream.get("side_data_list", []) if "rotation" in d), 0)
    return (height, width) if round(abs(float(rotation))) % 180 == 90 else (width, height)


def _number(value, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def probe(path: Path) -> Media:
    ffprobe = tools.find("ffprobe")
    if not ffprobe:
        raise WatchError("missing_ffmpeg", "ffprobe (part of ffmpeg) was not found.",
                         "Install ffmpeg; run watch.py --doctor for the commands.")
    proc = tools.run([ffprobe, "-v", "error", *LOCAL_ONLY, "-show_format", "-show_streams",
                      "-of", "json", path])
    try:
        data = json.loads(proc.stdout)
        streams = data["streams"]
    except (ValueError, KeyError):
        raise WatchError("unreadable_media", "ffmpeg could not read this file as audio or video.",
                         "Check that the file plays in a video player.",
                         proc.stderr.strip()[-300:]) from None
    fmt = data.get("format", {})
    media = Media(path, _number(fmt.get("duration")), _number(fmt.get("start_time")))
    media.has_audio = any(s.get("codec_type") == "audio" for s in streams)
    video = next((s for s in streams if s.get("codec_type") == "video"
                  and not s.get("disposition", {}).get("attached_pic")), None)
    if video:
        media.width, media.height = display_size(video)
        media.video_index = video["index"]
    return media


def _grab(ffmpeg: str, media: Media, seconds: float, tile: tuple[int, int], out: Path) -> float | None:
    """Save the frame shown at `seconds`; return its real timestamp."""
    for back in (0, 0.5, 1.5, 4):  # the video stream may end before the container does
        target = max(0.0, seconds - back)
        proc = tools.run([
            ffmpeg, "-nostdin", "-hide_banner", "-v", "info", "-y", *LOCAL_ONLY,
            "-ss", f"{target:.3f}", "-copyts", "-i", media.path, "-map", f"0:{media.video_index}",
            "-frames:v", "1", "-vf", f"scale={tile[0]}:{tile[1]},setsar=1,showinfo",
            "-q:v", "2", "-update", "1", out])
        match = re.search(r"pts_time:\s*(-?[\d.]+)", proc.stderr)
        if match and out.exists():
            return max(0.0, float(match.group(1)) - media.start_time)
    return None


def extract_sheets(path: Path, workdir: Path, *, start: float, end: float, offset: float,
                   grid: tuple[int, int], max_sheets: int, sheet_tokens: int,
                   media: Media | None = None) -> tuple[list[dict], dict]:
    """Build contact sheets for [start, end] of the file.

    `offset` is where the file begins inside the original video, so reported times
    always refer to the original. Returns (sheets, layout shared by all of them).
    """
    ffmpeg = tools.find("ffmpeg")
    media = media or probe(path)
    if media.video_index is None:
        raise WatchError("no_video_track", "The file has no video track.",
                         "Use --mode transcript for audio files.")
    cols, rows = grid
    per_sheet = cols * rows
    tile = plan_tile(media.width, media.height, cols, rows, sheet_tokens)
    count = plan_sheets(end - start, per_sheet, max_sheets) * per_sheet
    times = sample_times(start, end, count)

    tiles_dir = workdir / "tiles"
    tiles_dir.mkdir(exist_ok=True)
    raw = [tiles_dir / f"raw_{i:04d}.jpg" for i in range(count)]
    with ThreadPoolExecutor(max_workers=min(4, os.cpu_count() or 1)) as pool:
        actual = list(pool.map(lambda job: _grab(ffmpeg, media, job[0], tile, job[1]), zip(times, raw)))

    kept: list[float] = []
    for source, seconds in zip(raw, actual):
        if seconds is None or (kept and seconds <= kept[-1]):
            source.unlink(missing_ok=True)  # failed, or the same frame again
            continue
        source.replace(tiles_dir / f"tile_{len(kept):04d}.jpg")
        kept.append(seconds)
    if not kept:
        raise WatchError("no_frames", "ffmpeg could not decode any frame.",
                         "Update ffmpeg, or check that the video plays.")

    width, height = sheet_size(*tile, cols, rows)
    sheets = []
    for number, first in enumerate(range(0, len(kept), per_sheet), 1):
        out = workdir / f"sheet_{number:02d}.jpg"
        proc = tools.run([
            ffmpeg, "-nostdin", "-v", "error", "-y", "-framerate", "1", "-start_number", first,
            "-i", "tile_%04d.jpg", "-frames:v", "1",
            "-vf", f"tile={cols}x{rows}:padding={PADDING}:color=black", "-q:v", "3", out], cwd=tiles_dir)
        if not out.exists():
            raise WatchError("no_frames", "ffmpeg could not build a contact sheet.",
                             "Update ffmpeg.", proc.stderr.strip()[-300:])
        sheets.append({
            "path": str(out), "estimated_tokens": image_tokens(width, height),
            "frame_times": [round(offset + t, 2) for t in kept[first:first + per_sheet]]})
    for leftover in tiles_dir.iterdir():
        leftover.unlink()
    tiles_dir.rmdir()
    return sheets, {"grid": [cols, rows], "tile": list(tile), "size": [width, height]}

"""Choosing platform subtitles in the original language and turning them into text."""
from __future__ import annotations

import html
import json
import re
from dataclasses import dataclass

Segment = tuple[float, float, str]

# TikTok uses three-letter codes; yt-dlp reports two-letter ones elsewhere.
ISO3 = {"ara": "ar", "ben": "bn", "ces": "cs", "cmn": "zh", "deu": "de", "ell": "el", "eng": "en",
        "fil": "tl", "fra": "fr", "heb": "he", "hin": "hi", "hun": "hu", "ind": "id", "ita": "it",
        "jpn": "ja", "kor": "ko", "msa": "ms", "nld": "nl", "pol": "pl", "por": "pt", "ron": "ro",
        "rus": "ru", "spa": "es", "swe": "sv", "tha": "th", "tur": "tr", "ukr": "uk", "vie": "vi",
        "zho": "zh"}
NOT_SPEECH = {"live_chat", "danmaku", "comments", "rechat"}
LINE_SECONDS = 15
LINE_CHARS = 240


@dataclass
class Track:
    kind: str  # "manual" or "automatic"
    key: str
    language: str


def base_language(code: str | None) -> str | None:
    if not code or code == "und":
        return None
    base = re.split(r"[-_]", code.lower())[0]
    return ISO3.get(base, base)


def _translated(entries: list[dict]) -> bool:
    return any("tlang=" in (e.get("url") or "") for e in entries)


def pick_track(info: dict) -> Track | None:
    """Original-language subtitles only: manual first, then automatic, never translations."""
    manual = {k: v for k, v in (info.get("subtitles") or {}).items() if k not in NOT_SPEECH and v}
    auto = {k: v for k, v in (info.get("automatic_captions") or {}).items()
            if k not in NOT_SPEECH and v and not _translated(v)}
    labelled = next((k for k in auto if k.endswith("-orig")), None)
    original = base_language(labelled) or base_language(info.get("language"))
    if original is None:
        # Unknown language: a lone track is the original, several are a guess we refuse.
        only = [("manual", manual), ("automatic", auto)]
        for kind, tracks in only:
            if len(tracks) == 1:
                key = next(iter(tracks))
                return Track(kind, key, base_language(key) or key)
            if tracks:
                return None
        return None
    for kind, tracks in (("manual", manual), ("automatic", auto)):
        matches = [k for k in tracks if base_language(k) == original]
        if matches:
            exact = [labelled if kind == "automatic" else None, info.get("language"), original]
            key = next((k for k in exact if k in matches), matches[0])
            return Track(kind, key, original)
    return None


def _clean(text: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]*>|\{\\[^}]*\}", "", text)).split())


def _seconds(stamp: str) -> float:
    total = 0.0
    for part in stamp.replace(",", ".").split(":"):
        total = total * 60 + float(part)
    return total


def _parse_json3(text: str) -> list[Segment]:
    segments = []
    for event in json.loads(text).get("events", []):
        line = _clean("".join(s.get("utf8", "") for s in event.get("segs") or []))
        if line:
            start = event.get("tStartMs", 0) / 1000
            segments.append((start, start + event.get("dDurationMs", 0) / 1000, line))
    return segments


def _parse_cues(text: str) -> list[Segment]:
    """WebVTT and SRT. Drops the repeated lines of scrolling automatic captions."""
    segments: list[Segment] = []
    recent: list[str] = []
    for block in re.split(r"\n\s*\n", text.replace("\r\n", "\n").replace("\r", "\n")):
        lines = block.split("\n")
        at = next((i for i, x in enumerate(lines) if "-->" in x), None)
        if at is None:
            continue
        stamps = re.findall(r"(?:\d+:)?\d+:\d+[.,]\d+", lines[at])
        cue = [c for c in map(_clean, lines[at + 1:]) if c]
        fresh = [c for c in cue if c not in recent]
        if cue:
            recent = cue
        if len(stamps) >= 2 and fresh:
            segments.append((_seconds(stamps[0]), _seconds(stamps[1]), " ".join(fresh)))
    return segments


def parse(text: str, ext: str) -> list[Segment]:
    if ext == "json3":
        return _parse_json3(text)
    if ext in ("vtt", "srt"):
        return _parse_cues(text)
    raise ValueError(f"unsupported subtitle format: {ext}")


def clip(segments: list[Segment], start: float, end: float) -> list[Segment]:
    return [s for s in segments if s[1] > start and s[0] < end]


def timestamp(seconds: float) -> str:
    minutes, secs = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes:02d}:{secs:02d}"


def render(segments: list[Segment]) -> str:
    """Join short captions into longer lines; each timestamp costs tokens too."""
    lines: list[list] = []
    previous_end = 0.0
    for start, end, text in segments:
        fits = (lines and start - lines[-1][0] < LINE_SECONDS and start - previous_end < 3
                and len(lines[-1][1]) + len(text) < LINE_CHARS)
        if fits:
            lines[-1][1] += " " + text
        else:
            lines.append([start, text])
        previous_end = max(start, end)
    return "\n".join(f"[{timestamp(start)}] {text}" for start, text in lines)

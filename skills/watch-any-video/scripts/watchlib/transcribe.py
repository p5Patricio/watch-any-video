"""Local transcription with faster-whisper, in a child process that frees its memory on exit."""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

from . import tools
from .errors import WatchError
from .frames import LOCAL_ONLY

MIN_FREE_VRAM_MB = 3000
GPU = {"device": "cuda", "compute_type": "float16", "model": "large-v3-turbo"}
CPU = {"device": "cpu", "compute_type": "int8", "model": "small"}
WORKER = Path(__file__).resolve().parents[1] / "whisper_worker.py"


def available() -> bool:
    return importlib.util.find_spec("faster_whisper") is not None


def free_vram_mb() -> int | None:
    smi = tools.find("nvidia-smi")
    if not smi:
        return None
    proc = tools.run([smi, "--query-gpu=memory.free", "--format=csv,noheader,nounits"])
    try:
        return int(proc.stdout.strip().splitlines()[0]) if proc.returncode == 0 else None
    except (ValueError, IndexError):
        return None


def pick_config(force_cpu: bool) -> tuple[dict, str]:
    if force_cpu:
        return CPU, "--cpu"
    free = free_vram_mb()
    if free is None:
        return CPU, "no NVIDIA GPU"
    if free < MIN_FREE_VRAM_MB:
        return CPU, f"only {free} MB of GPU memory free"
    return GPU, f"{free} MB of GPU memory free"


def extract_audio(path: Path, workdir: Path, start: float, duration: float) -> Path | None:
    wav = workdir / "audio.wav"
    tools.run([tools.find("ffmpeg"), "-nostdin", "-v", "error", "-y", *LOCAL_ONLY,
               "-ss", f"{start:.3f}", "-i", path, "-t", f"{duration:.3f}", "-map", "0:a:0",
               "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", wav])
    return wav if wav.exists() and wav.stat().st_size > 1000 else None


def run_worker(cfg: dict, wav: Path, workdir: Path) -> dict:
    out = workdir / "whisper.json"
    proc = tools.run([sys.executable, WORKER, json.dumps({**cfg, "wav": str(wav), "out": str(out)})])
    if proc.returncode or not out.exists():
        lines = proc.stderr.strip().splitlines()
        raise RuntimeError(lines[-1][:300] if lines else f"exit code {proc.returncode}")
    data = json.loads(out.read_text(encoding="utf-8"))
    out.unlink()
    return data


def transcribe_wav(wav: Path, workdir: Path, force_cpu: bool, model: str | None = None):
    """Return (segments, language, device). A GPU failure or crash retries on the CPU."""
    first, reason = pick_config(force_cpu)
    error = None
    for cfg in [first] if first is CPU else [first, CPU]:
        cfg = {**cfg, "model": model or cfg["model"]}
        tools.log(f"transcribing on {cfg['device']} with {cfg['model']} ({reason})")
        try:
            data = run_worker(cfg, wav, workdir)
        except RuntimeError as exc:
            error, reason = exc, "GPU failed"
            continue
        return ([tuple(s) for s in data["segments"]], data["language"],
                f"{cfg['device']}:{cfg['model']}:{cfg['compute_type']}")
    raise WatchError("transcription_failed", "Local transcription failed.",
                     "The first run downloads a speech model and needs internet. "
                     "Then try --cpu or --whisper-model tiny.", str(error))

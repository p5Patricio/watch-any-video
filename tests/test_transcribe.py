import json
import subprocess
import sys

from conftest import SCRIPTS
from watchlib import transcribe


def test_cpu_when_vram_is_low_or_unknown(monkeypatch):
    monkeypatch.setattr(transcribe, "free_vram_mb", lambda: 1000)
    assert transcribe.pick_config(False)[0]["device"] == "cpu"
    monkeypatch.setattr(transcribe, "free_vram_mb", lambda: None)
    assert transcribe.pick_config(False)[0]["device"] == "cpu"
    monkeypatch.setattr(transcribe, "free_vram_mb", lambda: 8000)
    assert transcribe.pick_config(False)[0]["device"] == "cuda"
    assert transcribe.pick_config(True)[0]["device"] == "cpu"


def test_gpu_crash_falls_back_to_cpu(monkeypatch, tmp_path):
    seen = []

    def worker(cfg, wav, workdir):
        seen.append(cfg["device"])
        if cfg["device"] == "cuda":
            raise RuntimeError("crashed")
        return {"segments": [[0, 1, "hi"]], "language": "en"}

    monkeypatch.setattr(transcribe, "free_vram_mb", lambda: 8000)
    monkeypatch.setattr(transcribe, "run_worker", worker)
    segments, lang, device = transcribe.transcribe_wav(tmp_path / "a.wav", tmp_path, False)
    assert seen == ["cuda", "cpu"]
    assert segments == [(0, 1, "hi")] and lang == "en" and device.startswith("cpu:")


def test_worker_reports_failure_without_output(tmp_path):
    proc = subprocess.run([sys.executable, str(SCRIPTS / "whisper_worker.py"), json.dumps(
        {"wav": str(tmp_path / "missing.wav"), "out": str(tmp_path / "o.json"), "device": "cpu",
         "compute_type": "int8", "model": "tiny"})], capture_output=True)
    assert proc.returncode != 0 and not (tmp_path / "o.json").exists()

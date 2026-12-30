import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills" / "watch-any-video" / "scripts"
sys.path.insert(0, str(SCRIPTS))


@pytest.fixture(autouse=True)
def isolated_temp(tmp_path, monkeypatch):
    """Point the tool's temp root at tmp_path and disable the managed venv."""
    import tempfile

    root = tmp_path / "systemp"
    root.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(root))
    monkeypatch.setenv("WATCH_ANY_VIDEO_VENV", str(tmp_path / "no-venv"))
    return root


@pytest.fixture(scope="session")
def ffmpeg():
    path = shutil.which("ffmpeg")
    if not path:
        pytest.fail("ffmpeg is required to run the test suite")
    return path


@pytest.fixture(scope="session")
def make_video(ffmpeg, tmp_path_factory):
    """Generate small clips. Luma rises 20 levels per second from 20 when ramp=True."""
    cache = {}

    def build(width=128, height=72, seconds=10, audio=None, ramp=False, fps=10):
        key = (width, height, seconds, audio, ramp, fps)
        if key in cache:
            return cache[key]
        out = tmp_path_factory.mktemp("video") / "clip.mkv"
        source = f"color=c=gray:s={width}x{height}:r={fps}:d={seconds}"
        if ramp:
            source += ",format=yuv420p,geq=lum='20+20*T':cb=128:cr=128"
        cmd = [ffmpeg, "-v", "error", "-y", "-f", "lavfi", "-i", source]
        if audio:
            cmd += ["-f", "lavfi", "-i", audio, "-shortest"]
        cmd += ["-c:v", "mpeg4", "-q:v", "2", "-g", "30", str(out)]
        subprocess.run(cmd, check=True)
        cache[key] = out
        return out

    return build


@pytest.fixture
def run_cli(capsys):
    """Run main() in process and return (exit code, parsed stdout)."""
    import watch

    def run(*args):
        code = watch.main([str(a) for a in args])
        out = capsys.readouterr().out
        return code, json.loads(out)

    return run


@pytest.fixture
def fake_ytdlp(tmp_path, monkeypatch, make_video):
    """Replace yt-dlp with a stub that records its arguments and serves local files."""
    from watchlib import ytdlp

    state = tmp_path / "fake"
    state.mkdir()
    shutil.copy(make_video(), state / "media.mkv")

    class Fake:
        def info(self, **fields):
            base = {"id": "x", "title": "Title", "description": "Desc", "duration": 10,
                    "width": 128, "height": 72, "language": None,
                    "formats": [{"format_id": "1"}]}
            (state / "info.json").write_text(json.dumps({**base, **fields}), encoding="utf-8")

        def subtitle(self, ext, text):
            (state / f"sub.{ext}").write_text(text, encoding="utf-8")

        def fail(self, stderr, once=False):
            if once:
                (state / "fail_once").touch()
            (state / "fail.txt").write_text(stderr, encoding="utf-8")

        @property
        def calls(self):
            log = state / "calls.jsonl"
            if not log.exists():
                return []
            return [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()]

        @property
        def downloads(self):
            return [c for c in self.calls if "-f" in c]

    stub = Path(__file__).parent / "fake_ytdlp.py"
    monkeypatch.setattr(ytdlp, "base_command", lambda: [sys.executable, str(stub), str(state)])
    fake = Fake()
    fake.info()
    return fake

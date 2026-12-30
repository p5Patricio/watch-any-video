import json
import subprocess
import sys
from pathlib import Path

import pytest
import watch
from conftest import SCRIPTS
from watchlib import tools, transcribe

URL = "https://www.youtube.com/watch?v=abc"
VTT = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\nhello there\n\n00:00:08.000 --> 00:00:09.000\nbye\n"
EN = {"en": [{"url": "https://e/x", "ext": "vtt"}]}


@pytest.fixture(autouse=True)
def no_real_whisper(monkeypatch):
    monkeypatch.setattr(transcribe, "available", lambda: False)


@pytest.fixture
def whisper(monkeypatch):
    calls = []

    def fake(wav, workdir, force_cpu, model=None):
        calls.append(wav)
        return [(0.0, 1.0, "spoken words")], "en", "cpu:small:int8"

    monkeypatch.setattr(transcribe, "available", lambda: True)
    monkeypatch.setattr(transcribe, "transcribe_wav", fake)
    return calls


def codes(result):
    return {w["code"] for w in result["warnings"]}


@pytest.mark.parametrize("text,value", [("90", 90), ("1:30", 90), ("1:02:03.5", 3723.5)])
def test_time_formats(text, value):
    assert watch.parse_time(text) == value


def test_transcript_mode_uses_subtitles_without_downloading_media(run_cli, fake_ytdlp):
    fake_ytdlp.info(language="en", subtitles=EN)
    fake_ytdlp.subtitle("vtt", VTT)
    code, out = run_cli(URL, "--mode", "transcript")
    assert code == 0 and out["ok"]
    assert out["transcript"]["source"] == "manual_subtitles"
    assert "hello there" in Path(out["transcript"]["path"]).read_text(encoding="utf-8")
    assert out["sheets"] == []
    assert fake_ytdlp.downloads == []


def test_url_is_passed_after_separator_and_no_cookies_by_default(run_cli, fake_ytdlp):
    run_cli(URL)
    for call in fake_ytdlp.calls:
        assert "--ignore-config" in call
        assert not any("cookies" in a for a in call)
    assert fake_ytdlp.calls[0][-2:] == ["--", URL]


def test_session_cookies_are_never_written_to_disk(run_cli, fake_ytdlp, isolated_temp):
    fake_ytdlp.info(formats=[{"format_id": "1", "cookies": "sessionid=SECRET"}])
    _, out = run_cli(URL)
    assert "SECRET" not in json.dumps(out)
    for path in isolated_temp.rglob("*"):
        if path.is_file():
            assert b"SECRET" not in path.read_bytes()


def test_info_mode_downloads_nothing(run_cli, fake_ytdlp):
    fake_ytdlp.info(duration=3600, language="en", subtitles=EN)
    _, out = run_cli(URL, "--mode", "info")
    assert len(fake_ytdlp.calls) == 1
    assert out["subtitles"] == {"kind": "manual", "language": "en"}
    assert out["full_mode_estimate"]["sheets"] == 6
    assert out["untrusted"]["title"] == "Title"


def test_full_mode_with_subtitles_downloads_low_resolution(run_cli, fake_ytdlp):
    fake_ytdlp.info(language="en", subtitles=EN, width=1920, height=1080)
    fake_ytdlp.subtitle("vtt", VTT)
    _, out = run_cli(URL)
    call = fake_ytdlp.downloads[0]
    assert call[call.index("-S") + 1] == "res:360"
    assert out["sheets"] and out["transcript"]


def test_zoom_requests_a_section_at_higher_resolution(run_cli, fake_ytdlp):
    fake_ytdlp.info(duration=600, width=1920, height=1080)
    _, out = run_cli(URL, "--mode", "frames", "--start", "1:00", "--end", "1:10")
    call = fake_ytdlp.downloads[0]
    assert call[call.index("--download-sections") + 1] == "*60.000-70.000"
    assert call[call.index("-S") + 1] == "res:720"
    assert out["sheet_layout"]["grid"] == [2, 2]
    assert out["sheets"][0]["frame_times"][0] == pytest.approx(60, abs=0.2)


def test_unknown_duration_is_measured_after_download(run_cli, fake_ytdlp):
    fake_ytdlp.info(duration=None)
    assert run_cli(URL, "--mode", "info")[1]["duration_seconds"] is None
    _, out = run_cli(URL, "--mode", "frames")
    assert out["duration_seconds"] == pytest.approx(10, abs=0.2)
    assert out["sheets"][0]["frame_times"][-1] > 9
    _, out = run_cli(URL, "--mode", "frames", "--start", "5")
    assert out["ok"], out
    call = fake_ytdlp.downloads[-1]
    assert call[call.index("--download-sections") + 1] == "*5.000-inf"


def test_missing_whisper_degrades_with_a_fix(run_cli, make_video):
    code, out = run_cli(make_video(audio="sine=d=10"))
    assert code == 0 and out["ok"] and out["sheets"] and out["transcript"] is None
    warning = next(w for w in out["warnings"] if w["code"] == "missing_faster_whisper")
    assert "pip" in warning["fix"]


def test_no_audio_is_reported(run_cli, make_video, whisper):
    _, out = run_cli(make_video())
    assert out["ok"] and "no_audio" in codes(out) and not whisper


def test_no_speech_is_reported(run_cli, make_video, monkeypatch):
    monkeypatch.setattr(transcribe, "available", lambda: True)
    monkeypatch.setattr(transcribe, "transcribe_wav", lambda *a, **k: ([], None, "cpu"))
    _, out = run_cli(make_video(audio="sine=d=10"))
    assert "no_speech" in codes(out) and out["transcript"] is None


def test_local_transcript_range_has_absolute_times(run_cli, make_video, whisper):
    _, out = run_cli(make_video(audio="sine=d=10"), "--mode", "transcript", "--start", "5", "--end", "8")
    assert out["sheets"] == []
    assert Path(out["transcript"]["path"]).read_text(encoding="utf-8") == "[00:05] spoken words"


def test_failed_subtitles_fall_back_to_local_transcription(run_cli, fake_ytdlp, make_video, whisper):
    fake_ytdlp.info(language="en", subtitles=EN)
    _, out = run_cli(URL)
    assert "subtitles_failed" in codes(out)
    assert out["transcript"] is None and "no_audio" in codes(out)


def test_missing_ffmpeg_still_returns_subtitles(run_cli, fake_ytdlp, monkeypatch):
    monkeypatch.setattr(tools, "find", lambda name: None)
    fake_ytdlp.info(language="en", subtitles=EN)
    fake_ytdlp.subtitle("vtt", VTT)
    code, out = run_cli(URL)
    assert code == 0 and out["transcript"] and "missing_ffmpeg" in codes(out)


def test_nothing_deliverable_is_an_error(run_cli, make_video, monkeypatch):
    monkeypatch.setattr(tools, "find", lambda name: None)
    code, out = run_cli(make_video(), "--mode", "frames")
    assert code == 1 and out["error"]["code"] == "missing_ffmpeg"


def test_max_sheets_and_grid(run_cli, make_video):
    _, out = run_cli(make_video(seconds=40, fps=5), "--max-sheets", "1", "--grid", "3x3")
    assert len(out["sheets"]) == 1
    assert len(out["sheets"][0]["frame_times"]) == 9
    assert out["sheets"][0]["frame_times"][-1] > 39


@pytest.mark.parametrize("size", [(1080, 1920), (1920, 1080)])
def test_orientation(run_cli, make_video, size):
    _, out = run_cli(make_video(*size, seconds=2, fps=2))
    width, height = out["sheet_layout"]["size"]
    assert (height > width) == (size[1] > size[0])
    assert out["sheets"][0]["estimated_tokens"] <= 1500


@pytest.mark.parametrize("args,code", [
    (["missing.mp4"], "file_not_found"), ([URL, "--start", "9", "--end", "3"], "invalid_argument"),
    ([URL, "--max-sheets", "0"], "invalid_argument"), ([URL, "--grid", "9"], "invalid_argument"),
    ([], "invalid_argument"), (["--nope"], "invalid_argument")])
def test_bad_input_is_json(run_cli, fake_ytdlp, args, code):
    rc, out = run_cli(*args)
    assert rc != 0 and out["ok"] is False and out["error"]["code"] == code


def test_download_error_is_classified(run_cli, fake_ytdlp):
    fake_ytdlp.fail("ERROR: [youtube] abc: Private video. Sign in")
    rc, out = run_cli(URL)
    assert rc == 1 and out["error"]["code"] == "private_video" and out["error"]["fix"]


EMPTY = "ERROR: [Instagram] x: Instagram sent an empty media response. Use --cookies-from-browser"


def test_unreadable_instagram_page_is_retried_once(run_cli, fake_ytdlp):
    fake_ytdlp.fail(EMPTY, once=True)
    code, out = run_cli("https://www.instagram.com/reel/x/", "--mode", "info")
    assert code == 0 and out["ok"]
    assert len([c for c in fake_ytdlp.calls if "-J" in c]) == 2


def test_unreadable_instagram_page_does_not_lead_with_cookies(run_cli, fake_ytdlp):
    fake_ytdlp.fail(EMPTY)
    _, out = run_cli("https://www.instagram.com/reel/x/", "--mode", "info")
    assert out["error"]["code"] == "instagram_unreadable"
    assert "curl-cffi" in out["error"]["fix"]
    assert len([c for c in fake_ytdlp.calls if "-J" in c]) == 2


def test_other_errors_are_not_retried(run_cli, fake_ytdlp):
    fake_ytdlp.fail("ERROR: [Instagram] x: login required")
    run_cli("https://www.instagram.com/reel/x/", "--mode", "info")
    assert len([c for c in fake_ytdlp.calls if "-J" in c]) == 1


def test_live_and_empty_playlists_are_rejected(run_cli, fake_ytdlp):
    fake_ytdlp.info(is_live=True)
    assert run_cli(URL)[1]["error"]["code"] == "live_stream"
    fake_ytdlp.info(_type="playlist", entries=[])
    assert run_cli(URL)[1]["error"]["code"] == "no_video"


def test_doctor_lists_installs_for_every_system(run_cli, monkeypatch):
    monkeypatch.setattr(tools, "find", lambda name: None)
    code, out = run_cli("--doctor")
    assert code == 1 and out["ok"] is False
    ffmpeg = next(c for c in out["checks"] if c["name"] == "ffmpeg")
    assert ffmpeg["status"] == "missing"
    assert set(ffmpeg["install"]) == {"windows", "macos", "linux"}
    assert all("-m venv" in cmd for cmd in out["create_environment_first"].values())


def test_doctor_reports_missing_browser_impersonation(run_cli, monkeypatch):
    import importlib.util

    present = {"yt_dlp", "yt_dlp_ejs"}
    monkeypatch.setattr(importlib.util, "find_spec", lambda name: name in present or None)
    _, out = run_cli("--doctor")
    check = next(c for c in out["checks"] if c["name"] == "browser-impersonation")
    assert check["status"] == "missing" and "curl-cffi" in check["install"]["linux"]


def test_real_process_prints_one_json_object(make_video):
    proc = subprocess.run([sys.executable, str(SCRIPTS / "watch.py"), str(make_video()),
                           "--mode", "frames"], capture_output=True, encoding="utf-8")
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout)["sheets"]
    assert "[watch-any-video]" in proc.stderr


def test_managed_venv_is_used_when_present(make_video, tmp_path):
    import os
    import venv

    target = tmp_path / "venv"
    venv.create(target, with_pip=False)
    env = {**os.environ, "WATCH_ANY_VIDEO_VENV": str(target)}
    proc = subprocess.run([sys.executable, str(SCRIPTS / "watch.py"), "--doctor"],
                          capture_output=True, encoding="utf-8", env=env)
    python = next(c for c in json.loads(proc.stdout)["checks"] if c["name"] == "python")
    assert python["managed_venv"] is True

import os
import shutil

from watchlib import tools


def test_programs_in_the_current_folder_are_ignored(tmp_path, monkeypatch, ffmpeg):
    name = "wav-planted.exe" if os.name == "nt" else "wav-planted"
    shutil.copy(ffmpeg, tmp_path / name)
    (tmp_path / name).chmod(0o755)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PATH", str(tmp_path) + os.pathsep + os.environ["PATH"])
    assert tools.find("wav-planted") is None
    assert tools.find("ffmpeg")

import os
import time

import pytest
from watchlib import workspace
from watchlib.errors import WatchError


def test_each_run_gets_its_own_folder():
    assert workspace.create() != workspace.create()


def test_only_own_folders_are_removed(isolated_temp, tmp_path):
    own = workspace.create()
    workspace.remove(own)
    assert not own.exists()
    lookalike = isolated_temp / (workspace.PREFIX + "abc")
    lookalike.mkdir()
    outside = tmp_path / (workspace.PREFIX + "x")
    outside.mkdir()
    (outside / workspace.MARKER).touch()
    for path in (lookalike, outside, isolated_temp, own.parent / "missing"):
        with pytest.raises(WatchError):
            workspace.remove(path)
    assert lookalike.exists() and outside.exists()


def test_sweep_removes_only_old_own_folders(isolated_temp):
    old, new = workspace.create(), workspace.create()
    foreign = isolated_temp / "other"
    foreign.mkdir()
    past = time.time() - 3 * 86400
    for path in (old / workspace.MARKER, foreign):
        os.utime(path, (past, past))
    workspace.sweep()
    assert not old.exists() and new.exists() and foreign.exists()

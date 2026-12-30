import subprocess

import pytest
from watchlib import frames


@pytest.mark.parametrize("size", [(1920, 1080), (1080, 1920), (1000, 1000), (3840, 1600), (640, 480)])
@pytest.mark.parametrize("grid", [(4, 4), (3, 3), (2, 2), (1, 1)])
def test_sheet_never_exceeds_token_budget(size, grid):
    tw, th = frames.plan_tile(*size, *grid, 1500)
    w, h = frames.sheet_size(tw, th, *grid)
    assert frames.image_tokens(w, h) <= 1500
    assert max(w, h) <= 1568
    assert tw % 2 == 0 and th % 2 == 0
    assert tw / th == pytest.approx(size[0] / size[1], rel=0.03)


def test_vertical_and_horizontal_cost_about_the_same():
    costs = []
    for size in [(1920, 1080), (1080, 1920)]:
        tile = frames.plan_tile(*size, 4, 4, 1500)
        costs.append(frames.image_tokens(*frames.sheet_size(*tile, 4, 4)))
    assert abs(costs[0] - costs[1]) < 100


def test_tiles_are_never_upscaled():
    assert frames.plan_tile(100, 60, 1, 1, 1500) == (100, 60)


def test_image_tokens_matches_published_examples():
    assert frames.image_tokens(1000, 1000) == 1296
    assert frames.image_tokens(1920, 1080) == 2691


@pytest.mark.parametrize("seconds,expected", [(1, 1), (30, 1), (60, 2), (180, 6), (3600, 6), (36000, 6)])
def test_sheet_count_is_capped(seconds, expected):
    assert frames.plan_sheets(seconds, 16, 6) == expected


def test_samples_cover_the_whole_range():
    times = frames.sample_times(0, 3600, 96)
    assert len(times) == 96
    assert times[0] == 0
    assert times[-1] > 3595
    gaps = [b - a for a, b in zip(times, times[1:])]
    assert max(gaps) - min(gaps) < 0.01


def test_reported_times_match_the_picture(make_video, tmp_path, ffmpeg):
    video = make_video(ramp=True)
    sheets, layout = frames.extract_sheets(video, tmp_path, start=0, end=10, offset=0,
                                      grid=(4, 4), max_sheets=1, sheet_tokens=1500)
    sheet = sheets[0]
    assert len(sheet["frame_times"]) == 16
    raw = subprocess.run([ffmpeg, "-v", "error", "-i", sheet["path"], "-f", "rawvideo",
                          "-pix_fmt", "gray", "-"], capture_output=True, check=True).stdout
    tw, th = layout["tile"]
    for i, t in enumerate(sheet["frame_times"]):
        x = (i % 4) * (tw + frames.PADDING) + tw // 2
        y = (i // 4) * (th + frames.PADDING) + th // 2
        level = raw[y * layout["size"][0] + x]
        expected = (20 + 20 * t - 16) * 255 / 219
        assert level == pytest.approx(expected, abs=6), f"tile {i} at {t}s"


def test_offset_shifts_reported_times(make_video, tmp_path):
    sheets, _ = frames.extract_sheets(make_video(), tmp_path, start=0, end=10, offset=100,
                                      grid=(2, 2), max_sheets=1, sheet_tokens=1500)
    times = sheets[0]["frame_times"]
    assert times[0] == pytest.approx(100, abs=0.1)
    assert 109 < times[-1] <= 110


def test_probe_applies_rotation_and_reports_audio(make_video):
    info = frames.probe(make_video(audio="sine=d=10"))
    assert (info.width, info.height) == (128, 72)
    assert info.has_audio
    assert info.duration == pytest.approx(10, abs=0.3)
    assert frames.display_size({"width": 1920, "height": 1080,
                                "side_data_list": [{"rotation": -90}]}) == (1080, 1920)

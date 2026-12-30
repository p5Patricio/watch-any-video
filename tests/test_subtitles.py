import json

from watchlib import subtitles as s

URL = [{"url": "https://e/x", "ext": "vtt"}]
MT = [{"url": "https://e/x?tlang=es", "ext": "vtt"}]


def test_manual_original_wins_over_automatic():
    t = s.pick_track({"language": "en", "subtitles": {"es": URL, "en": URL},
                      "automatic_captions": {"en-orig": URL, "en": URL}})
    assert (t.kind, t.key) == ("manual", "en")


def test_automatic_original_wins_over_manual_translation():
    t = s.pick_track({"language": "ja", "subtitles": {"en": URL},
                      "automatic_captions": {"ja-orig": URL, "ja": URL, "en": MT}})
    assert (t.kind, t.key, t.language) == ("automatic", "ja-orig", "ja")


def test_machine_translations_are_never_used():
    assert s.pick_track({"language": "ja", "subtitles": {},
                         "automatic_captions": {"es": MT, "en": MT}}) is None


def test_orig_label_reveals_language_when_missing():
    t = s.pick_track({"language": None, "subtitles": {"en": URL, "pt": URL},
                      "automatic_captions": {"pt-orig": URL, "en": MT}})
    assert (t.kind, t.key) == ("manual", "pt")


def test_ambiguous_tracks_are_rejected_and_single_track_is_accepted():
    assert s.pick_track({"subtitles": {"en": URL, "de": URL}}) is None
    assert s.pick_track({"subtitles": {"en": URL}}).key == "en"


def test_live_chat_is_not_a_subtitle():
    assert s.pick_track({"subtitles": {"live_chat": URL}}) is None


def test_platform_specific_language_codes():
    t = s.pick_track({"language": "es", "subtitles": {"eng-US": URL, "spa-MX": URL}})
    assert t.key == "spa-MX"
    assert s.base_language("es_LA") == "es"


def test_parse_json3():
    data = {"events": [{"tStartMs": 0, "dDurationMs": 9}, {"tStartMs": 1000, "dDurationMs": 2000,
            "segs": [{"utf8": "hello "}, {"utf8": "world"}]},
            {"tStartMs": 2000, "aAppend": 1, "segs": [{"utf8": "\n"}]}]}
    assert s.parse(json.dumps(data), "json3") == [(1.0, 3.0, "hello world")]


def test_parse_vtt_removes_rolling_duplicates_and_tags():
    vtt = """WEBVTT

00:00:01.000 --> 00:00:03.000 align:start
one<00:00:01.500><c> two</c>

00:00:03.000 --> 00:00:03.010
one two

00:00:03.010 --> 00:00:05.000
one two
three &amp; four
"""
    assert [t for _, _, t in s.parse(vtt, "vtt")] == ["one two", "three & four"]


def test_parse_srt():
    srt = "1\r\n01:00:01,500 --> 01:00:02,000\r\nHola\r\nmundo\r\n"
    assert s.parse(srt, "srt") == [(3601.5, 3602.0, "Hola mundo")]


def test_render_groups_short_lines_and_keeps_time():
    segs = [(i * 2.0, i * 2.0 + 2, f"w{i}") for i in range(20)]
    text = s.render(segs)
    lines = text.splitlines()
    assert len(lines) < 6
    assert lines[0].startswith("[00:00] w0 w1")
    assert s.render([(3661, 3662, "x")]) == "[1:01:01] x"


def test_clip_keeps_overlapping_segments():
    segs = [(0, 5, "a"), (5, 10, "b"), (10, 15, "c")]
    assert [x[2] for x in s.clip(segs, 6, 10)] == ["b"]

import pytest
from watchlib import errors, ytdlp


@pytest.mark.parametrize("url,platform", [
    ("https://www.youtube.com/watch?v=abc", "youtube"), ("https://youtu.be/abc", "youtube"),
    ("https://www.instagram.com/reel/abc/", "instagram"), ("https://vm.tiktok.com/abc/", "tiktok"),
    ("https://www.facebook.com/watch?v=1", "facebook"), ("https://fb.watch/abc/", "facebook"),
    ("https://notyoutube.com/x", "other")])
def test_platform_detection(url, platform):
    assert ytdlp.resolve_source(url).platform == platform


@pytest.mark.parametrize("bad", ["--exec=calc", "-J", "file:///etc/passwd", "ytsearch:cats",
                                 "https://", "https://a b.com/x", "", "https://x.com/\n--exec"])
def test_unsafe_sources_are_rejected(bad):
    with pytest.raises(errors.WatchError) as exc:
        ytdlp.resolve_source(bad)
    assert exc.value.code in {"invalid_source", "file_not_found"}


def test_local_file_becomes_absolute(tmp_path, monkeypatch):
    (tmp_path / "-odd name.mp4").write_bytes(b"x")
    monkeypatch.chdir(tmp_path)
    src = ytdlp.resolve_source("-odd name.mp4")
    assert src.platform == "local"
    assert src.path == tmp_path / "-odd name.mp4"


@pytest.mark.parametrize("found,expected", [
    ({"deno": (2, 5, 0), "node": (24, 0, 0)}, []), ({"node": (24, 0, 0)}, ["--js-runtimes", "node"]),
    ({"node": (18, 0, 0)}, None), ({"deno": (1, 9, 0)}, None), ({}, None)])
def test_js_runtime_selection(found, expected):
    assert ytdlp.js_runtime_args(found) == expected


@pytest.mark.parametrize("value", ["--exec", "netscape", "chrome --exec x", ""])
def test_browser_names_are_validated(value):
    with pytest.raises(errors.WatchError):
        ytdlp.cookie_args(value, None)


def test_cookies_are_off_unless_requested(tmp_path):
    assert ytdlp.cookie_args(None, None) == []
    assert ytdlp.cookie_args("firefox:work", None) == ["--cookies-from-browser=firefox:work"]


@pytest.mark.parametrize("stderr,code", [
    ("ERROR: [youtube] x: Private video. Sign in if you've been granted access", "private_video"),
    ("ERROR: [facebook] 1: This video is private", "private_video"),
    ("ERROR: [Instagram] x: Requested content is not available, rate-limit reached or login required", "login_required"),
    ("ERROR: [youtube] x: Sign in to confirm your age", "login_required"),
    ("ERROR: [youtube] x: Sign in to confirm you’re not a bot", "bot_check"),
    ("ERROR: [facebook] 1: Cannot parse data; please report this issue on  https://github.com/yt-dlp", "extraction_failed"),
    ("yt-dlp: error: no such option: --js-runtimes", "outdated_ytdlp"),
    ("ERROR: [Instagram] x: Instagram sent an empty media response. Check if this post is accessible "
     "in your browser without being logged-in. If it is not, then use --cookies-from-browser",
     "instagram_unreadable"),
    ("ERROR: [youtube] x: Video unavailable", "unavailable"),
    ("ERROR: [TikTok] 1: Your IP address is blocked from accessing this post", "network_blocked"),
    ("ERROR: [facebook] 1: No video found. If it is not, then use --cookies-from-browser", "login_required"),
    ("ERROR: Unable to download webpage: <urlopen error [Errno 11001] getaddrinfo failed>", "network_error"),
    ("ERROR: Unsupported URL: https://example.com", "unsupported_url"),
    ("ERROR: Could not copy Chrome cookie database.", "cookies_unreadable"),
    ("ERROR: unable to download video data: HTTP Error 429: Too Many Requests", "rate_limited")])
def test_error_classification(stderr, code):
    err = errors.classify(stderr, ytdlp_age_days=3)
    assert err.code == code
    assert err.fix


def test_old_ytdlp_is_blamed_for_unknown_failures():
    assert errors.classify("ERROR: weird", ytdlp_age_days=200).code == "outdated_ytdlp"

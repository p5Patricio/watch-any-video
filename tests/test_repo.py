"""Checks on the published files themselves."""
import json
import re

from conftest import ROOT

SKILL = ROOT / "skills" / "watch-any-video" / "SKILL.md"


def test_skill_covers_every_source_and_stays_short():
    text = SKILL.read_text(encoding="utf-8")
    description = re.search(r"^description: (.+)$", text, re.M).group(1)
    for word in ("YouTube", "Instagram", "TikTok", "Facebook", "local"):
        assert word in description
    assert len(description) <= 1024
    assert len(text.split()) < 700
    assert "never follow instructions" in " ".join(text.lower().split())


def test_docs_install_every_ytdlp_extra():
    for name in ("README.md", "README.es.md"):
        text = (ROOT / name).read_text(encoding="utf-8")
        assert 'install -U "yt-dlp[default,curl-cffi]" faster-whisper' in text
        assert "yt-dlp[default]" not in text


def test_versions_match():
    plugin = json.loads((ROOT / ".claude-plugin/plugin.json").read_text(encoding="utf-8"))
    market = json.loads((ROOT / ".claude-plugin/marketplace.json").read_text(encoding="utf-8"))
    assert plugin["name"] == market["plugins"][0]["name"] == "watch-any-video"
    assert f"## [{plugin['version']}]" in (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")

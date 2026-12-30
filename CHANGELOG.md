# Changelog

## [0.1.1] - 2026-12-29

- Fixed public Instagram videos sometimes failing with a wrong request to sign in.
  Instagram serves some pages in a layout that yt-dlp cannot read. The install now
  includes `curl-cffi`, which lets yt-dlp avoid that page, and the skill retries once.
- New `instagram_unreadable` error, separate from `login_required`.
- The doctor checks for `curl-cffi`.
- Claude explains which browser session would be read before asking to use cookies.

To get the fix, repeat the `pip install -U` command from the README.

## [0.1.0] - 2026-12-29

First public release.

- YouTube, Instagram, TikTok, Facebook and local files.
- Contact sheets with a fixed token budget, a sheet limit and exact frame times.
- Zoom into a time range at higher resolution.
- Platform subtitles in the original language first; local faster-whisper otherwise.
- Clear errors, a dependency check and no cookies unless requested.

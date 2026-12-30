# watch-any-video

[Español](README.es.md)

A Claude Code skill that lets Claude understand videos from **YouTube, Instagram,
TikTok, Facebook and local files**. It turns a video into contact sheets of frames,
a timestamped transcript and the post's description, with a low, predictable token
cost. No API keys and no external transcription services.

> Claude sees still frames, not continuous motion. Something that happens between
> two frames can be missed; ask for a zoom on that moment.

## Install

You need Python 3.10+, ffmpeg and, for YouTube, Deno 2.3+ or Node.js 22+.

### 1. System tools

**Windows 11** (PowerShell)

```powershell
winget install Python.Python.3.12
winget install Gyan.FFmpeg
winget install DenoLand.Deno
```

**macOS**

```bash
brew install python ffmpeg deno
```

**Linux** (Debian or Ubuntu)

```bash
sudo apt install python3 python3-venv ffmpeg
curl -fsSL https://deno.land/install.sh | sh
```

Skip what you already have. Node.js 22+ works instead of Deno. Open a new terminal
afterwards so the programs are found.

### 2. Python packages

They go in a private environment that the skill finds by itself, so nothing else
on your computer changes.

**Windows**

```powershell
python -m venv "$HOME\.watch-any-video\venv"
& "$HOME\.watch-any-video\venv\Scripts\python.exe" -m pip install -U "yt-dlp[default,curl-cffi]" faster-whisper
```

**macOS and Linux**

```bash
python3 -m venv ~/.watch-any-video/venv
~/.watch-any-video/venv/bin/python -m pip install -U "yt-dlp[default,curl-cffi]" faster-whisper
```

`faster-whisper` is optional: without it, videos that have no subtitles get no
transcript. Run the same `pip install` command from time to time, because platforms
change and yt-dlp must keep up.

### 3. The skill

**As a plugin (recommended)**

```bash
claude plugin marketplace add p5Patricio/watch-any-video
claude plugin install watch-any-video@p5patricio
```

**Or by hand:** copy the folder `skills/watch-any-video` of this repository to
`~/.claude/skills/watch-any-video`. Use one method, not both.

Start a new Claude Code session afterwards.

### 4. Check

Ask Claude: *"Run the watch-any-video doctor"*. It lists what is missing and the
install command for each system. It never installs anything by itself.

## Use

Paste a link or a file path and ask:

- *Summarize this video: https://www.youtube.com/watch?v=...*
- *What does she say about pricing in this Reel? https://www.instagram.com/reel/...*
- *Read the code shown at 12:40 in C:\Videos\class.mp4*
- *Transcribe this TikTok, no images needed.*

You can also run the script directly. stdout is one JSON object; progress goes to stderr.

```bash
python skills/watch-any-video/scripts/watch.py "VIDEO" --mode transcript
python skills/watch-any-video/scripts/watch.py "VIDEO" --mode frames --start 12:35 --end 12:45
```

| Option | Effect |
| --- | --- |
| `--mode info` | Length, title, description, available subtitles. Downloads no media. |
| `--mode transcript` | No images. With subtitles, the video is not downloaded. |
| `--mode frames` | No transcript. |
| `--mode full` | Frames and transcript (default). |
| `--start`, `--end` | Analyze only that range, with larger frames. |
| `--max-sheets N` | Image limit, 1 to 20. Default 6. |
| `--grid CxR` | Frames per sheet. Default `4x4`, or `2x2` with a range. |
| `--sheet-tokens N` | Token budget per sheet. Default 1500. |
| `--cpu`, `--whisper-model NAME` | Control local transcription. |
| `--doctor`, `--cleanup WORK_DIR` | Check dependencies; delete a run's files. |

## Token use

Each sheet is sized to stay under 1,500 tokens whether the video is vertical or
horizontal. The default limit is **6 sheets**: at 16 frames per sheet, that is one
frame every 2 seconds for the first 192 seconds, enough for a 3-minute short at full
density, and at most about 9,000 image tokens. Longer videos use the same 96 frames
spread from beginning to end.

**Measured on real videos** (Windows 11, December 2026). Image counts, sizes and
transcripts are real outputs. Image tokens come from applying
[Anthropic's published formula](https://platform.claude.com/docs/en/build-with-claude/vision)
to the real image size. Transcript tokens are an estimate (characters / 3.5).

| Video | Length | Sheets | Size on disk | Image tokens | Transcript tokens (est.) |
| --- | --- | --- | --- | --- | --- |
| Instagram Reel, vertical | 0:14 | 1 (804x1420) | 231 KB | 1,479 | 6 |
| TikTok, vertical | 0:21 | 1 (804x1420) | 178 KB | 1,479 | 105 |
| Facebook, square | 0:44 | 2 (1060x1060) | 505 KB | 2,888 | 21 |
| YouTube talk, horizontal | 14:04 | 6 (1428x812) | 736 KB | 8,874 | 3,757 |
| YouTube lecture, horizontal | 45:38 | 6 (1428x812) | 860 KB | 8,874 | 9,196 |
| Zoom on 8 seconds of the talk | 0:08 | 1 (1428x804) | 67 KB | 1,479 | none |

**Estimated, not measured:** a 1-hour talk would cost the same 8,874 image tokens
plus roughly 12,000 to 16,000 for the transcript. Taking a frame every 2 seconds with
no limit would produce 113 sheets, about 167,000 image tokens at this sheet size.

Claude's own reasoning, the skill instructions and the JSON result add to these numbers.

## Videos that require signing in

The skill never uses your cookies unless you ask. When a platform demands a session,
Claude tells you and waits. If you agree, it adds one of these:

- `--cookies-from-browser firefox` reads the session of that browser. On Windows,
  Chrome and Edge encrypt their cookies and usually fail; Firefox works better.
- `--cookies FILE` uses a `cookies.txt` you exported. yt-dlp may update that file.

Platforms can limit or suspend accounts used with automated tools. This tool never
prints or copies cookies, and deletes nothing from your browser.

## Limits

- Live streams, photo posts, profiles and whole playlists are not supported. From a
  post with several videos, only the first is analyzed.
- Other sites that yt-dlp supports may work, but are not tested.
- Subtitles inside local files are ignored; the audio is transcribed instead.
- Automatic subtitles and local transcription make mistakes, above all with music,
  names and noise. Speakers are not identified.
- Local transcription uses an NVIDIA GPU only when at least 3 GB of its memory is
  free. Otherwise it uses the CPU, which can take many minutes on long videos. GPU
  use also needs the CUDA 12 libraries: the CUDA Toolkit or, on Windows,
  `pip install nvidia-cublas-cu12 nvidia-cudnn-cu12` in the same environment.
- Platforms change often and block some networks. A video that works today can fail
  tomorrow until yt-dlp is updated.

### What has been verified

| | Windows 11 | macOS | Linux |
| --- | --- | --- | --- |
| Automated tests (generated videos) | Yes | In CI | In CI |
| Real videos from the four platforms | Yes | **Not verified** | **Not verified** |

## Privacy and safety

- Frames and transcripts are created on your computer. What Claude reads (sheets,
  transcript, description) is sent to Anthropic as part of your conversation.
- The script connects to the video's platform and, the first time it transcribes, to
  Hugging Face to download the speech model (about 0.5 GB on CPU, 1.6 GB on GPU).
- Each run uses its own temporary folder. Folders older than 24 hours are deleted on
  the next run, and only if this tool created them.
- Text inside a video can try to give Claude orders. The skill tells Claude to treat
  it as untrusted data, which lowers that risk but does not remove it.
- Respect copyright and each platform's terms of service. You are responsible for
  having the right to download and analyze a video.

## Troubleshooting

| Error code | What to do |
| --- | --- |
| `missing_ytdlp`, `missing_ffmpeg`, `missing_faster_whisper` | Follow the install steps above. If you just installed ffmpeg, open a new terminal. |
| `missing_js_runtime`, `missing_youtube_solver` | Install Deno or Node.js 22+, and reinstall `"yt-dlp[default,curl-cffi]"` with the quotes. |
| `outdated_ytdlp`, `extraction_failed` | Repeat the `pip install -U` command from step 2. |
| `login_required`, `private_video` | See [Videos that require signing in](#videos-that-require-signing-in). |
| `instagram_unreadable` | Usually not a sign-in problem: yt-dlp cannot read some versions of Instagram's page. Retry, and repeat the `pip install -U` command from step 2, which adds `curl-cffi` to avoid that page. |
| `bot_check`, `rate_limited`, `network_blocked` | Wait, turn off the VPN or try another network. |
| `transcription_failed` | Check your connection the first time, then try `--cpu` or `--whisper-model tiny`. |

If `python` is not found on Windows, turn off the Python entries in
*Settings > Apps > App execution aliases* and reopen the terminal.

## Update

```bash
claude plugin marketplace update p5patricio
claude plugin update watch-any-video@p5patricio
```

Repeat the `pip install -U` command from step 2 as well, then start a new session.

## Uninstall

```bash
claude plugin uninstall watch-any-video@p5patricio
claude plugin marketplace remove p5patricio
```

Then delete the `.watch-any-video` folder in your home folder. Speech models stay in
the Hugging Face cache (`.cache/huggingface` in your home folder).

## Development

```bash
python -m pip install pytest
python -m pytest
```

The tests generate their own videos with ffmpeg and never contact a platform.

## License

[MIT](LICENSE)

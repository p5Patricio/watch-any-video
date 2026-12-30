"""Stand-in for the yt-dlp command line. argv[1] is the state folder."""
import json
import shutil
import sys
from pathlib import Path

state, args = Path(sys.argv[1]), sys.argv[2:]
with open(state / "calls.jsonl", "a", encoding="utf-8") as log:
    log.write(json.dumps(args) + "\n")
if (state / "fail.txt").exists():
    sys.stderr.write((state / "fail.txt").read_text(encoding="utf-8"))
    if (state / "fail_once").exists():
        (state / "fail.txt").unlink()
    sys.exit(1)
if "-J" in args:
    print((state / "info.json").read_text(encoding="utf-8"))
elif "--skip-download" in args:
    for sub in state.glob("sub.*"):
        shutil.copy(sub, Path.cwd() / f"subs.en{sub.suffix}")
else:
    shutil.copy(state / "media.mkv", Path.cwd() / "media.mkv")

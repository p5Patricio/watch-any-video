"""Errors that tell the user what went wrong and how to fix it."""
from __future__ import annotations

import re

UPDATE_FIX = (
    'Update yt-dlp: python -m pip install -U "yt-dlp[default,curl-cffi]" (run it with the Python that has '
    "yt-dlp), or use the package manager you installed it with. Platforms change often."
)
COOKIE_FIX = (
    "This needs a signed-in session. Only if the user agrees, retry with "
    "--cookies-from-browser firefox (or another browser where they are signed in), "
    "or --cookies FILE."
)
STALE_DAYS = 90


class WatchError(Exception):
    def __init__(self, code: str, message: str, fix: str = "", detail: str = ""):
        super().__init__(message)
        self.code, self.message, self.fix, self.detail = code, message, fix, detail

    def as_dict(self) -> dict:
        data = {"code": self.code, "message": self.message, "fix": self.fix}
        if self.detail:
            data["detail"] = self.detail
        return data


# First match wins, so specific patterns come before generic ones.
RULES = [
    ("outdated_ytdlp", r"no such option", "This yt-dlp version is too old for this tool.", UPDATE_FIX),
    ("cookies_unreadable",
     r"could not copy .*cookie|failed to decrypt|could not find .*cookies? database|cookies? file",
     "yt-dlp could not read the cookies.",
     "Close the browser and retry, use Firefox (Chrome and Edge encrypt cookies on Windows), "
     "or export a cookies.txt file and pass --cookies FILE."),
    # Not a refusal: Instagram sometimes serves a page layout that yt-dlp cannot parse, even
    # though the video is in it. With curl-cffi, yt-dlp asks Instagram's API instead.
    ("instagram_unreadable", r"empty media response",
     "yt-dlp could not find the video in Instagram's response.",
     "This is usually a yt-dlp reading problem, not a sign-in problem. Retry, and make sure "
     '"yt-dlp[default,curl-cffi]" is installed (run watch.py --doctor). Only if the link does not '
     "open in a private browser window does it need a signed-in session."),
    ("bot_check", r"confirm you.{0,3}re not a bot",
     "The platform is blocking this network as a suspected bot.",
     "Wait a while, turn off any VPN and update yt-dlp. " + COOKIE_FIX),
    ("private_video", r"private video|video is private|account is private|this post is private",
     "The video is private.",
     "Only accounts with access can see it. If the user has access: " + COOKIE_FIX),
    ("login_required",
     r"log ?in required|login required|sign in to confirm your age|requires? (a )?login|"
     r"log in to|registered users|--cookies|only available for.*members",
     "The platform only shows this video to signed-in users, or it was removed.", COOKIE_FIX),
    ("rate_limited", r"HTTP Error 429|too many requests|rate.?limit",
     "The platform is limiting requests from this network.", "Wait a few minutes and retry."),
    ("network_blocked", r"IP address is blocked",
     "The platform refuses to show this video to this network.",
     "Check that the link opens in a private browser window. It may be removed, restricted by "
     "region, or blocked for this connection; another network may work."),
    ("geo_restricted", r"not available (in|from) your (country|location)|geo.?restrict",
     "The video is not available in this region.", "There is no fix from this tool."),
    ("unavailable",
     r"video unavailable|has been removed|no longer available|not available|HTTP Error 404|"
     r"does not exist|HTTP Error 410",
     "The video does not exist or is no longer available.", "Check the link in a browser."),
    ("network_error",
     r"getaddrinfo|timed out|connection (refused|reset|aborted)|name resolution|"
     r"network is unreachable|failed to resolve|certificate",
     "Could not reach the platform.", "Check the internet connection, VPN or proxy, then retry."),
    ("unsupported_url", r"unsupported url|no video could be found|there is no video",
     "No supported video was found at this address.",
     "Open the link in a browser and copy the address of the video itself."),
]


def last_error_line(stderr: str) -> str:
    lines = [x.strip() for x in stderr.splitlines() if x.strip()]
    picked = [x for x in lines if "error" in x.lower()] or lines
    return re.sub(r"[\x00-\x1f\x7f]", " ", picked[-1])[:400] if picked else ""


def classify(stderr: str, ytdlp_age_days: int | None = None) -> WatchError:
    """Turn yt-dlp's stderr into a WatchError with a stable code."""
    line = last_error_line(stderr)
    detail = line[:200]
    for code, pattern, message, fix in RULES:
        if re.search(pattern, line, re.I):
            return WatchError(code, message, fix, detail)
    if ytdlp_age_days is not None and ytdlp_age_days > STALE_DAYS:
        return WatchError("outdated_ytdlp", f"yt-dlp failed and is {ytdlp_age_days} days old.",
                          UPDATE_FIX, detail)
    return WatchError(
        "extraction_failed", "yt-dlp could not read this video.",
        "Update yt-dlp first; platforms change often. If it still fails, the video may need a "
        "signed-in session or yt-dlp may not support it yet.", detail)

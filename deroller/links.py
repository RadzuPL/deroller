"""Finding supported short-video links in Discord message text."""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import urlsplit, urlunsplit

# platform -> (pattern matched against "host/path?query", strip query for cache key)
PLATFORMS: dict[str, tuple[re.Pattern[str], bool]] = {
    "tiktok": (
        re.compile(
            r"^(?:(?:www|m)\.)?tiktok\.com/(?:@[\w.-]+/video/\d+|t/\w+)"
            r"|^(?:vm|vt)\.tiktok\.com/\w+",
            re.I,
        ),
        True,
    ),
    "instagram": (
        re.compile(
            r"^(?:(?:www|m)\.)?instagram\.com/(?:[\w.]+/)?(?:reels?|p|tv)/[\w-]+"
            r"|^(?:(?:www|m)\.)?instagram\.com/share/(?:(?:reels?|p)/)?[\w-]+",
            re.I,
        ),
        True,
    ),
    "facebook": (
        re.compile(
            r"^(?:(?:www|m|web)\.)?facebook\.com/"
            r"(?:reel/\d+|share/[rvp]/\w+|watch/?\?(?:.*&)?v=\d+|[\w.-]+/videos/|video\.php\?)"
            r"|^fb\.watch/\w+",
            re.I,
        ),
        False,
    ),
    "youtube": (
        re.compile(r"^(?:(?:www|m)\.)?youtube\.com/shorts/[\w-]{6,}", re.I),
        True,
    ),
    "x": (
        re.compile(r"^(?:(?:www|mobile)\.)?(?:twitter|x)\.com/\w+/status/\d+", re.I),
        True,
    ),
    "reddit": (
        re.compile(
            r"^(?:(?:www|old|new)\.)?reddit\.com/r/\w+/(?:comments|s)/\w+|^v\.redd\.it/\w+",
            re.I,
        ),
        True,
    ),
}

_URL_RE = re.compile(r"https?://[^\s<>|\"'`]+", re.I)
_TRAILING = ".,!?;:)]}*_~"


@dataclass(frozen=True)
class Link:
    url: str
    platform: str
    spoiler: bool
    key: str  # normalized URL used for caching / de-duplication


def _normalize(url: str, strip_query: bool) -> str:
    parts = urlsplit(url)
    host = re.sub(r"^(?:www|m|mobile|web|old|new)\.", "", parts.netloc.lower())
    query = "" if strip_query else parts.query
    return urlunsplit(("https", host, parts.path.rstrip("/"), query, ""))


def find_links(text: str, enabled: tuple[str, ...] | list[str]) -> list[Link]:
    """Return supported links in order of appearance, without duplicates.

    Links wrapped in <...> are skipped: on Discord that means "no preview",
    so the author clearly did not want a video under their message.
    """
    found: list[Link] = []
    seen: set[str] = set()
    for m in _URL_RE.finditer(text):
        url = m.group(0).rstrip(_TRAILING)
        start, end = m.start(), m.start() + len(url)
        if start > 0 and text[start - 1] == "<" and text[end:end + 1] == ">":
            continue
        parts = urlsplit(url)
        target = parts.netloc + parts.path + ("?" + parts.query if parts.query else "")
        for name in enabled:
            spec = PLATFORMS.get(name)
            if spec is None:
                continue
            pattern, strip_query = spec
            if pattern.search(target):
                key = _normalize(url, strip_query)
                if key not in seen:
                    seen.add(key)
                    spoiler = text.count("||", 0, start) % 2 == 1 and "||" in text[end:]
                    found.append(Link(url=url, platform=name, spoiler=spoiler, key=key))
                break
    return found

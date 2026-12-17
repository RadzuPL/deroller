"""Expanding share / short links to the canonical video URL before yt-dlp.

yt-dlp does not understand some share links at all (instagram.com/share/...
is excluded from its Instagram extractor) and handles others only through
the generic extractor. A browser follows them with plain HTTP redirects, so
we do the same and hand yt-dlp the final URL.
"""

from __future__ import annotations

import html
import logging
import re
from urllib.parse import parse_qs, urljoin, urlsplit

import aiohttp

from .links import Link, find_links

log = logging.getLogger(__name__)

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/143.0.0.0 Safari/537.36"
)
MAX_HOPS = 6

# Links that need expanding. TikTok short links are left to yt-dlp, which
# resolves them itself.
_NEEDS_RESOLVE = re.compile(
    r"^https?://(?:www\.|m\.)?instagram\.com/share/"
    r"|^https?://(?:(?:www|m|web)\.)?facebook\.com/share/"
    r"|^https?://fb\.watch/",
    re.I,
)
_META_URL = re.compile(
    r"""<(?:link[^>]+rel=["']canonical["'][^>]+href|meta[^>]+property=["']og:url["'][^>]+content)=["']([^"']+)""",
    re.I,
)


def needs_resolve(url: str) -> bool:
    return bool(_NEEDS_RESOLVE.search(url))


def _from_login_wall(url: str) -> str | None:
    """instagram.com/accounts/login/?next=/reel/ID/ -> https://www.instagram.com/reel/ID/"""
    parts = urlsplit(url)
    if "/login" not in parts.path:
        return None
    nxt = parse_qs(parts.query).get("next", [None])[0]
    if nxt and nxt.startswith("/"):
        return f"{parts.scheme}://{parts.netloc}{nxt}"
    return None


def _canonical(url: str, platforms: tuple[str, ...]) -> Link | None:
    """A Link for `url` if it is a supported, already canonical video URL."""
    if needs_resolve(url):
        return None
    found = find_links(url, platforms)
    return found[0] if found else None


async def resolve(link: Link, platforms: tuple[str, ...], timeout: float = 15) -> Link:
    """Return the link with its URL/key replaced by the canonical target, or unchanged."""
    if not needs_resolve(link.url):
        return link
    url = link.url
    try:
        async with aiohttp.ClientSession(
            headers={"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9"},
            timeout=aiohttp.ClientTimeout(total=timeout),
            trust_env=True,  # honour HTTPS_PROXY like yt-dlp does
        ) as session:
            for _ in range(MAX_HOPS):
                async with session.get(url, allow_redirects=False) as resp:
                    location = resp.headers.get("Location")
                    if resp.status in (301, 302, 303, 307, 308) and location:
                        url = urljoin(url, location)
                        url = _from_login_wall(url) or url
                        if _canonical(url, platforms):
                            break
                        continue
                    if resp.status == 200:
                        body = (await resp.content.read(512 * 1024)).decode(errors="replace")
                        m = _META_URL.search(body)
                        if m:
                            url = urljoin(url, html.unescape(m.group(1)))
                    break
    except (aiohttp.ClientError, TimeoutError) as exc:
        log.info("could not expand %s: %s", link.url, exc)
        return link

    found = _canonical(url, platforms)
    if found is None:
        log.info("expanded %s -> %s (not a known video URL, using original)", link.url, url)
        return link
    log.info("expanded %s -> %s", link.url, found.url)
    return Link(url=found.url, platform=found.platform, spoiler=link.spoiler, key=found.key)

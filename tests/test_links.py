import pytest

from deroller.links import PLATFORMS, find_links

ALL = tuple(PLATFORMS)


@pytest.mark.parametrize(
    "url,platform",
    [
        ("https://www.tiktok.com/@some.user/video/7301234567890123456", "tiktok"),
        ("https://vm.tiktok.com/ZMabc123/", "tiktok"),
        ("https://vt.tiktok.com/ZSabc123/", "tiktok"),
        ("https://www.tiktok.com/t/ZT8abc/", "tiktok"),
        ("https://www.instagram.com/reel/C1a2B3c4D5e/?igsh=abc", "instagram"),
        ("https://instagram.com/reels/C1a2B3c4D5e/", "instagram"),
        ("https://www.instagram.com/p/C1a2B3c4D5e/", "instagram"),
        ("https://www.instagram.com/someone/reel/C1a2B3c4D5e/", "instagram"),
        ("https://www.facebook.com/reel/1234567890123456", "facebook"),
        ("https://www.facebook.com/share/r/1AbCdEf2Gh/", "facebook"),
        ("https://www.facebook.com/share/v/1AbCdEf2Gh/", "facebook"),
        ("https://fb.watch/abcDEF123/", "facebook"),
        ("https://m.facebook.com/watch/?v=1234567890", "facebook"),
        ("https://www.facebook.com/somepage/videos/1234567890/", "facebook"),
        ("https://www.youtube.com/shorts/dQw4w9WgXcQ", "youtube"),
        ("https://x.com/someone/status/1234567890123456789", "x"),
        ("https://twitter.com/someone/status/1234567890123456789?s=20", "x"),
        ("https://www.reddit.com/r/videos/comments/abc123/title/", "reddit"),
        ("https://v.redd.it/abc123xyz", "reddit"),
    ],
)
def test_detects(url, platform):
    links = find_links(f"look at this {url} lol", ALL)
    assert [(l.platform) for l in links] == [platform]


@pytest.mark.parametrize(
    "text",
    [
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        "https://www.instagram.com/someone/",
        "https://www.facebook.com/somepage",
        "https://example.com/reel/123",
        "https://www.tiktok.com/@someone",
        "no links here",
    ],
)
def test_ignores(text):
    assert find_links(text, ALL) == []


def test_disabled_platform_ignored():
    text = "https://x.com/a/status/1 https://www.tiktok.com/@a/video/123"
    assert [l.platform for l in find_links(text, ("tiktok",))] == ["tiktok"]


def test_angle_brackets_mean_no_preview():
    assert find_links("<https://www.tiktok.com/@a/video/123>", ALL) == []


def test_spoiler():
    (link,) = find_links("haha ||https://www.tiktok.com/@a/video/123|| ok", ALL)
    assert link.spoiler
    assert link.url == "https://www.tiktok.com/@a/video/123"
    (link,) = find_links("https://www.tiktok.com/@a/video/123", ALL)
    assert not link.spoiler


def test_trailing_punctuation_and_dedupe():
    text = ("(https://www.instagram.com/reel/ABC/?igsh=1), "
            "https://instagram.com/reel/ABC/?igsh=2!")
    links = find_links(text, ALL)
    assert len(links) == 1
    assert links[0].url == "https://www.instagram.com/reel/ABC/?igsh=1"
    assert links[0].key == "https://instagram.com/reel/ABC"


def test_facebook_keeps_query_in_key():
    (link,) = find_links("https://www.facebook.com/watch/?v=42", ALL)
    assert link.key.endswith("v=42")


@pytest.mark.parametrize(
    "url,platform",
    [
        ("https://www.instagram.com/share/HxfuW27Mv", "instagram"),
        ("https://www.instagram.com/share/reel/BAxyz123", "instagram"),
        ("https://instagram.com/share/p/BAxyz123/", "instagram"),
        ("https://www.facebook.com/share/p/1AbCdEf2Gh/", "facebook"),
    ],
)
def test_detects_share_links(url, platform):
    assert [l.platform for l in find_links(url, ALL)] == [platform]

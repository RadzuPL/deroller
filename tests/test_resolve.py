"""Share-link expansion against a local fake of Instagram/Facebook redirects."""

import asyncio
import re

import pytest
from aiohttp import web

import deroller.resolve as r
from deroller.links import Link, PLATFORMS, find_links

ALL = tuple(PLATFORMS)
REEL = "https://www.instagram.com/reel/DhBavHGBG4x/?igsh=abc"


@pytest.fixture
def server(monkeypatch):
    async def redirect(request):
        raise web.HTTPFound(REEL)

    async def chain(request):
        raise web.HTTPFound("/share/redirect")

    async def login_wall(request):
        raise web.HTTPFound("https://www.instagram.com/accounts/login/?next=%2Freel%2FDhBavHGBG4x%2F")

    async def meta(request):
        return web.Response(
            text=f'<html><head><meta property="og:url" content="{REEL.replace("&", "&amp;")}"></head></html>',
            content_type="text/html",
        )

    async def nothing(request):
        return web.Response(text="<html>nope</html>", content_type="text/html")

    async def main():
        app = web.Application()
        app.add_routes([
            web.get("/share/redirect", redirect),
            web.get("/share/chain", chain),
            web.get("/share/login", login_wall),
            web.get("/share/meta", meta),
            web.get("/share/nothing", nothing),
        ])
        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        return runner, site._server.sockets[0].getsockname()[1]

    loop = asyncio.new_event_loop()
    runner, port = loop.run_until_complete(main())
    monkeypatch.setattr(r, "_NEEDS_RESOLVE", re.compile(
        r"^http://127\.0\.0\.1:\d+/share/|^https?://(?:www\.)?instagram\.com/share/"))
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    yield loop, f"http://127.0.0.1:{port}"
    loop.run_until_complete(runner.cleanup())
    loop.close()


def _resolve(loop, url, spoiler=False):
    link = Link(url=url, platform="instagram", spoiler=spoiler, key=url)
    return loop.run_until_complete(r.resolve(link, ALL))


@pytest.mark.parametrize("path", ["/share/redirect", "/share/chain", "/share/meta"])
def test_expands_to_reel(server, path):
    loop, base = server
    out = _resolve(loop, base + path, spoiler=True)
    assert out.url == REEL
    assert out.key == "https://instagram.com/reel/DhBavHGBG4x"
    assert out.platform == "instagram" and out.spoiler is True


def test_login_wall_next_param(server):
    loop, base = server
    out = _resolve(loop, base + "/share/login")
    assert out.url == "https://www.instagram.com/reel/DhBavHGBG4x/"


def test_unknown_target_keeps_original(server):
    loop, base = server
    out = _resolve(loop, base + "/share/nothing")
    assert out.url == base + "/share/nothing"


def test_unreachable_keeps_original(monkeypatch):
    monkeypatch.setattr(r, "_NEEDS_RESOLVE", re.compile(r"^http://127\.0\.0\.1:1/"))
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    link = Link(url="http://127.0.0.1:1/x", platform="instagram", spoiler=False, key="k")
    assert asyncio.run(r.resolve(link, ALL)) is link


def test_canonical_links_untouched():
    (link,) = find_links(REEL, ALL)
    assert asyncio.run(r.resolve(link, ALL)) is link
    for url in ("https://vm.tiktok.com/ZMabc123/", "https://www.youtube.com/shorts/dQw4w9WgXcQ"):
        assert not r.needs_resolve(url)
    for url in ("https://www.instagram.com/share/HxfuW27Mv", "https://www.facebook.com/share/r/1AbC/",
                "https://fb.watch/abc/"):
        assert r.needs_resolve(url)

"""Media pipeline tests. They need ffmpeg/ffprobe on PATH (present in the image)."""

import asyncio
import functools
import http.server
import shutil
import subprocess
import threading
from pathlib import Path

import pytest

from deroller.config import Config
from deroller.media import Downloader, NoVideo, TooLarge, TooLong, plan_bitrates, probe

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg missing")


def make_video(path: Path, seconds: int, size: str = "1280x720", codec: str = "libx264",
               noise: bool = True) -> Path:
    src = f"testsrc2=size={size}:rate=30" + (",noise=alls=60:allf=t" if noise else "")
    subprocess.run(
        ["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", src,
         "-f", "lavfi", "-i", "sine=frequency=440",
         "-t", str(seconds), "-c:v", codec, "-b:v", "8M", "-c:a", "aac", "-shortest", str(path)],
        check=True,
    )
    return path


def cfg(tmp_path, **kw) -> Config:
    base = dict(token="x", platforms=("tiktok",), work_dir=tmp_path / "work",
                cookies_file=tmp_path / "none.txt", ytdlp_auto_update=False)
    base.update(kw)
    return Config(**base)


def test_plan_bitrates():
    v, a, h = plan_bitrates(20 * 1024 * 1024, 60)
    assert a == 96 and h == 720 and 2400 < v < 2600
    assert plan_bitrates(50 * 1024 * 1024, 60)[2] == 1080
    v, a, h = plan_bitrates(10 * 1024 * 1024, 300)
    assert h == 360 and a == 64
    with pytest.raises(TooLarge):
        plan_bitrates(10 * 1024 * 1024, 3600)


def test_fit_small_h264_untouched(tmp_path):
    src = make_video(tmp_path / "a.mp4", 3, noise=False)
    d = Downloader(cfg(tmp_path))
    out = asyncio.run(d.fit(src, 50 * 1024 * 1024, tmp_path))
    assert out == src


def test_fit_compresses_to_limit(tmp_path):
    src = make_video(tmp_path / "big.mp4", 20)
    assert src.stat().st_size > 6 * 1024 * 1024
    limit = 3 * 1024 * 1024
    d = Downloader(cfg(tmp_path))
    out = asyncio.run(d.fit(src, limit, tmp_path))
    assert out.stat().st_size <= limit
    info = asyncio.run(probe(out))
    assert info.vcodec == "h264" and info.acodec == "aac"


def test_fit_reencodes_hevc(tmp_path):
    src = make_video(tmp_path / "hevc.mp4", 3, codec="libx265", noise=False)
    d = Downloader(cfg(tmp_path))
    out = asyncio.run(d.fit(src, 50 * 1024 * 1024, tmp_path))
    assert asyncio.run(probe(out)).vcodec == "h264"


@pytest.fixture
def http_dir(tmp_path):
    root = tmp_path / "www"
    root.mkdir()
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(root))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield root, f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


def test_full_download_with_ytdlp(tmp_path, http_dir):
    root, base = http_dir
    make_video(root / "clip.mp4", 12)
    d = Downloader(cfg(tmp_path))
    limit = 2 * 1024 * 1024
    out = asyncio.run(d.fetch(f"{base}/clip.mp4", "k1", limit))
    assert out.exists() and out.stat().st_size <= limit
    # second call is served from cache
    again = asyncio.run(d.fetch(f"{base}/clip.mp4", "k1", limit))
    assert again == out


def test_too_long(tmp_path, monkeypatch):
    # Direct files carry no duration for yt-dlp, so simulate a platform response.
    import deroller.media as m

    async def fake_run(cmd, timeout):
        assert "!is_live & duration <=? 2" in cmd
        return 0, "[download] Clip does not pass filter (duration <=? 2), skipping ..", ""

    monkeypatch.setattr(m, "_run", fake_run)
    d = Downloader(cfg(tmp_path, max_duration=2))
    with pytest.raises(TooLong):
        asyncio.run(d.fetch("https://www.tiktok.com/@a/video/1", "k2", 50 * 1024 * 1024))


def test_no_video(tmp_path, http_dir):
    root, base = http_dir
    (root / "page.html").write_text("<html><body>just text</body></html>")
    d = Downloader(cfg(tmp_path))
    with pytest.raises(NoVideo):
        asyncio.run(d.fetch(f"{base}/page.html", "k3", 50 * 1024 * 1024))

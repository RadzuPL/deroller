"""Downloading with yt-dlp and fitting the result into Discord's upload limit."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import re
import shlex
import shutil
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger(__name__)

H264_LIKE = {"h264"}


class MediaError(Exception):
    """Base error. `silent` errors only remove the hourglass, no ❌."""

    silent = False


class NoVideo(MediaError):
    silent = True


class TooLong(MediaError):
    pass


class TooLarge(MediaError):
    pass


class DownloadFailed(MediaError):
    pass


_NO_VIDEO_RE = re.compile(
    r"no video|not contain (?:a |any )?video|no media|unsupported url|"
    r"there is no video|only images|requested format is not available",
    re.I,
)


@dataclass
class Probe:
    duration: float
    vcodec: str | None
    acodec: str | None
    size: int


async def _run(cmd: list[str], timeout: float) -> tuple[int, str, str]:
    log.debug("run: %s", shlex.join(cmd))
    proc = await asyncio.create_subprocess_exec(
        *cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
    )
    try:
        out, err = await asyncio.wait_for(proc.communicate(), timeout)
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        raise DownloadFailed(f"timeout after {timeout:.0f}s: {cmd[0]}")
    return proc.returncode or 0, out.decode(errors="replace"), err.decode(errors="replace")


async def probe(path: Path) -> Probe:
    rc, out, err = await _run(
        ["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)],
        60,
    )
    if rc != 0:
        raise DownloadFailed(f"ffprobe failed: {err.strip()[-300:]}")
    data = json.loads(out or "{}")
    v = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"
              and not s.get("disposition", {}).get("attached_pic")), None)
    a = next((s for s in data.get("streams", []) if s.get("codec_type") == "audio"), None)
    duration = float(data.get("format", {}).get("duration") or (v or {}).get("duration") or 0)
    return Probe(
        duration=duration,
        vcodec=v.get("codec_name") if v else None,
        acodec=a.get("codec_name") if a else None,
        size=path.stat().st_size,
    )


def plan_bitrates(limit_bytes: int, duration: float, factor: float = 1.0) -> tuple[int, int, int]:
    """Return (video_kbps, audio_kbps, max_height) to fit `limit_bytes`.

    Raises TooLarge when the result would be unwatchable.
    """
    if duration <= 0:
        raise TooLarge("unknown duration, cannot compute bitrate")
    target_bits = limit_bytes * 0.92 * factor * 8  # headroom for container overhead
    total_kbps = target_bits / duration / 1000
    audio = 96 if total_kbps > 700 else 64 if total_kbps > 250 else 32
    video = int(total_kbps - audio)
    if video < 100:
        raise TooLarge(f"would need {video} kbps video for {duration:.0f}s")
    if video >= 2500:
        height = 1080
    elif video >= 1200:
        height = 720
    elif video >= 500:
        height = 480
    else:
        height = 360
    return video, audio, height


class Downloader:
    def __init__(self, cfg) -> None:
        self.cfg = cfg
        self.cache_dir = cfg.work_dir / "cache"
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._key_locks: dict[str, tuple[asyncio.Lock, int]] = {}

    # ---------- cache ----------
    def _cache_path(self, key: str) -> Path:
        return self.cache_dir / (hashlib.sha1(key.encode()).hexdigest()[:20] + ".mp4")

    def purge_cache(self) -> None:
        now = time.time()
        for f in self.cache_dir.glob("*"):
            try:
                if now - f.stat().st_mtime > self.cfg.cache_ttl:
                    f.unlink()
            except FileNotFoundError:
                pass

    # ---------- public ----------
    async def fetch(self, url: str, key: str, limit_bytes: int) -> Path:
        """Return a path to an mp4 no bigger than `limit_bytes` (caller must not delete it)."""
        # Same link posted twice at once -> second request waits and hits the cache.
        lock, users = self._key_locks.get(key, (asyncio.Lock(), 0))
        self._key_locks[key] = (lock, users + 1)
        try:
            async with lock:
                cached = self._cache_path(key)
                if cached.exists() and cached.stat().st_size <= limit_bytes and \
                        time.time() - cached.stat().st_mtime < self.cfg.cache_ttl:
                    log.info("cache hit %s", key)
                    return cached
                with tempfile.TemporaryDirectory(dir=self.cfg.work_dir) as tmp:
                    src = await self._download(url, Path(tmp))
                    final = await self.fit(src, limit_bytes, Path(tmp))
                    shutil.move(str(final), cached)
                    os.utime(cached)
                    return cached
        finally:
            lock, users = self._key_locks[key]
            if users <= 1:
                del self._key_locks[key]
            else:
                self._key_locks[key] = (lock, users - 1)

    def ytdlp_cmd(self, url: str, tmp: Path) -> list[str]:
        cfg = self.cfg
        cmd = [
            sys.executable, "-m", "yt_dlp",
            "--ignore-config", "--no-playlist", "--no-progress", "--no-mtime",
            "--restrict-filenames", "--newline",
            "--socket-timeout", "20", "--retries", "3",
            "-P", str(tmp), "-o", "video.%(ext)s",
            "-f", "bv*+ba/b",
            "-S", "vcodec:h264,res:1080,acodec:aac,ext:mp4:m4a",
            "--merge-output-format", "mp4",
        ]
        if cfg.max_duration > 0:
            cmd += ["--match-filter", f"!is_live & duration <=? {cfg.max_duration}"]
        if cfg.cookies_file and cfg.cookies_file.is_file():
            # Work on a copy: yt-dlp writes cookies back and /config may be read-only.
            jar = tmp / "cookies.txt"
            shutil.copyfile(cfg.cookies_file, jar)
            cmd += ["--cookies", str(jar)]
        if cfg.ytdlp_extra_args.strip():
            cmd += shlex.split(cfg.ytdlp_extra_args)
        cmd += ["--", url]
        return cmd

    async def _download(self, url: str, tmp: Path) -> Path:
        rc, out, err = await _run(self.ytdlp_cmd(url, tmp), self.cfg.download_timeout)
        files = [p for p in tmp.glob("video.*") if p.suffix not in {".part", ".ytdl", ".txt"}]
        if rc == 0 and files:
            return max(files, key=lambda p: p.stat().st_size)
        text = out + "\n" + err
        if "does not pass filter" in text:
            raise TooLong(f"longer than {self.cfg.max_duration}s or live")
        if _NO_VIDEO_RE.search(text):
            raise NoVideo(_last_error(text))
        raise DownloadFailed(_last_error(text) or f"yt-dlp exit code {rc}")

    async def fit(self, src: Path, limit_bytes: int, tmp: Path) -> Path:
        info = await probe(src)
        if info.vcodec is None:
            raise NoVideo("downloaded file has no video stream")
        compatible = info.vcodec in H264_LIKE and src.suffix == ".mp4"
        if info.size <= limit_bytes and compatible:
            return src
        if info.size <= limit_bytes:
            # Fits, but codec (HEVC/VP9/AV1) does not play everywhere -> quality re-encode.
            out = tmp / "reencoded.mp4"
            await self._ffmpeg(src, out, ["-crf", "23"], audio_kbps=128, height=1080)
            if out.stat().st_size <= limit_bytes:
                return out
        for factor in (1.0, 0.8, 0.6):
            video, audio, height = plan_bitrates(limit_bytes, info.duration, factor)
            out = tmp / f"fit-{int(factor * 100)}.mp4"
            log.info("compressing %.1f MB -> %d kbps video, %dp (limit %.1f MB)",
                     info.size / 1e6, video, height, limit_bytes / 1e6)
            await self._ffmpeg(
                src, out,
                ["-b:v", f"{video}k", "-maxrate", f"{int(video * 1.25)}k", "-bufsize", f"{video * 2}k"],
                audio_kbps=audio, height=height,
            )
            if out.stat().st_size <= limit_bytes:
                return out
        raise TooLarge("could not compress below the limit")

    async def _ffmpeg(self, src: Path, dst: Path, vargs: list[str], audio_kbps: int, height: int) -> None:
        cmd = [
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(src),
            "-map", "0:v:0", "-map", "0:a:0?",
            "-vf", f"scale=-2:'min(ih,{height})',format=yuv420p",
            "-c:v", "libx264", "-preset", "veryfast", "-profile:v", "high", *vargs,
            "-c:a", "aac", "-b:a", f"{audio_kbps}k", "-ac", "2",
            "-movflags", "+faststart", str(dst),
        ]
        rc, _, err = await _run(cmd, max(120, self.cfg.download_timeout * 2))
        if rc != 0 or not dst.exists():
            raise DownloadFailed(f"ffmpeg failed: {err.strip()[-300:]}")


def _last_error(text: str) -> str:
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    errors = [ln for ln in lines if ln.startswith("ERROR")]
    return (errors or lines or [""])[-1][:300]

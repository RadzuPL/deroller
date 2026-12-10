"""Keeping yt-dlp fresh inside the running container.

yt-dlp runs as a subprocess (`python -m yt_dlp`), so a freshly installed
version is picked up by the very next download without restarting the bot.
"""

from __future__ import annotations

import asyncio
import logging
import sys

log = logging.getLogger(__name__)

SPEC = "yt-dlp[default,curl-cffi]"


async def ytdlp_version() -> str:
    proc = await asyncio.create_subprocess_exec(
        sys.executable, "-m", "yt_dlp", "--version",
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
    )
    out, _ = await proc.communicate()
    return out.decode().strip() or "unknown"


async def update_ytdlp(channel: str = "stable", timeout: float = 180) -> bool:
    """pip-upgrade yt-dlp in the container's venv. Returns True when the version changed."""
    before = await ytdlp_version()
    cmd = [
        sys.executable, "-m", "pip", "install", "--no-cache-dir", "--disable-pip-version-check",
        "--quiet", "--upgrade", SPEC,
    ]
    if channel == "nightly":
        cmd.insert(-1, "--pre")
    proc = await asyncio.create_subprocess_exec(
        *cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
    )
    try:
        _, err = await asyncio.wait_for(proc.communicate(), timeout)
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        log.warning("yt-dlp update timed out, keeping %s", before)
        return False
    if proc.returncode != 0:
        log.warning("yt-dlp update failed (keeping %s): %s", before, err.decode()[-400:].strip())
        return False
    after = await ytdlp_version()
    if after != before:
        log.info("yt-dlp updated %s -> %s", before, after)
        return True
    log.info("yt-dlp is up to date (%s)", after)
    return False

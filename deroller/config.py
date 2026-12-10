"""Configuration read from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

MIB = 1024 * 1024


def _bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on", "y"}


def _int(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip()
    return int(raw) if raw else default


def _float(name: str, default: float) -> float:
    raw = os.environ.get(name, "").strip()
    return float(raw) if raw else default


def _ids(name: str) -> frozenset[int]:
    raw = os.environ.get(name, "")
    return frozenset(int(p) for p in raw.replace(";", ",").split(",") if p.strip())


def _list(name: str, default: str) -> tuple[str, ...]:
    raw = os.environ.get(name, default)
    return tuple(p.strip().lower() for p in raw.split(",") if p.strip())


@dataclass(frozen=True)
class Config:
    token: str
    platforms: tuple[str, ...]
    max_concurrent: int = 2
    max_links_per_message: int = 3
    max_duration: int = 600
    download_timeout: int = 300
    upload_limit_mb: float = 20.0
    suppress_embeds: bool = False
    process_dms: bool = True
    allowed_guilds: frozenset[int] = field(default_factory=frozenset)
    ignored_channels: frozenset[int] = field(default_factory=frozenset)
    cookies_file: Path = Path("/config/cookies.txt")
    work_dir: Path = Path("/tmp/deroller")
    cache_ttl: int = 3600
    ytdlp_auto_update: bool = True
    ytdlp_update_interval_h: float = 12.0
    ytdlp_channel: str = "nightly"
    ytdlp_extra_args: str = ""
    log_level: str = "INFO"

    @property
    def upload_limit_bytes(self) -> int:
        return int(self.upload_limit_mb * MIB)

    @classmethod
    def from_env(cls) -> "Config":
        token = os.environ.get("DISCORD_TOKEN", "").strip()
        if not token:
            raise SystemExit("DISCORD_TOKEN is not set")
        return cls(
            token=token,
            platforms=_list("PLATFORMS", "tiktok,instagram,facebook,youtube"),
            max_concurrent=max(1, _int("MAX_CONCURRENT_DOWNLOADS", 2)),
            max_links_per_message=max(1, _int("MAX_LINKS_PER_MESSAGE", 3)),
            max_duration=_int("MAX_DURATION", 600),
            download_timeout=_int("DOWNLOAD_TIMEOUT", 300),
            upload_limit_mb=_float("UPLOAD_LIMIT_MB", 20.0),
            suppress_embeds=_bool("SUPPRESS_EMBEDS", False),
            process_dms=_bool("PROCESS_DMS", True),
            allowed_guilds=_ids("ALLOWED_GUILDS"),
            ignored_channels=_ids("IGNORED_CHANNELS"),
            cookies_file=Path(os.environ.get("COOKIES_FILE", "/config/cookies.txt")),
            work_dir=Path(os.environ.get("WORK_DIR", "/tmp/deroller")),
            cache_ttl=_int("CACHE_TTL", 3600),
            ytdlp_auto_update=_bool("YTDLP_AUTO_UPDATE", True),
            ytdlp_update_interval_h=_float("YTDLP_UPDATE_INTERVAL_HOURS", 12.0),
            ytdlp_channel=os.environ.get("YTDLP_CHANNEL", "nightly").strip().lower() or "nightly",
            ytdlp_extra_args=os.environ.get("YTDLP_EXTRA_ARGS", ""),
            log_level=os.environ.get("LOG_LEVEL", "INFO").upper(),
        )

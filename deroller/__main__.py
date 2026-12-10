from __future__ import annotations

import asyncio
import logging
import sys

import discord

from .bot import Deroller
from .config import Config
from .updater import update_ytdlp


def main() -> int:
    cfg = Config.from_env()
    logging.basicConfig(
        level=getattr(logging, cfg.log_level, logging.INFO),
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
        stream=sys.stdout,
    )
    logging.getLogger("discord").setLevel(max(logging.INFO, logging.getLogger().level))
    log = logging.getLogger("deroller")
    cfg.work_dir.mkdir(parents=True, exist_ok=True)

    if cfg.ytdlp_auto_update:
        log.info("checking for yt-dlp updates (%s)...", cfg.ytdlp_channel)
        asyncio.run(update_ytdlp(cfg.ytdlp_channel))

    log.info("platforms: %s", ", ".join(cfg.platforms))
    client = Deroller(cfg)
    try:
        client.run(cfg.token, log_handler=None)
    except discord.LoginFailure:
        log.error("Discord rejected the token. Check DISCORD_TOKEN.")
        return 2
    except discord.PrivilegedIntentsRequired:
        log.error(
            "Message Content Intent is disabled. Enable it in the Discord Developer Portal: "
            "Applications -> your bot -> Bot -> Privileged Gateway Intents -> Message Content Intent."
        )
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""The Discord side: watch messages, react, reply with the video."""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import logging
import time

import discord

from .config import MIB, Config
from .links import Link, find_links
from .media import Downloader, MediaError
from .resolve import resolve
from .updater import update_ytdlp, ytdlp_version

log = logging.getLogger(__name__)

EMOJI_WORKING = "⏳"
EMOJI_ERROR = "❌"
FALLBACK_LIMIT = 10 * MIB  # oldest known free-tier limit, used after a 413

discord.VoiceClient.warn_nacl = False  # no voice here, silence the warnings
discord.VoiceClient.warn_dave = False


class Gate:
    """Download slots. The updater takes all of them so pip never swaps yt-dlp mid-download."""

    def __init__(self, slots: int) -> None:
        self.slots = slots
        self.sem = asyncio.Semaphore(slots)

    @contextlib.asynccontextmanager
    async def download(self):
        async with self.sem:
            yield

    @contextlib.asynccontextmanager
    async def exclusive(self):
        for _ in range(self.slots):
            await self.sem.acquire()
        try:
            yield
        finally:
            for _ in range(self.slots):
                self.sem.release()


class Deroller(discord.Client):
    def __init__(self, cfg: Config) -> None:
        intents = discord.Intents.none()
        intents.guilds = True
        intents.guild_messages = True
        intents.dm_messages = True
        intents.message_content = True
        super().__init__(
            intents=intents,
            max_messages=None,
            member_cache_flags=discord.MemberCacheFlags.none(),
            chunk_guilds_at_startup=False,
            allowed_mentions=discord.AllowedMentions.none(),
        )
        self.cfg = cfg
        self.downloader = Downloader(cfg)
        self.gate = Gate(cfg.max_concurrent)
        # Per-guild limit learned from a 413 response (Discord said no to our guess).
        self.learned_limit: dict[int | None, int] = {}
        self._tasks: set[asyncio.Task] = set()
        self.heartbeat_file = cfg.work_dir / "heartbeat"

    # ------------------------------------------------------------------ lifecycle
    async def setup_hook(self) -> None:
        # Note: no app commands are registered or synced on purpose. The token is
        # shared with another bot and syncing would wipe that bot's slash commands.
        self._spawn(self._heartbeat_loop())
        self._spawn(self._housekeeping_loop())
        if self.cfg.ytdlp_auto_update and self.cfg.ytdlp_update_interval_h > 0:
            self._spawn(self._update_loop())

    async def on_ready(self) -> None:
        log.info(
            "logged in as %s (%s), %d servers, yt-dlp %s",
            self.user, self.user.id if self.user else "?", len(self.guilds), await ytdlp_version(),
        )

    def _spawn(self, coro) -> None:
        task = asyncio.create_task(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _heartbeat_loop(self) -> None:
        while True:
            if self.is_ready() and not self.is_closed():
                self.heartbeat_file.write_text(str(int(time.time())))
            await asyncio.sleep(30)

    async def _housekeeping_loop(self) -> None:
        while True:
            await asyncio.sleep(600)
            self.downloader.purge_cache()

    async def _update_loop(self) -> None:
        interval = self.cfg.ytdlp_update_interval_h * 3600
        while True:
            await asyncio.sleep(interval)
            async with self.gate.exclusive():
                await update_ytdlp(self.cfg.ytdlp_channel)

    # ------------------------------------------------------------------ filtering
    def _wanted(self, message: discord.Message) -> bool:
        if message.author.bot or message.webhook_id is not None:
            return False
        if self.user and message.author.id == self.user.id:
            return False
        if message.guild is None:
            return self.cfg.process_dms
        if self.cfg.allowed_guilds and message.guild.id not in self.cfg.allowed_guilds:
            return False
        ignored = self.cfg.ignored_channels
        if ignored:
            channel = message.channel
            parent_id = getattr(channel, "parent_id", None)
            category_id = getattr(channel, "category_id", None)
            if {channel.id, parent_id, category_id} & ignored:
                return False
        return True

    def limit_for(self, message: discord.Message) -> int:
        guild = message.guild
        limit = self.cfg.upload_limit_bytes
        if guild is not None:
            limit = max(limit, guild.filesize_limit)
        key = guild.id if guild else None
        return min(limit, self.learned_limit.get(key, limit))

    # ------------------------------------------------------------------ handling
    async def on_message(self, message: discord.Message) -> None:
        if not message.content or not self._wanted(message):
            return
        links = find_links(message.content, self.cfg.platforms)[: self.cfg.max_links_per_message]
        for link in links:
            self._spawn(self.handle(message, link))

    async def handle(self, message: discord.Message, link: Link) -> None:
        where = f"{message.guild.name if message.guild else 'DM'}#{getattr(message.channel, 'name', '?')}"
        log.info("%s: %s link from %s: %s", where, link.platform, message.author, link.url)
        await self._react(message, EMOJI_WORKING)
        failed = False
        try:
            await self._deliver(message, link)
            if self.cfg.suppress_embeds and message.guild is not None:
                try:
                    await message.edit(suppress=True)
                except discord.Forbidden:
                    log.warning("%s: cannot hide the original preview, the bot needs Manage Messages here", where)
                except discord.HTTPException as exc:
                    log.warning("%s: hiding the original preview failed: %s", where, exc)
        except MediaError as exc:
            failed = not exc.silent
            log.log(logging.INFO if exc.silent else logging.WARNING,
                     "%s: %s %s: %s", where, type(exc).__name__, link.url, exc)
        except discord.Forbidden as exc:
            log.warning("%s: no permission to reply (%s)", where, exc.text)
        except Exception:  # noqa: BLE001 - never let one link kill the bot
            failed = True
            log.exception("%s: unexpected error for %s", where, link.url)
        finally:
            await self._unreact(message, EMOJI_WORKING)
            if failed:
                await self._react(message, EMOJI_ERROR)

    async def _deliver(self, message: discord.Message, link: Link) -> None:
        limit = self.limit_for(message)
        link = await resolve(link, self.cfg.platforms)
        async with self.gate.download():
            path = await self.downloader.fetch(link.url, link.key, limit)
        try:
            await self._reply(message, link, path)
        except discord.HTTPException as exc:
            if exc.status != 413 or limit <= FALLBACK_LIMIT:
                raise
            # Our guess of the upload limit was too optimistic for this place.
            log.warning("upload of %.1f MB rejected (413), retrying at 10 MB", path.stat().st_size / 1e6)
            self.learned_limit[message.guild.id if message.guild else None] = FALLBACK_LIMIT
            async with self.gate.download():
                path = await self.downloader.fetch(link.url, link.key, FALLBACK_LIMIT)
            await self._reply(message, link, path)

    async def _reply(self, message: discord.Message, link: Link, path) -> None:
        name = f"{link.platform}_{hashlib.sha1(link.key.encode()).hexdigest()[:8]}.mp4"
        await message.reply(
            file=discord.File(path, filename=name, spoiler=link.spoiler),
            mention_author=False,
            silent=True,
        )

    async def _react(self, message: discord.Message, emoji: str) -> None:
        with contextlib.suppress(discord.HTTPException):
            await message.add_reaction(emoji)

    async def _unreact(self, message: discord.Message, emoji: str) -> None:
        if self.user is None:
            return
        with contextlib.suppress(discord.HTTPException):
            await message.remove_reaction(emoji, self.user)

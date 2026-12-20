"""Message handling with Discord objects mocked out."""

import asyncio
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from deroller.bot import EMOJI_ERROR, EMOJI_WORKING, Deroller
from deroller.config import Config
from deroller.links import find_links
from deroller.media import DownloadFailed, NoVideo


def make_bot(tmp_path, **kw):
    base = dict(token="x", platforms=("tiktok", "instagram"), work_dir=tmp_path,
                cookies_file=tmp_path / "none", ytdlp_auto_update=False)
    base.update(kw)
    bot = Deroller(Config(**base))
    bot._connection.user = SimpleNamespace(id=1, name="me")  # what self.user reads
    return bot


def make_message(content, guild_id=10, tier=0, channel_id=20, author_bot=False):
    guild = SimpleNamespace(id=guild_id, name="g", filesize_limit=10 * 1024 * 1024, premium_tier=tier)
    msg = MagicMock()
    msg.content = content
    msg.guild = guild
    msg.webhook_id = None
    msg.author = SimpleNamespace(id=99, bot=author_bot, __str__=lambda s: "user")
    msg.channel = SimpleNamespace(id=channel_id, name="general", parent_id=None, category_id=None)
    msg.add_reaction = AsyncMock()
    msg.remove_reaction = AsyncMock()
    msg.reply = AsyncMock()
    msg.edit = AsyncMock()
    return msg


def run(coro):
    return asyncio.run(coro)


def test_success_flow(tmp_path):
    bot = make_bot(tmp_path)
    video = tmp_path / "v.mp4"
    video.write_bytes(b"0" * 100)
    bot.downloader.fetch = AsyncMock(return_value=video)
    msg = make_message("||https://www.tiktok.com/@a/video/1||")
    (link,) = find_links(msg.content, bot.cfg.platforms)
    run(bot.handle(msg, link))
    msg.add_reaction.assert_awaited_once_with(EMOJI_WORKING)
    msg.remove_reaction.assert_awaited_once()
    assert msg.remove_reaction.await_args.args[0] == EMOJI_WORKING
    kwargs = msg.reply.await_args.kwargs
    assert kwargs["mention_author"] is False and kwargs["silent"] is True
    assert kwargs["file"].spoiler is True
    # default free limit is raised to 20 MB even though discord.py says 10
    assert bot.downloader.fetch.await_args.args[2] == 20 * 1024 * 1024
    msg.edit.assert_not_awaited()


def test_error_adds_cross(tmp_path):
    bot = make_bot(tmp_path)
    bot.downloader.fetch = AsyncMock(side_effect=DownloadFailed("boom"))
    msg = make_message("https://www.tiktok.com/@a/video/1")
    run(bot.handle(msg, find_links(msg.content, bot.cfg.platforms)[0]))
    emojis = [c.args[0] for c in msg.add_reaction.await_args_list]
    assert emojis == [EMOJI_WORKING, EMOJI_ERROR]
    msg.reply.assert_not_awaited()


def test_no_video_is_silent(tmp_path):
    bot = make_bot(tmp_path)
    bot.downloader.fetch = AsyncMock(side_effect=NoVideo("image post"))
    msg = make_message("https://www.instagram.com/p/ABC/")
    run(bot.handle(msg, find_links(msg.content, bot.cfg.platforms)[0]))
    assert [c.args[0] for c in msg.add_reaction.await_args_list] == [EMOJI_WORKING]


def test_413_falls_back_to_10mb(tmp_path):
    bot = make_bot(tmp_path)
    video = tmp_path / "v.mp4"
    video.write_bytes(b"0" * 100)
    bot.downloader.fetch = AsyncMock(return_value=video)
    msg = make_message("https://www.tiktok.com/@a/video/1")
    resp = SimpleNamespace(status=413, reason="Payload Too Large")
    msg.reply = AsyncMock(side_effect=[discord.HTTPException(resp, "too large"), None])
    run(bot.handle(msg, find_links(msg.content, bot.cfg.platforms)[0]))
    limits = [c.args[2] for c in bot.downloader.fetch.await_args_list]
    assert limits == [20 * 1024 * 1024, 10 * 1024 * 1024]
    assert msg.reply.await_count == 2
    assert bot.limit_for(msg) == 10 * 1024 * 1024  # remembered for this server
    assert EMOJI_ERROR not in [c.args[0] for c in msg.add_reaction.await_args_list]


def test_suppress_embeds(tmp_path):
    bot = make_bot(tmp_path, suppress_embeds=True)
    video = tmp_path / "v.mp4"
    video.write_bytes(b"0")
    bot.downloader.fetch = AsyncMock(return_value=video)
    msg = make_message("https://www.tiktok.com/@a/video/1")
    run(bot.handle(msg, find_links(msg.content, bot.cfg.platforms)[0]))
    msg.edit.assert_awaited_once_with(suppress=True)


@pytest.mark.parametrize(
    "kw,msg_kw,expected",
    [
        ({}, {}, True),
        ({}, {"author_bot": True}, False),
        ({"allowed_guilds": frozenset({11})}, {}, False),
        ({"allowed_guilds": frozenset({10})}, {}, True),
        ({"ignored_channels": frozenset({20})}, {}, False),
    ],
)
def test_wanted(tmp_path, kw, msg_kw, expected):
    bot = make_bot(tmp_path, **kw)
    assert bot._wanted(make_message("x", **msg_kw)) is expected


def test_own_messages_ignored(tmp_path):
    bot = make_bot(tmp_path)
    msg = make_message("x")
    msg.author = SimpleNamespace(id=1, bot=False)
    assert bot._wanted(msg) is False


def test_boosted_guild_uses_its_limit(tmp_path):
    bot = make_bot(tmp_path)
    msg = make_message("x", tier=3)
    msg.guild.filesize_limit = 100 * 1024 * 1024
    assert bot.limit_for(msg) == 100 * 1024 * 1024


def test_suppress_without_permission_still_delivers(tmp_path, caplog):
    bot = make_bot(tmp_path, suppress_embeds=True)
    video = tmp_path / "v.mp4"
    video.write_bytes(b"0")
    bot.downloader.fetch = AsyncMock(return_value=video)
    msg = make_message("https://www.tiktok.com/@a/video/1")
    resp = SimpleNamespace(status=403, reason="Forbidden")
    msg.edit = AsyncMock(side_effect=discord.Forbidden(resp, "Missing Permissions"))
    with caplog.at_level("WARNING"):
        run(bot.handle(msg, find_links(msg.content, bot.cfg.platforms)[0]))
    msg.reply.assert_awaited_once()
    assert "Manage Messages" in caplog.text
    assert EMOJI_ERROR not in [c.args[0] for c in msg.add_reaction.await_args_list]

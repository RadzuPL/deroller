# deroller

[🇵🇱 Polski](README.pl.md) · 🇬🇧 English

A Discord bot that reads messages in every channel it can see. When it spots a TikTok, Instagram, Facebook or YouTube Shorts link, it downloads the video with [yt-dlp](https://github.com/yt-dlp/yt-dlp) and replies to the message with the file, so the video plays right inside Discord with no login and no app.

![icon](unraid/icon.png)

## Behaviour

| Situation | What the bot does |
|---|---|
| Video link | adds ⏳, downloads, replies with the file (silent, no ping), removes ⏳ |
| Download failed, video too long, cannot fit the size limit | removes ⏳ and adds ❌ (the reason is in the container log) |
| Post without a video (e.g. an Instagram photo, a text-only tweet) | removes ⏳ and does nothing else |
| Share link (`instagram.com/share/…`, `facebook.com/share/…`, `fb.watch`) | the bot first follows the redirect to the actual reel, then downloads it |
| Link inside a spoiler `\|\|link\|\|` | the video is sent as a spoiler too |
| Link in angle brackets `<link>` | ignored: the author deliberately disabled the preview |
| Messages from bots and webhooks | ignored |
| Same link again within an hour | served from cache, no re-download |

The upload limit depends on the server. The bot assumes 20 MB on non-boosted servers and uses the server's own limit on boost level 2 or 3 (50 or 100 MB). Bigger videos are compressed with ffmpeg to the target size (H.264 + AAC, with lower resolution if needed). If Discord still rejects the file as too large, the bot compresses it to 10 MB, retries and remembers that limit for the server. HEVC/VP9/AV1 videos are re-encoded to H.264 because they don't play on some devices.

Downloads go through a queue (2 at a time by default), and the bot takes at most 3 links from a single message.

## Sharing a token with another bot

Deroller can run on the token of a bot that is already on your server, so you don't end up with yet another bot in the member list. Discord allows several gateway connections with the same token, and each one receives all events. To stay out of the other program's way, deroller:

- **never registers or syncs slash commands**, because syncing would wipe the other bot's commands,
- does not set a status or activity,
- ignores messages sent by its own account, which includes the other program on that account.

Keep in mind: **do not press "Reset Token"** in the Developer Portal, because that invalidates the token for the other bot as well. If the other bot also reacts to video links, both will answer, so turn it off in one of them. API rate limits are shared per token, which doesn't matter at normal traffic.

## Discord Developer Portal settings

1. Open <https://discord.com/developers/applications> and pick the bot's application.
2. **General Information:** copy the **Application ID** for the invite link.
3. **Bot → Privileged Gateway Intents:**
   - **Message Content Intent: ON** (required: without it the bot can't read messages or find links),
   - Presence Intent: not needed,
   - Server Members Intent: not needed.

   Click **Save Changes**. If the bot is in 100 or more servers, Message Content Intent needs verification by Discord.
4. **Bot → Token:** use the existing token. Only generate a new one if you're creating a separate bot.

Gateway intents used: `GUILDS`, `GUILD_MESSAGES`, `DIRECT_MESSAGES`, `MESSAGE_CONTENT`.

## Permissions and invite link

| Permission | Why |
|---|---|
| View Channels | see the channels |
| Read Message History | reply to messages |
| Send Messages | send the reply |
| Send Messages in Threads | work in threads and forum posts |
| Attach Files | attach the video |
| Add Reactions | ⏳ and ❌ |
| Manage Messages *(optional)* | only with `SUPPRESS_EMBEDS=true`: removes the preview from the original message |

Basic link (replace `APPLICATION_ID`):

```
https://discord.com/oauth2/authorize?client_id=APPLICATION_ID&scope=bot&permissions=274878008384
```

With Manage Messages (for `SUPPRESS_EMBEDS=true`):

```
https://discord.com/oauth2/authorize?client_id=APPLICATION_ID&scope=bot&permissions=274878016576
```

If the bot is already on the server, open the link again and pick that server to add the missing permissions to the bot's role. If they don't update, grant them to the bot's role by hand in the server settings. The bot works wherever it has these permissions. To keep it quiet in a channel, deny it "View Channel" there or add the channel to `IGNORED_CHANNELS`.

## Install on Unraid

In the Unraid terminal (or over SSH), download the template:

```bash
wget -O /boot/config/plugins/dockerMan/templates-user/my-deroller.xml \
  https://raw.githubusercontent.com/RadzuPL/deroller/main/unraid/deroller.xml
```

Then go to **Docker → Add Container**, pick **deroller** under **Template**, paste the token into **Discord bot token** and click **Apply**. Check the container log. A good start looks like this:

```
INFO    deroller.updater: yt-dlp updated 2026.12.06 -> 2026.12.09.232724
INFO    deroller: platforms: tiktok, instagram, facebook
INFO    deroller.bot: logged in as MyBot#1234 (123...), 3 servers, yt-dlp 2026.12.09.232724
```

Image: `ghcr.io/radzupl/deroller:latest` (linux/amd64).

## docker run / compose

```bash
docker run -d --name deroller --init --restart unless-stopped \
  -e DISCORD_TOKEN=xxx \
  -v /mnt/user/appdata/deroller:/config:ro \
  ghcr.io/radzupl/deroller:latest
```

```yaml
services:
  deroller:
    image: ghcr.io/radzupl/deroller:latest
    init: true
    restart: unless-stopped
    environment:
      DISCORD_TOKEN: xxx
    volumes:
      - /mnt/user/appdata/deroller:/config:ro
```

## Configuration

| Variable | Default | Description |
|---|---|---|
| `DISCORD_TOKEN` | *(required)* | bot token |
| `PLATFORMS` | `tiktok,instagram,facebook` | available: `tiktok`, `instagram`, `facebook`, `youtube` (Shorts, off by default because Discord already embeds them as a playable video), `x`, `reddit` |
| `SUPPRESS_EMBEDS` | `false` | `true` removes the original message's preview after posting the video (needs Manage Messages) |
| `UPLOAD_LIMIT_MB` | `20` | assumed limit on non-boosted servers |
| `MAX_DURATION` | `600` | max video length in seconds, `0` means no limit |
| `MAX_CONCURRENT_DOWNLOADS` | `2` | parallel downloads and compressions |
| `MAX_LINKS_PER_MESSAGE` | `3` | links handled per message |
| `DOWNLOAD_TIMEOUT` | `300` | timeout for a single download in seconds |
| `IGNORED_CHANNELS` | *(empty)* | comma-separated channel or category IDs where the bot stays quiet |
| `ALLOWED_GUILDS` | *(empty)* | server IDs; empty means every server the bot is in |
| `PROCESS_DMS` | `true` | handle links sent to the bot in DMs |
| `COOKIES_FILE` | `/config/cookies.txt` | cookies file (used if it exists) |
| `CACHE_TTL` | `3600` | how long downloaded files are kept (s) |
| `YTDLP_AUTO_UPDATE` | `true` | update yt-dlp at start and periodically |
| `YTDLP_CHANNEL` | `nightly` | `nightly` or `stable` |
| `YTDLP_UPDATE_INTERVAL_HOURS` | `12` | update check interval, `0` means only at start |
| `YTDLP_EXTRA_ARGS` | *(empty)* | extra yt-dlp arguments, e.g. `--impersonate chrome` |
| `LOG_LEVEL` | `INFO` | `DEBUG` shows the full yt-dlp and ffmpeg calls |

## Instagram and Facebook: cookies

TikTok and YouTube Shorts usually work without logging in. Instagram, and sometimes Facebook, show logged-out users a login wall or a rate limit. You'll then see `login required` or `rate-limit` in the log and ❌ under the message.

Fix:

1. Log in with a **spare account** in a browser, because Meta may block accounts used by bots.
2. Export cookies in Netscape format, e.g. with the "Get cookies.txt LOCALLY" extension.
3. Save the file as `/mnt/user/appdata/deroller/cookies.txt`. No restart needed: the file is read on every download.

The bot copies the cookies to a temp directory for each download, so `/config` can be mounted read-only.

## yt-dlp updates: why inside the container, not in GitHub Actions

Recommendation: **update inside the container** (the default). yt-dlp is upgraded with `pip` at every start and every 12 hours while running. The `nightly` channel is the default because that's where extractor fixes land first. `stable` releases come out every few weeks, while Instagram and TikTok can break an extractor within days.

Why not a weekly image rebuild on GitHub:

- a week is too long: a broken extractor means days of ❌ under every link,
- the new image still has to be pulled on Unraid (by hand or by auto-update), which adds more delay,
- every rebuild uses Actions minutes and GHCR storage, while the in-container update costs nothing.

How it works: yt-dlp runs as a separate process (`python -m yt_dlp`), so a new version is used from the next download without restarting the bot. The update waits for running downloads to finish. If PyPI is unreachable, the bot keeps the current version. The downside is reproducibility, since two containers from the same image can run different yt-dlp versions. If you prefer a pinned version, set `YTDLP_AUTO_UPDATE=false`. The version baked into the image is then used, and you only get a newer one with a rebuild.

## Building the image (CI)

The workflow [`.github/workflows/docker-image.yml`](.github/workflows/docker-image.yml) builds the image and publishes it to GHCR only when:

- something that ends up in the image changes on `main` (`deroller/**`, `Dockerfile`, `requirements.txt`, the workflow itself),
- a release is published (tags `X.Y.Z`, `X.Y`, `latest`),
- it's started by hand (**Actions → Docker image → Run workflow**).

Changes to the docs and the Unraid template don't trigger a build. Layers are cached (`type=gha`), only `linux/amd64` is built, and ffmpeg and deno are copied in as prebuilt binaries, so a build takes about a minute. In a public repository, standard GitHub-hosted runners are free and don't count against the minutes quota.

Locally:

```bash
docker build -t deroller .
pip install -r requirements.txt pytest && python -m pytest
```

## Troubleshooting

- **`Message Content Intent is disabled`:** enable the intent in the Developer Portal (see above).
- **`Discord rejected the token`:** wrong token, or the token was reset.
- **No ⏳ reaction:** the bot can't see the channel or lacks Add Reactions. If it lacks Read Message History, the log shows `no permission to reply`.
- **❌ on Instagram:** add cookies (see above).
- **❌ on everything from one platform at once:** the extractor is broken. Wait for the next yt-dlp update, or restart the container to check for one right away.

## License

MIT. Only download content you have the right to, and respect the platforms' terms.

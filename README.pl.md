# deroller

🇵🇱 Polski · [🇬🇧 English](README.md)

Bot na Discord, który czyta wiadomości na każdym kanale, do którego ma dostęp. Gdy znajdzie link do rolki z TikToka, Instagrama, Facebooka albo YouTube Shorts, pobiera film przez [yt-dlp](https://github.com/yt-dlp/yt-dlp) i wrzuca go jako plik w odpowiedzi pod wiadomością. Dzięki temu film odtwarza się od razu w Discordzie, bez logowania i bez otwierania aplikacji.

![icon](unraid/icon.png)

## Jak się zachowuje

| Sytuacja | Co robi bot |
|---|---|
| Link do rolki | dodaje reakcję ⏳, pobiera film, odpowiada plikiem (cicho, bez pingowania autora), zdejmuje ⏳ |
| Błąd pobierania, film za długi, nie da się zmieścić w limicie | zdejmuje ⏳ i dodaje ❌ (powód jest w logach kontenera) |
| Post bez filmu (np. zdjęcie na IG, tweet bez wideo) | zdejmuje ⏳ i nic więcej nie robi |
| Link do udostępniania (`instagram.com/share/…`, `facebook.com/share/…`, `fb.watch`) | bot najpierw rozwija przekierowanie do właściwej rolki, potem pobiera |
| Link w spoilerze `\|\|link\|\|` | film też idzie jako spoiler |
| Link w nawiasach `<link>` | ignorowany, bo autor celowo wyłączył podgląd |
| Wiadomości botów i webhooków | ignorowane |
| Ten sam link wrzucony ponownie w ciągu godziny | plik idzie z cache, bez ponownego pobierania |

Limit rozmiaru pliku zależy od serwera. Bot przyjmuje 20 MB na serwerach bez boosta, a na serwerach z boostem poziomu 2 lub 3 używa ich limitu (50 lub 100 MB). Jeśli film jest większy, ffmpeg kompresuje go do docelowego rozmiaru (H.264 + AAC, w razie potrzeby obniża rozdzielczość). Jeśli Discord mimo wszystko odrzuci plik jako za duży, bot kompresuje go do 10 MB, ponawia wysyłkę i zapamiętuje ten limit dla danego serwera. Filmy w HEVC/VP9/AV1 są przekodowywane do H.264, bo inaczej nie odtwarzają się na części urządzeń.

Pobierania idą przez kolejkę (domyślnie 2 naraz), a z jednej wiadomości bot bierze maksymalnie 3 linki.

## Współdzielony token

Deroller może działać na tokenie bota, którego już masz na serwerze, więc nie przybywa kolejny bot na liście członków. Discord pozwala na kilka równoległych połączeń z tym samym tokenem i każde z nich dostaje wszystkie zdarzenia. Żeby nie wchodzić w drogę drugiemu programowi, deroller:

- **nie rejestruje ani nie synchronizuje komend slash**, bo synchronizacja nadpisałaby komendy drugiego bota,
- nie ustawia statusu ani aktywności,
- ignoruje wiadomości wysłane przez samego siebie, czyli także przez drugi program na tym samym koncie.

Do zapamiętania: **nie klikaj „Reset Token”** w Developer Portal, bo to unieważni token również w drugim bocie. Jeśli drugi bot sam reaguje na linki do rolek, oba odpowiedzą, więc warto to wyłączyć w jednym z nich. Limity zapytań API są wspólne dla tokena, ale przy normalnym ruchu nie ma to znaczenia.

## Ustawienia w Discord Developer Portal

1. Wejdź na <https://discord.com/developers/applications> i wybierz aplikację bota.
2. **General Information:** skopiuj **Application ID**, przyda się do linku zaproszenia.
3. **Bot → Privileged Gateway Intents:**
   - **Message Content Intent: WŁĄCZONE** (wymagane, bez tego bot nie widzi treści wiadomości i nie znajdzie linków),
   - Presence Intent: niepotrzebne,
   - Server Members Intent: niepotrzebne.

   Zapisz zmiany (**Save Changes**). Jeśli bot jest na 100 lub więcej serwerach, Message Content Intent wymaga weryfikacji przez Discord.
4. **Bot → Token:** użyj istniejącego tokena. Nowy generuj tylko wtedy, gdy zakładasz osobnego bota.

Intencje, z których korzysta bot: `GUILDS`, `GUILD_MESSAGES`, `DIRECT_MESSAGES` i `MESSAGE_CONTENT`.

## Uprawnienia i link zaproszenia

| Uprawnienie | Po co |
|---|---|
| View Channels | widzi kanały |
| Read Message History | może odpowiadać na wiadomości (reply) |
| Send Messages | wysyła odpowiedź |
| Send Messages in Threads | działa w wątkach i na forach |
| Attach Files | dołącza film |
| Add Reactions | ⏳ i ❌ |
| Manage Messages *(opcjonalnie)* | tylko gdy `SUPPRESS_EMBEDS=true`: usuwa podgląd z oryginalnej wiadomości |

Podstawowy link (podmień `APPLICATION_ID`):

```
https://discord.com/oauth2/authorize?client_id=APPLICATION_ID&scope=bot&permissions=274878008384
```

Z uprawnieniem Manage Messages (pod `SUPPRESS_EMBEDS=true`):

```
https://discord.com/oauth2/authorize?client_id=APPLICATION_ID&scope=bot&permissions=274878016576
```

Jeśli bot jest już na serwerze, otwórz link jeszcze raz i wybierz ten serwer, żeby dodać brakujące uprawnienia roli bota. Jeśli coś się nie zaktualizuje, nadaj te uprawnienia roli bota ręcznie w ustawieniach serwera. Bot działa wszędzie tam, gdzie ma powyższe uprawnienia. Żeby go wyciszyć na konkretnym kanale, odbierz mu tam „View Channel” albo dopisz kanał do `IGNORED_CHANNELS`.

## Instalacja na Unraid

W terminalu Unraida (lub przez SSH) pobierz szablon:

```bash
wget -O /boot/config/plugins/dockerMan/templates-user/my-deroller.xml \
  https://raw.githubusercontent.com/RadzuPL/deroller/main/unraid/deroller.xml
```

Potem przejdź do **Docker → Add Container**, w polu **Template** wybierz **deroller**, wklej token w **Discord bot token** i kliknij **Apply**. Sprawdź logi kontenera. Poprawny start wygląda tak:

```
INFO    deroller.updater: yt-dlp updated 2026.12.06 -> 2026.12.09.232724
INFO    deroller: platforms: tiktok, instagram, facebook
INFO    deroller.bot: logged in as MojBot#1234 (123...), 3 servers, yt-dlp 2026.12.09.232724
```

Obraz: `ghcr.io/radzupl/deroller:latest` (linux/amd64).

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

## Konfiguracja

| Zmienna | Domyślnie | Opis |
|---|---|---|
| `DISCORD_TOKEN` | *(wymagana)* | token bota |
| `PLATFORMS` | `tiktok,instagram,facebook` | dostępne: `tiktok`, `instagram`, `facebook`, `youtube` (Shorts, domyślnie wyłączone, bo Discord sam je embeduje jako odtwarzalny film), `x`, `reddit` |
| `SUPPRESS_EMBEDS` | `false` | `true` usuwa podgląd z oryginalnej wiadomości po wrzuceniu filmu (wymaga Manage Messages) |
| `UPLOAD_LIMIT_MB` | `20` | zakładany limit na serwerach bez boosta |
| `MAX_DURATION` | `600` | maksymalna długość filmu w sekundach, `0` oznacza brak limitu |
| `MAX_CONCURRENT_DOWNLOADS` | `2` | ile pobierań i kompresji naraz |
| `MAX_LINKS_PER_MESSAGE` | `3` | ile linków z jednej wiadomości |
| `DOWNLOAD_TIMEOUT` | `300` | limit czasu jednego pobrania w sekundach |
| `IGNORED_CHANNELS` | *(puste)* | ID kanałów lub kategorii oddzielone przecinkami, gdzie bot milczy |
| `ALLOWED_GUILDS` | *(puste)* | ID serwerów; puste oznacza wszystkie serwery, na których jest bot |
| `PROCESS_DMS` | `true` | czy obsługiwać linki w wiadomościach prywatnych do bota |
| `COOKIES_FILE` | `/config/cookies.txt` | plik cookies (używany, jeśli istnieje) |
| `CACHE_TTL` | `3600` | jak długo trzymać pobrane pliki (s) |
| `YTDLP_AUTO_UPDATE` | `true` | aktualizacja yt-dlp przy starcie i okresowo |
| `YTDLP_CHANNEL` | `nightly` | `nightly` albo `stable` |
| `YTDLP_UPDATE_INTERVAL_HOURS` | `12` | co ile godzin sprawdzać aktualizację, `0` oznacza tylko przy starcie |
| `YTDLP_EXTRA_ARGS` | *(puste)* | dodatkowe argumenty yt-dlp, np. `--impersonate chrome` |
| `LOG_LEVEL` | `INFO` | `DEBUG` pokazuje pełne wywołania yt-dlp i ffmpeg |

## Instagram i Facebook: cookies

TikTok i YouTube Shorts zwykle działają bez logowania. Instagram, a czasem także Facebook, zwracają niezalogowanym użytkownikom ekran logowania albo limit zapytań. Wtedy w logach zobaczysz `login required` lub `rate-limit`, a pod wiadomością pojawi się ❌.

Rozwiązanie:

1. Zaloguj się w przeglądarce na **zapasowe konto**, bo Meta potrafi blokować konta używane przez boty.
2. Wyeksportuj cookies w formacie Netscape, np. rozszerzeniem „Get cookies.txt LOCALLY”.
3. Zapisz plik jako `/mnt/user/appdata/deroller/cookies.txt`. Restart nie jest potrzebny, plik jest czytany przy każdym pobraniu.

Bot kopiuje cookies do katalogu tymczasowego przy każdym pobraniu, więc wolumen `/config` może być tylko do odczytu.

## Aktualizacje yt-dlp: dlaczego w kontenerze, a nie w GitHub Actions

Rekomendacja: **aktualizacja w kontenerze** (to jest domyślne zachowanie). yt-dlp jest aktualizowany przez `pip` przy każdym starcie i co 12 godzin w trakcie działania. Kanał `nightly` jest domyślny, bo właśnie tam najszybciej trafiają poprawki extractorów. Wydania `stable` wychodzą co kilka tygodni, a Instagram i TikTok potrafią zepsuć extractor w ciągu kilku dni.

Dlaczego nie cotygodniowy rebuild obrazu na GitHubie:

- tydzień to za długo, bo zepsuty extractor oznacza kilka dni z ❌ pod każdym linkiem,
- nowy obraz i tak trzeba jeszcze pobrać na Unraidzie (ręcznie albo przez auto-update), więc opóźnienie rośnie,
- każdy rebuild zużywa minuty Actions i miejsce w GHCR, a aktualizacja w kontenerze nie kosztuje nic.

Jak to działa technicznie: yt-dlp jest uruchamiany jako osobny proces (`python -m yt_dlp`), więc nowa wersja działa od następnego pobrania, bez restartu bota. Aktualizacja czeka, aż skończą się trwające pobrania. Jeśli PyPI nie odpowiada, bot zostaje na dotychczasowej wersji. Wadą jest brak powtarzalności, bo dwa kontenery z tego samego obrazu mogą mieć różne yt-dlp. Jeśli wolisz przypiętą wersję, ustaw `YTDLP_AUTO_UPDATE=false`. Wtedy działa wersja z obrazu, a nowszą dostaniesz tylko przez rebuild.

## Budowanie obrazu (CI)

Workflow [`.github/workflows/docker-image.yml`](.github/workflows/docker-image.yml) buduje obraz i publikuje go w GHCR tylko wtedy, gdy:

- na `main` zmieni się coś, co trafia do obrazu (`deroller/**`, `Dockerfile`, `requirements.txt`, sam workflow),
- zostanie opublikowany release (tagi `X.Y.Z`, `X.Y`, `latest`),
- zostanie uruchomiony ręcznie (**Actions → Docker image → Run workflow**).

Zmiany w dokumentacji i szablonie Unraid nie uruchamiają buildu. Warstwy są cache'owane (`type=gha`), budowany jest tylko `linux/amd64`, a ffmpeg i deno są kopiowane jako gotowe binarki, więc build trwa około minuty. W repozytorium publicznym standardowe runnery GitHuba są darmowe i nie zużywają limitu minut.

Lokalnie:

```bash
docker build -t deroller .
pip install -r requirements.txt pytest && python -m pytest
```

## Rozwiązywanie problemów

- **`Message Content Intent is disabled`:** włącz intencję w Developer Portal (patrz wyżej).
- **`Discord rejected the token`:** zły token albo token został zresetowany.
- **Brak reakcji ⏳:** bot nie widzi kanału albo nie ma uprawnienia Add Reactions. Jeśli nie ma Read Message History, w logach pojawi się `no permission to reply`.
- **❌ przy Instagramie:** dodaj cookies (patrz wyżej).
- **❌ przy wszystkim z jednej platformy naraz:** extractor jest zepsuty. Poczekaj na kolejną aktualizację yt-dlp albo zrestartuj kontener, żeby sprawdził ją od razu.

## Licencja

MIT. Pobieraj tylko treści, do których masz prawo, i szanuj regulaminy platform.

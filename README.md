# discord-ig-note

Mirror your Discord activity into your Instagram note, live.

Playing a game, listening to something, watching a video — whatever Discord
shows in your status is rewritten into the little note above your Instagram
DM list. When the activity names a song, the note tries to attach that song
from Instagram's own music library.

```
🎮 กำลังเล่น osu! · TUYU - Under Heroine
🎵 กำลังฟัง Spotify · 夜に駆ける          ← with the real track attached
📺 กำลังดู YouTube · MV
```

The wording is Thai by default. See [Changing the wording](#changing-the-wording)
to switch it to your own language.

## How it works

Discord does not let an ordinary app read your presence. A bot that shares a
server with you can, so this project reads your presence through
[Ame API](https://ame-api.nattapat2871.me/), which exposes it over REST and
WebSocket.

```
Discord  →  Ame bot  →  Ame API (WebSocket)  →  this script  →  Instagram note
```

The script holds a WebSocket open and only writes when the activity actually
changes, so the note follows you within about a second. There is no polling.

## Requirements

- Python 3.11 or newer (instagrapi 3.2+ requires it)
- An Instagram account
- A Discord account in the same server as the Ame bot

## Setup

**1. Let the bot see you.** Join this Discord server:

**https://discord.gg/GHhjBKaW5W**

You do not have to talk or do anything there. The bot only needs to share a
server with you to read the presence Discord already shows publicly. Leave the
server and the API stops returning your activity.

**2. Install.**

```bash
git clone https://github.com/Nattapat2871/discord-ig-note.git
cd discord-ig-note
python -m venv .venv
.venv/bin/pip install -r requirements.txt      # Windows: .venv\Scripts\pip
```

**3. Configure.**

```bash
cp .env.example .env
```

Fill in two values:

| Key | Where to get it |
|---|---|
| `DISCORD_USER_ID` | Discord → Settings → Advanced → turn on Developer Mode, then right-click your own name → Copy User ID |
| `IG_SESSIONID` | instagram.com while logged in → F12 → Application → Cookies → `https://www.instagram.com` → copy the value of `sessionid` |

**4. Check it before touching Instagram.**

```bash
.venv/bin/python discord_ig_note.py --dry-run
```

This prints the note text and never logs in. Start something on Discord and
watch the lines appear. When it looks right:

```bash
.venv/bin/python discord_ig_note.py
```

## Running it permanently

On Linux with systemd, create `/etc/systemd/system/discord-ig-note.service`:

```ini
[Unit]
Description=Mirror Discord activity into the Instagram note
After=network-online.target
Wants=network-online.target
StartLimitIntervalSec=0

[Service]
Type=simple
WorkingDirectory=/path/to/discord-ig-note
ExecStart=/path/to/discord-ig-note/.venv/bin/python -u discord_ig_note.py
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now discord-ig-note
journalctl -u discord-ig-note -f
```

Run only one copy at a time. Two instances fight over the same note.

## Options

Everything below is optional and lives in `.env`.

| Key | Default | What it does |
|---|---|---|
| `IDLE_NOTE` | `🌙 Idle` | Note text when nothing is running. Set it empty (`IDLE_NOTE=`) to delete the note instead, leaving your profile clean |
| `ERROR_SLEEP_SECONDS` | `60` | Wait after a failed login or write, so a revoked session cannot turn into a retry flood |
| `MIN_WRITE_SECONDS` | `0` | Seconds to hold between writes. `0` is the most live; raise it if Instagram starts refusing writes |
| `MUSIC_FROM` | `osu!,Spotify` | Apps whose activity text is `Artist - Title`. Anything Discord reports as *listening* is searched regardless |
| `MUSIC_MIN_SCORE` | `0.6` | How close a search hit must be before its song is attached |
| `NOTE_DECOR` | `🌙⭐✨💫` | Emoji pool for activity types with no pool of their own. Empty turns the random prefix off |
| `WS_TIMEOUT` | `20` | Seconds of silence before a keepalive ping |
| `RECONNECT_SECONDS` | `1` | Wait before reconnecting after a dropped socket |

Command-line flags:

| Flag | Effect |
|---|---|
| `--dry-run` | Print the note text, never log in or write |
| `--once` | One update, then exit |
| `--no-music` | Never attach a track, even when the song is found |
| `--self-check` | Run the built-in assertions and exit |

## Changing the wording

Two dictionaries near the top of `discord_ig_note.py` hold every visible
string:

```python
VERBS = {0: "กำลังเล่น", 1: "กำลังสตรีม", 2: "กำลังฟัง", 3: "กำลังดู"}

PHRASES = {
    "idle": "อยู่หน้าเมนู",
    "choosing a beatmap": "กำลังเลือกเพลง",
    ...
}
```

`VERBS` maps Discord's activity types (play / stream / listen / watch).
`PHRASES` rewrites client-speak that means nothing to a reader — add any line
your own games produce. Both are plain text; translate them and you are done.

## About the music

When the activity names a song, the script searches Instagram's music library
and attaches the track to the note.

Matching is deliberately strict. The artist carries the weight: a hit by the
same artist is accepted even when the title is romanised differently (osu!'s
`TUYU - Shuuten no Saki ga Aru to Suru naraba` matches Instagram's
`TUYU - If there was an Endpoint.`), while a different artist has to match the
title closely. Below `MUSIC_MIN_SCORE` nothing is attached and the note is
posted as plain text.

Many doujin and vocaloid tracks are simply not licensed on Instagram. Those
will never match, and that is correct — lowering the threshold would attach an
unrelated song with a similar name.

## Notes and limits

- **The Instagram app caches the note.** The server updates instantly, but the
  app only refreshes the note tray when you open or pull down the DM list.
- **Notes expire after 24 hours** and are limited to 60 characters. Longer
  text is cut at a word boundary and marked with `…`.
- **There is no way to style the bubble.** The API carries a style flag for
  *text* or *music* and nothing else — no colour, no background, no image or
  GIF. The app picks the colour from the viewer's theme.
- **Only mutual followers see the note**, which is Instagram's default
  audience for notes.

## Security

`IG_SESSIONID` grants full access to your Instagram account without a password
and without two-factor. Treat it like a password:

- Never commit `.env` or `ig_session.json`. Both are in `.gitignore`.
- Never paste the value into a chat, an issue, or a screenshot.
- If it leaks, use **Instagram → Settings → Log out of all sessions** to
  revoke it immediately.

This project uses [instagrapi](https://github.com/subzeroid/instagrapi), which
talks to Instagram's private mobile API. That is not something Instagram
supports, and automated activity can get an account challenged or restricted.
Try it on an account you can afford to lose first.

## Troubleshooting

**Nothing happens and `--dry-run` prints nothing.** The bot cannot see you.
Check that you are still in the Discord server above, that `DISCORD_USER_ID`
is your own id, and that Discord is set to show your activity (Settings →
Activity Privacy).

**`set DISCORD_USER_ID in .env (see README)`.** The `.env` file is missing or
the key is empty. It must sit next to `discord_ig_note.py`.

**Login raises `TypeError: int() argument must be ... not 'NoneType'`.** That
is password login on an older instagrapi. Use `IG_SESSIONID` instead.

**`music note refused ... posting text only`.** Instagram rejected the music
mutation, usually on an outdated instagrapi. The text note still goes up.
Upgrade with `pip install -U instagrapi`.

**`login failed ... user_has_logged_out`, or every write returns `403`.** The
sessionid has been revoked — changing your Instagram password or logging that
browser out does it. Paste a fresh `sessionid` into `.env` and restart. The
script waits `ERROR_SLEEP_SECONDS` between attempts, so a dead session costs a
request a minute rather than thousands a day.

**`websocket lost ... reconnecting`.** Normal. The socket is re-established
automatically within `RECONNECT_SECONDS`.

## License

MIT — see [LICENSE](LICENSE).

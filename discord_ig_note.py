"""Mirror Discord activity (via ame-api) into the Instagram note.

Usage:
    python discord_ig_note.py --dry-run     # print the note text only, no Instagram login
    python discord_ig_note.py               # live: log in and update the note
"""

import argparse
import os
import re
import sys
import time
from pathlib import Path

import json
import random
from difflib import SequenceMatcher

import requests
import websocket

HERE = Path(__file__).resolve().parent


def load_dotenv(path: Path = HERE / ".env") -> None:
    """Read KEY=VALUE lines into os.environ, so secrets stay out of shell history."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


load_dotenv()

# Your own Discord user id. The Ame bot can only see your presence while you
# share a server with it, so join the one named in the README first.
DISCORD_USER_ID = os.environ.get("DISCORD_USER_ID", "").strip()
AME_BASE_URL = os.environ.get("AME_BASE_URL", "https://ame-api.nattapat2871.me").rstrip("/")

API = os.environ.get("AME_API_URL") or f"{AME_BASE_URL}/v1/user/{DISCORD_USER_ID}"
SESSION_FILE = os.environ.get("IG_SESSION_FILE", str(HERE / "ig_session.json"))
# The same service pushes presence over a WebSocket, so there is nothing to poll.
WS_URL = os.environ.get("AME_WS_URL") or API.replace("https://", "wss://", 1).replace(
    "/v1/user/", "/ws/v1/user/", 1
)
# Ping well before the server's idle cutoff, and come back fast when it drops.
WS_TIMEOUT = int(os.environ.get("WS_TIMEOUT", "20"))
RECONNECT_SECONDS = int(os.environ.get("RECONNECT_SECONDS", "1"))
# 0 writes on every push, which is as live as the note can get. Raise it if
# Instagram starts refusing writes or asking for a challenge.
MIN_WRITE_SECONDS = int(os.environ.get("MIN_WRITE_SECONDS", "0"))
NOTE_LIMIT = 60
# Backoff after a failed write, so a dead session cannot turn into a retry flood.
ERROR_SLEEP_SECONDS = int(os.environ.get("ERROR_SLEEP_SECONDS", "60"))
# Shown when nothing is running. Set IDLE_NOTE= (empty) to clear the note instead.
IDLE_NOTE = os.environ.get("IDLE_NOTE", "🌙 Idle")

# Discord activity types. 4 (Custom Status) is ignored: it is not an activity.
VERBS = {0: "กำลังเล่น", 1: "กำลังสตรีม", 2: "กำลังฟัง", 3: "กำลังดู"}
LISTENING = 2  # any app on this type names a real song, so always search music

# One is picked at random per activity type whenever the activity changes.
# All verified to survive an Instagram note round trip on instagrapi 3.2.26;
# on 3.1.0 every emoji came back as U+FFFD. Set NOTE_DECOR empty to turn it off.
DECOR_BY_TYPE = {
    0: "🎮👾🏆🔥",
    1: "🔴📡🎥",
    2: "🎵🎧🎶🎼🔊",
    3: "📺🍿🎬🎞",
}
DECOR = os.environ.get("NOTE_DECOR", "🌙⭐✨💫")

# Apps whose Rich Presence really names a song, so a music search makes sense.
MUSIC_FROM = {
    name.strip().lower()
    for name in os.environ.get("MUSIC_FROM", "osu!,Spotify").split(",")
    if name.strip()
}
_TRACK_CACHE: dict = {}
# 0.0 attaches whatever came back first, 1.0 demands an identical title.
MUSIC_MIN_SCORE = float(os.environ.get("MUSIC_MIN_SCORE", "0.6"))
PRIORITY = {2: 0, 3: 1, 1: 2, 0: 3}

# Client-speak that means nothing to a reader, rewritten in plain Thai.
PHRASES = {
    "idle": "อยู่หน้าเมนู",
    "afk": "ไม่อยู่",
    "choosing a beatmap": "กำลังเลือกเพลง",
    "clicking circles": "กำลังเล่นอยู่",
    "watching a replay": "กำลังดูรีเพลย์",
    "editing a beatmap": "กำลังทำแมพ",
    "multiplayer": "เล่นมัลติ",
    "in multiplayer lobby": "รออยู่ในห้องมัลติ",
    "browsing": "กำลังเปิดดูอยู่",
    "reading documentation": "กำลังอ่านเอกสาร",
    "viewing a repository": "กำลังดูโค้ด",
    "viewing the homepage": "กำลังเปิดดูอยู่",
}


def fetch_activities(session: requests.Session) -> list:
    data = session.get(API, timeout=10).json()
    return activities_of(data)


def activities_of(payload: dict) -> list:
    return (payload or {}).get("ame", {}).get("activities", []) or []


def activity_stream():
    """Yield an activity list on every server push, or None as an idle tick.

    The tick matters: a change that arrives while the write throttle is closed
    is held back, and without a tick nothing would come along to flush it.
    """
    while True:
        ws = None
        try:
            ws = websocket.create_connection(WS_URL, timeout=WS_TIMEOUT)
            while True:
                try:
                    yield activities_of(json.loads(ws.recv()))
                except websocket.WebSocketTimeoutException:
                    ws.ping()  # idle, not dead: a failing ping raises and reconnects
                    yield None
        except Exception as exc:
            print(f"websocket lost ({type(exc).__name__}: {exc}); reconnecting", file=sys.stderr)
            yield None
            time.sleep(RECONNECT_SECONDS)
        finally:
            if ws is not None:
                try:
                    ws.close()
                except Exception:
                    pass


def pick_activity(activities: list):
    """Return the activity worth showing, or None."""
    ranked = sorted(
        (a for a in activities if a.get("type") in VERBS),
        # Type first, then activities that say what you are doing, then the newest.
        key=lambda a: (
            PRIORITY.get(a["type"], 9),
            0 if (a.get("details") or a.get("state")) else 1,
            -(a.get("created_at") or 0),
        ),
    )
    return ranked[0] if ranked else None


def build_note(activities: list):
    """Render the chosen activity as note text within NOTE_LIMIT chars.

    With nothing running this is IDLE_NOTE, which may be empty: an empty note
    means "clear it" rather than "leave the last activity up for 24 hours".
    """
    act = pick_activity(activities)
    if act is None:
        return IDLE_NOTE
    head = f"{VERBS[act['type']]} {act.get('name', '?')}"
    detail = humanize(act.get("details") or act.get("state") or "")
    text = f"{head} · {detail}" if detail else head
    return shorten(text, NOTE_LIMIT)


def humanize(detail: str) -> str:
    """Make a raw Discord detail line readable: plain Thai, no mapper or difficulty tags."""
    detail = detail.strip()
    if not detail:
        return ""
    plain = PHRASES.get(detail.lower())
    if plain:
        return plain
    # "Artist - Title (mapper) [Insane]" -> "Artist - Title".
    # Repeat: difficulty names nest, e.g. "[033's Extra(#4)]", and one pass would
    # strip the inner "(#4)" and leave the outer "]" stranded.
    while True:
        detail, hits = re.subn(r"\s*[\(\[][^\(\[\)\]]*[\)\]]", "", detail)
        if not hits:
            break
    return " ".join(detail.split()).strip(" -·")


def split_track(act: dict):
    """Return (artist, title) when this activity names a real song, else None.

    Only apps in MUSIC_FROM are trusted to carry one: most Rich Presence lines
    say what you are browsing, not what is playing.
    """
    if act is None:
        return None
    detail = humanize(act.get("details") or "")
    if not detail:
        return None
    if act.get("type") == LISTENING:  # Spotify-style: details is title, state is artist
        artist = humanize(act.get("state") or "")
        title = detail
    elif (act.get("name") or "").strip().lower() in MUSIC_FROM and " - " in detail:
        artist, _, title = detail.partition(" - ")  # osu!: "Artist - Title"
    else:
        return None
    artist, title = artist.strip(), title.strip()
    return (artist, title) if artist and title else None


def norm(text: str) -> str:
    """Strip everything but letters and digits, for comparing two titles."""
    return re.sub(r"[^0-9a-z฀-๿]+", "", text.lower())


def score_track(track, artist: str, title: str) -> float:
    """How well a search hit matches, 0.0 to 1.0.

    The title decides. A same-artist hit on a different song is still the wrong
    song: that is how "BIBBIDIBA" once got "Because I Am..." attached. The
    artist only breaks ties between hits whose titles already match.
    """
    title_ratio = SequenceMatcher(None, norm(track.title), norm(title)).ratio()
    if title_ratio >= MUSIC_MIN_SCORE and norm(track.display_artist) == norm(artist):
        return min(1.0, title_ratio + 0.05)
    return title_ratio


def find_track(client, artist: str, title: str):
    """Return the best-matching Instagram track, or None if nothing is close."""
    key = (artist.lower(), title.lower())
    if key in _TRACK_CACHE:
        return _TRACK_CACHE[key]
    found = None
    # Title alone first: the artist in the query drags in the rest of their
    # catalogue, and a near-miss there is worse than no song at all.
    for query in (title, f"{artist} {title}"):
        best, best_score = None, 0.0
        for track in client.search_music(query):
            score = score_track(track, artist, title)
            if score > best_score:
                best, best_score = track, score
        if best_score >= MUSIC_MIN_SCORE:
            found = best
            break
    _TRACK_CACHE[key] = found
    return found


def own_note_id(client):
    """Return the id of our own live note, or None when there is none."""
    for note in client.get_notes():
        if str(note.user_id) == str(client.user_id):
            return note.id
    return None


def decorate(text: str, act_type: int | None = None) -> str:
    """Prefix a random emoji that suits the activity, rerolled on each change."""
    pool = DECOR_BY_TYPE.get(act_type) or DECOR
    if not pool:
        return text
    return shorten(f"{random.choice(pool)} {text}", NOTE_LIMIT)


def shorten(text: str, limit: int) -> str:
    """Trim to limit chars, cutting at a word boundary and marking the cut."""
    if len(text) <= limit:
        return text
    cut = text[: limit - 1]
    space = cut.rfind(" ")
    if space > limit // 2:  # only snap back to a word if it does not gut the text
        cut = cut[:space]
    return cut.rstrip(" ·-") + "…"


def login():
    """Authenticate with Instagram.

    Prefers IG_SESSIONID: username/password login goes through
    password_publickeys(), whose qe/sync/ endpoint returned 404 on
    instagrapi 3.1.0, and a cookie avoids sending the password at all.
    """
    from instagrapi import Client

    client = Client()
    if os.path.exists(SESSION_FILE):
        client.load_settings(SESSION_FILE)

    sessionid = os.environ.get("IG_SESSIONID")
    if sessionid:
        client.login_by_sessionid(sessionid)
    else:
        username = os.environ.get("IG_USERNAME")
        password = os.environ.get("IG_PASSWORD")
        if not username or not password:
            sys.exit("set IG_SESSIONID, or IG_USERNAME and IG_PASSWORD")
        client.login(username, password)

    client.dump_settings(SESSION_FILE)
    return client


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="print the note text instead of updating Instagram",
    )
    parser.add_argument("--once", action="store_true", help="run a single poll and exit")
    parser.add_argument(
        "--no-music",
        action="store_true",
        help="never attach a track, even when the song is found",
    )
    args = parser.parse_args()

    if not DISCORD_USER_ID and not os.environ.get("AME_API_URL"):
        sys.exit("set DISCORD_USER_ID in .env (see README)")

    client = None
    while client is None and not args.dry_run:
        try:
            client = login()
        except Exception as exc:
            # Crashing here would hand the retry to systemd, which restarts every
            # 5 seconds; a revoked sessionid would then batter Instagram all day.
            print(f"login failed: {type(exc).__name__}: {exc}", file=sys.stderr)
            time.sleep(ERROR_SLEEP_SECONDS)
    last = None
    last_write = 0.0
    pending = None  # change seen while the write throttle was closed

    if args.once:
        source = [fetch_activities(requests.Session())]
    else:
        source = activity_stream()

    for activities in source:
        try:
            if activities is not None:
                pending = activities
            if pending is None:
                continue
            body = build_note(pending)
            due = args.once or time.monotonic() - last_write >= MIN_WRITE_SECONDS
            if body != last and due:
                # Compare the undecorated body: a fresh random symbol on every
                # tick would look like a change and rewrite the note forever.
                act = pick_activity(pending)
                # Idle text carries its own emoji, so only real activity is decorated.
                text = decorate(body, act.get("type")) if act else body
                track = None
                if not args.no_music and not args.dry_run:
                    song = split_track(act)
                    if song:
                        track = find_track(client, *song)

                if args.dry_run:
                    print(f"[{len(text)} chars] {text}" if text else "[cleared]")
                elif not text:
                    note_id = own_note_id(client)
                    if note_id:
                        client.delete_note(note_id)
                        print("note cleared")
                else:
                    posted = False
                    if track:
                        # Never let a music failure cost us the plain note: this
                        # mutation breaks whenever Instagram rotates it.
                        try:
                            client.create_music_note(track, text=text)
                            posted = True
                            print(f"note + music ({track.display_artist} - {track.title}): {text}")
                        except Exception as exc:
                            print(f"music note refused ({exc}); posting text only", file=sys.stderr)
                    if not posted:
                        client.create_note(text)
                        print(f"note updated: {text}")
                last = body
                last_write = time.monotonic()
                pending = None
        except Exception as exc:  # keep the loop alive across transient failures
            print(f"skip: {type(exc).__name__}: {exc}", file=sys.stderr)
            # A dead sessionid fails on every single push: without this the loop
            # hammered Instagram 5000+ times in a day, which is how an account
            # gets flagged. Wait instead, and let the next push retry.
            time.sleep(ERROR_SLEEP_SECONDS)


def _self_check() -> None:
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        env = Path(tmp) / ".env"
        env.write_text(
            '# comment\n\nIG_SESSIONID = "abc123"\nPOLL_SECONDS=7\nbroken-line\n',
            encoding="utf-8",
        )
        os.environ.pop("IG_SESSIONID", None)
        os.environ["POLL_SECONDS"] = "99"  # already set: .env must not override it
        load_dotenv(env)
        assert os.environ["IG_SESSIONID"] == "abc123", os.environ["IG_SESSIONID"]
        assert os.environ["POLL_SECONDS"] == "99"
        del os.environ["IG_SESSIONID"]
    load_dotenv(Path(tmp) / "missing.env")  # a missing file is not an error

    # Nothing running, or nothing but a custom status, falls back to the idle note.
    assert build_note([]) == IDLE_NOTE
    assert build_note([{"type": 4, "name": "Custom Status", "state": "bruh"}]) == IDLE_NOTE
    # Listening (type 2) outranks playing (type 0).
    picked = build_note(
        [
            {"type": 0, "name": "osu!", "details": "Silentroom - Protoflicker"},
            {"type": 2, "name": "Spotify", "details": "Bohemian Rhapsody"},
        ]
    )
    assert picked == "กำลังฟัง Spotify · Bohemian Rhapsody", picked
    # No details and no state renders the name alone.
    assert build_note([{"type": 0, "name": "GitHub"}]) == "กำลังเล่น GitHub"

    # Mapper and difficulty tags are dropped; client-speak becomes plain Thai.
    assert humanize("dj TAKA - quaver (Sotarks) [Ultimate]") == "dj TAKA - quaver"
    # Nested difficulty names must not leave a stray bracket behind.
    assert (
        humanize("Rabbit House feat. NezMayo - Seculo Seculorum (Saki) [033's Extra(#4)]")
        == "Rabbit House feat. NezMayo - Seculo Seculorum"
    )
    assert humanize("Idle") == "อยู่หน้าเมนู"
    assert humanize("  Clicking circles ") == "กำลังเล่นอยู่"
    assert humanize("") == ""

    # Only trusted apps yield a song, and only when artist and title both parse.
    osu = {"type": 0, "name": "osu!", "details": "LiSA - Rally Go Round (Wen) [Insane]"}
    assert split_track(osu) == ("LiSA", "Rally Go Round"), split_track(osu)
    assert split_track({"type": 2, "name": "Spotify", "details": "Homura", "state": "LiSA"}) == (
        "LiSA",
        "Homura",
    )
    assert split_track({"type": 0, "name": "osu!", "state": "Idle"}) is None
    assert split_track({"type": 0, "name": "osu!", "details": "no separator here"}) is None
    assert split_track({"type": 0, "name": "GitHub", "details": "Foo - Bar"}) is None
    assert split_track(None) is None
    # Any listening app counts, allowlist or not.
    assert split_track(
        {"type": 2, "name": "Apple Music", "details": "Homura", "state": "LiSA"}
    ) == ("LiSA", "Homura")

    # Decoration adds one emoji from the pool for that activity type.
    listening = decorate("กำลังฟัง Spotify", 2)
    assert listening[0] in DECOR_BY_TYPE[2], listening
    assert listening[2:] == "กำลังฟัง Spotify", listening
    assert decorate("x", 99)[0] in DECOR  # unknown type falls back to the generic pool
    assert len(decorate("ก" * NOTE_LIMIT, 0)) <= NOTE_LIMIT

    # The WebSocket URL is derived from the REST one, not hand-written twice.
    assert WS_URL.startswith("wss://") and "/ws/v1/user/" in WS_URL, WS_URL
    # No account is baked into the source: the id has to come from the environment.
    assert "/v1/user/" + DISCORD_USER_ID in API, API
    assert activities_of({}) == [] and activities_of({"ame": {}}) == []
    assert activities_of({"ame": {"activities": [{"type": 0}]}}) == [{"type": 0}]

    # Comparison ignores punctuation and case, but not a different title.
    assert norm("Can You Feel My Heart!") == norm("can you feel my heart")
    assert norm("Rally Go Round") != norm("Rally Go Round - Instrumental")

    class _T:  # minimal stand-in for an instagrapi Track
        def __init__(self, artist, title):
            self.display_artist, self.title = artist, title

    # Same artist, different song: rejected. Previously this floored at 0.9 and
    # attached "Because I Am..." to a note about "BIBBIDIBA".
    assert (
        score_track(_T("Hoshimachi Suisei", "Because I Am..."), "Hoshimachi Suisei", "BIBBIDIBA")
        < MUSIC_MIN_SCORE
    )
    assert (
        score_track(_T("TUYU", "If there was an Endpoint."), "TUYU", "Shuuten no Saki")
        < MUSIC_MIN_SCORE
    )
    # An identical title still scores high without the artist.
    assert score_track(_T("Cover Band", "Rally Go Round"), "LiSA", "Rally Go Round") >= 0.9
    # Same artist only nudges a title that already matches, and never past 1.0.
    assert score_track(_T("LiSA", "Rally Go Round"), "LiSA", "Rally Go Round") == 1.0
    # A different artist with an unrelated title must stay below the floor.
    assert score_track(_T("Eri Sasaki", "Harunotonari"), "TUYU", "Shuuten no Saki") < MUSIC_MIN_SCORE

    # Overlong text is cut at a word boundary and marked, never mid-word.
    long_note = build_note(
        [
            {
                "type": 0,
                "name": "osu!",
                "details": "Bring Me The Horizon - Can You Feel My Heart Forever (Sotarks)",
            }
        ]
    )
    assert len(long_note) <= NOTE_LIMIT, long_note
    assert long_note.endswith("…") and not long_note.endswith(" …"), long_note
    assert " " not in shorten("A" * 80, NOTE_LIMIT)  # no space to snap to: hard cut
    assert len(shorten("A" * 80, NOTE_LIMIT)) == NOTE_LIMIT
    assert shorten("short", NOTE_LIMIT) == "short"
    print("self-check ok")


if __name__ == "__main__":
    if "--self-check" in sys.argv:
        _self_check()
    else:
        main()


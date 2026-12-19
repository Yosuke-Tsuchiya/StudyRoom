import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
import time
from urllib.parse import quote, urlsplit
import uuid

import streamlit as st


CHANNELS = {
    "campus-cafe": {
        "name": "Campus Cafe",
        "genre": "Bossa Nova",
        "description": "カフェで勉強する気分を楽しめる、穏やかなボサノバ。",
        "videoId": "QysyFCKcgqg",
        "audioFile": "campus-cafe-01.mp3",
        "playlistPrefix": "StudyRoomRadio_CampusCafe",
        "coverFile": "campus-cafe.png",
        "coverAlt": "Campus Cafe Bossa Nova Collection。窓辺のテーブルに本、コーヒー、ヘッドホン",
        "icon": "☕",
        "enabled": True,
    },
    "lo-fi-study": {
        "name": "Lo-Fi Study",
        "genre": "Lo-Fi Hip Hop",
        "videoId": "Ug1OkAwsO4Q",
        "audioFile": "lo-fi-study-vol-1.mp3",
        "playlistPrefix": "StudyRoomRadio_Lo-FiStudy",
        "coverFile": "lo-fi-study.png",
        "coverAlt": "Lo-Fi Study。レコードプレーヤーとデスクライトのある勉強机",
        "icon": "📻",
        "enabled": True,
    },
    "piano-room": {
        "name": "Piano Room",
        "genre": "Soft Piano",
        "videoId": "wB0hd6WkJaU",
        "audioFile": "piano-room.mp3",
        "playlistPrefix": "StudyRoomRadio_PianoRoom",
        "coverFile": "piano-room.png",
        "coverAlt": "Piano Room Soft Piano Collection。日差しが入る部屋のピアノと勉強机",
        "icon": "🎹",
        "enabled": True,
    },
}
ACTIVE_CHANNELS = {key: value for key, value in CHANNELS.items() if value["enabled"]}
HEARTBEAT_SECONDS = 30
EXPIRY_SECONDS = 90
JST = timezone(timedelta(hours=9))
ASSETS = Path(__file__).resolve().parent / "radio_player"


def init_radio(conn):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS radio_listeners (
            participant_id TEXT NOT NULL REFERENCES participants(session_id) ON DELETE CASCADE,
            player_id TEXT NOT NULL,
            channel TEXT NOT NULL,
            seen_at REAL NOT NULL,
            audible INTEGER NOT NULL DEFAULT 1,
            PRIMARY KEY (participant_id, player_id)
        )
    """)
    conn.execute("CREATE INDEX IF NOT EXISTS radio_listeners_seen ON radio_listeners(seen_at)")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS radio_session_intervals (
            participant_id TEXT NOT NULL REFERENCES participants(session_id) ON DELETE CASCADE,
            channel TEXT NOT NULL,
            started_at REAL NOT NULL,
            ended_at REAL NOT NULL
        )
    """)
    conn.execute("""
        CREATE INDEX IF NOT EXISTS radio_session_intervals_participant
        ON radio_session_intervals(participant_id)
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS radio_playback_daily (
            date TEXT NOT NULL,
            channel TEXT NOT NULL,
            starts INTEGER NOT NULL DEFAULT 0,
            seconds REAL NOT NULL DEFAULT 0,
            PRIMARY KEY (date, channel)
        )
    """)
    audible_column = "SELECT 1 FROM pragma_table_info('radio_listeners') WHERE name = 'audible'"
    if conn.execute(audible_column).fetchone() is None:
        conn.execute("BEGIN IMMEDIATE")
        if conn.execute(audible_column).fetchone() is None:
            conn.execute("ALTER TABLE radio_listeners ADD COLUMN audible INTEGER NOT NULL DEFAULT 1")


def add_radio_usage(conn, date, channel, starts=0, seconds=0):
    conn.execute("""
        INSERT INTO radio_playback_daily (date, channel, starts, seconds) VALUES (?, ?, ?, ?)
        ON CONFLICT(date, channel) DO UPDATE SET
            starts = starts + excluded.starts,
            seconds = seconds + excluded.seconds
    """, (date.isoformat(), channel, starts, seconds))


def record_radio_interval(conn, channel, start, end):
    while start < end:
        local = datetime.fromtimestamp(start, JST)
        midnight = (local + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
        until = min(end, midnight.timestamp())
        add_radio_usage(conn, local.date(), channel, seconds=until - start)
        start = until


def fetch_radio_usage(conn, first_day, last_day):
    return conn.execute("""
        SELECT date, channel, starts, ROUND(seconds / 60.0, 1) AS minutes, seconds
        FROM radio_playback_daily
        WHERE date BETWEEN ? AND ?
        ORDER BY date, channel
    """, (first_day.isoformat(), last_day.isoformat())).fetchall()


def update_listener(conn, participant_id, event):
    if not isinstance(event, dict):
        return
    try:
        player_id = str(uuid.UUID(str(event.get("player"))))
    except ValueError:
        return
    channel = event.get("channel")
    now = time.time()
    conn.execute("DELETE FROM radio_listeners WHERE seen_at <= ?", (now - EXPIRY_SECONDS,))
    previous = conn.execute("""
        SELECT channel, seen_at FROM radio_listeners WHERE participant_id = ? AND player_id = ?
    """, (participant_id, player_id)).fetchone()
    if previous is not None and previous[1] < now:
        record_radio_interval(conn, previous[0], previous[1], now)
        conn.execute("""
            INSERT INTO radio_session_intervals (participant_id, channel, started_at, ended_at)
            VALUES (?, ?, ?, ?)
        """, (participant_id, previous[0], previous[1], now))
    if event.get("playing") is True and isinstance(channel, str) and channel in ACTIVE_CHANNELS:
        audible = event.get("audible", True) is True
        updated = conn.execute("""
            INSERT INTO radio_listeners (participant_id, player_id, channel, seen_at, audible)
            SELECT session_id, ?, ?, ?, ? FROM participants WHERE session_id = ?
            ON CONFLICT(participant_id, player_id)
            DO UPDATE SET channel = excluded.channel, seen_at = excluded.seen_at, audible = excluded.audible
        """, (player_id, channel, now, audible, participant_id))
        if updated.rowcount and (previous is None or previous[0] != channel):
            add_radio_usage(conn, datetime.fromtimestamp(now, JST).date(), channel, starts=1)
    else:
        conn.execute("DELETE FROM radio_listeners WHERE participant_id = ? AND player_id = ?",
                     (participant_id, player_id))


def summarize_radio_session(conn, participant_id, left_at):
    rows = conn.execute("""
        SELECT channel, started_at, ended_at FROM radio_session_intervals WHERE participant_id = ?
        UNION ALL
        SELECT channel, seen_at, ? FROM radio_listeners
        WHERE participant_id = ? AND seen_at > ? AND seen_at < ?
        ORDER BY channel, started_at
    """, (participant_id, left_at, participant_id, left_at - EXPIRY_SECONDS, left_at))
    seconds_by_channel = {}
    last_end_by_channel = {}
    for channel, started_at, ended_at in rows:
        # Count overlapping playback of the same channel only once.
        uncovered_start = max(started_at, last_end_by_channel.get(channel, started_at))
        if ended_at > uncovered_start:
            seconds_by_channel[channel] = seconds_by_channel.get(channel, 0) + ended_at - uncovered_start
            last_end_by_channel[channel] = ended_at
    return seconds_by_channel


def active_listeners(conn, *, audible_only=True):
    channels_by_participant = {}
    rows = conn.execute("""
        SELECT participant_id, channel FROM radio_listeners
        WHERE seen_at > ? AND (NOT ? OR audible = 1)
        ORDER BY seen_at DESC, player_id
    """, (time.time() - EXPIRY_SECONDS, audible_only))
    for participant_id, channel in rows:
        if channel in ACTIVE_CHANNELS:
            channels_by_participant.setdefault(participant_id, channel)
    return channels_by_participant


def load_remote_channels(base_url):
    if not base_url:
        return {}
    try:
        parsed = urlsplit(base_url)
    except ValueError:
        return {}
    if parsed.scheme != "https" or not parsed.hostname or parsed.query or parsed.fragment or parsed.username or parsed.password:
        return {}
    base_url = base_url.rstrip("/")
    manifest = json.loads((ASSETS / "media_manifest.json").read_text(encoding="utf-8"))

    def asset_url(path):
        return f"{base_url}/{quote(path)}"

    return {
        key: {
            **info,
            "tracks": [
                {"title": track["title"], "audioUrl": asset_url(track["path"])}
                for track in manifest[key]
            ],
            "coverUrl": asset_url(info["coverFile"]),
            "equalizerUrl": asset_url(f"{key}-equalizer.png"),
        }
        for key, info in ACTIVE_CHANNELS.items()
    }


def render_radio_panel_toggle(mark_url=None):
    component = st.components.v2.component(
        "studyroom_radio_panel_toggle",
        html='<button class="radio-panel-toggle" type="button"></button>',
        js=(ASSETS / "panel_toggle.js").read_text(encoding="utf-8"),
        isolate_styles=False,
    )
    component(
        key="radio_expand_control" if mark_url else "radio_minimize_control",
        data={"markUrl": mark_url},
    )


def render_radio(get_conn, participant_id, channels):
    component = st.components.v2.component(
        "studyroom_radio",
        html=(ASSETS / "player.html").read_text(encoding="utf-8"),
        css=(ASSETS / "player.css").read_text(encoding="utf-8"),
        js=(ASSETS / "player.js").read_text(encoding="utf-8"),
    )

    def report():
        if st.session_state.joined:
            with get_conn() as conn:
                update_listener(conn, participant_id, st.session_state.radio_player.playback)

    component(
        key="radio_player",
        data={"channels": channels, "heartbeatMs": HEARTBEAT_SECONDS * 1000},
        on_playback_change=report,
    )

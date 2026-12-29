import csv
import hmac
import html
import io
import json
import logging
import os
import sqlite3
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from base64 import b64encode
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import regex
import streamlit as st
import streamlit.components.v1 as components

from studyroom_access import (
    ACCESS_DEVICE_TYPES, ACCESS_SOURCES, VISIT_COMPONENT_JS, access_device, access_source,
    fetch_access_usage, init_access_log, save_access_visit, valid_visit_id,
)
from studyroom_hints import HINT_CSS, field_help, mount_help_popovers, render_help
from studyroom_radio import (
    ACTIVE_CHANNELS,
    active_listeners,
    fetch_radio_usage,
    init_radio,
    load_remote_channels,
    render_radio,
    render_radio_panel_toggle,
    summarize_radio_session,
)

APP_TITLE = "StudyRoom"
RADIO_MEDIA_BASE_URL = "https://studyroom-radio-media.yosuke-tsuchiya.workers.dev"
DB_PATH = Path(os.getenv("STUDY_ROOM_DB", "study_room.db"))
PREFERENCES_COOKIE_NAME = "studyroom_preferences"
PRESENCE_TIMEOUT_MINUTES = 3
STATUS_REFRESH_SECONDS = 120
QUICK_JOIN_TIMEOUT_MINUTES = 60
NICKNAME_MAX_WIDTH = 20
COMMENT_MAX_WIDTH = 40
FEEDBACK_MAX_CHARS = 1000
FEEDBACK_COOLDOWN_SECONDS = 30
DISCORD_INVITE_URL = "https://discord.gg/xww5NwxmaM"
JST = timezone(timedelta(hours=9))
ACTIVITY_OPTIONS = [
    "フリールーム",
    "情報基礎A・B",
    "インターネット技術Ⅰ・Ⅱ",
    "データ構造とアルゴリズムⅠ・Ⅱ",
    "実践プログラミングⅠ・Ⅱ",
    "初級セキュアプログラミング",
    "基礎ゼミA・B",
    "資格勉強",
]
DETAIL_OPTIONS = [f"第{i}回" for i in range(1, 9)] + ["その他"]
ROOMS_WITHOUT_LESSONS = {"フリールーム", "資格勉強"}
MOOD_OPTIONS = [
    "動画視聴中",
    "課題に取り組み中",
    "ノート整理中",
    "復習中",
    "小テスト実施中",
    "集中して学習中",
    "ゆっくり学習中",
    "もうひと頑張り",
    "休憩中",
]
DEFAULT_COMMENT = "一緒に学習中"
DEFAULT_AVATAR = "🧑‍💻"
DEFAULT_AVATAR_COLOR = "#f4c76f"
AVATAR_COLOR_OPTIONS = {
    "あたたかい黄": "#f4c76f",
    "若葉グリーン": "#9fd3be",
    "空色ブルー": "#b4d7ee",
    "やわらかピンク": "#f3a79d",
    "ラベンダー": "#c9b8ee",
    "ミント": "#8fd7cf",
    "ライトグレー": "#d6dbe2",
}
AVATAR_COLOR_LABELS_BY_VALUE = {value: label for label, value in AVATAR_COLOR_OPTIONS.items()}
PROHIBITED_AVATAR_CHARS = {"死", "殺", "暴", "犯", "毒", "血", "呪", "虐", "裸", "性", "嬲", "姦", "卍", "💀", "🔪", "🩸", "💣", "🖕"}
DEFAULT_MOOD = "集中して学習中"
DEFAULT_DIFFICULTY = "表示なし"
DIFFICULTY_OPTIONS = ["表示なし", "ふつう", "やさしい", "むずかしい"]
DIFFICULTY_META = {
    "やさしい": {"score": 1, "label": "やさしい", "class": "easy"},
    "ふつう": {"score": 2, "label": "ふつう", "class": "normal"},
    "むずかしい": {"score": 3, "label": "むずかしめ", "class": "hard"},
}
UNDERSTANDING_OPTIONS = [
    ("understood", "🙂 理解できた"),
    ("normal", "😐 普通"),
    ("difficult", "😵 難しかった"),
]
UNDERSTANDING_LABELS = dict(UNDERSTANDING_OPTIONS)
QUICK_JOIN_NICKNAME = "匿名学生さん"
QUICK_JOIN_AVATAR = "📖"
LESSON_VIEWING_LABEL = "授業ページ閲覧中"
LESSON_VIEWING_AVATAR = "📖"
QUICK_JOIN_COMMENT = DEFAULT_COMMENT
QUICK_JOIN_MOOD = DEFAULT_MOOD
QUICK_JOIN_DIFFICULTY = "表示なし"
UNCHECKED_PRESENCE_POLL_INTERVAL_SECONDS = 10
QUICK_COURSE_CODES = {
    "free-room": "フリールーム",
    "info-basic": "情報基礎A・B",
    "internet-tech": "インターネット技術Ⅰ・Ⅱ",
    "data-algorithms": "データ構造とアルゴリズムⅠ・Ⅱ",
    "programming": "実践プログラミングⅠ・Ⅱ",
    "secure-programming": "初級セキュアプログラミング",
    "seminar": "基礎ゼミA・B",
    "certification": "資格勉強",
    "other": "フリールーム",
}

st.set_page_config(
    page_title=APP_TITLE,
    page_icon="data:image/png;base64," + b64encode(
        (Path(__file__).with_name("static") / "studyroom-favicon.png").read_bytes()
    ).decode("ascii"),
    layout="wide",
)

CUSTOM_CSS = """
<style>
.stApp {
    background: #fffdf7;
    color: #2f241b;
}
header[data-testid="stHeader"] {
    background: #fffdf7;
}
.stApp h1,
.stApp h2,
.stApp h3,
.stApp p,
.stApp li,
.stApp label,
.stApp [data-testid="stMarkdownContainer"],
[data-testid="stSidebar"],
[data-testid="stSidebar"] label,
[data-testid="stSidebar"] p,
[data-testid="stSidebar"] [data-testid="stMarkdownContainer"] {
    color: #2f241b;
}
[data-testid="stSidebar"] input,
[data-testid="stSidebar"] textarea,
[data-testid="stSidebar"] [data-baseweb="select"] > div {
    background: #fffdf7;
    color: #2f241b;
}
[data-testid="stSidebar"] input::placeholder,
[data-testid="stSidebar"] textarea::placeholder {
    color: #8a735c;
}
.block-container {padding-top: 2rem; padding-bottom: 3rem;}
[data-testid="stSidebar"] {
    background:
        repeating-linear-gradient(90deg, rgba(139,96,54,.045) 0 1px, transparent 1px 34px),
        #fff8ea;
}
[data-testid="stSidebar"] .block-container {
    padding-top: .9rem;
}
.sidebar-brand {
    position: relative;
    margin: .1rem 0 .85rem 0;
    padding: 12px 13px 13px 13px;
    border: 1px solid rgba(139,96,54,.28);
    border-radius: 10px;
    background:
        linear-gradient(180deg, rgba(255,255,255,.16), rgba(104,68,32,.10)),
        linear-gradient(90deg, #c8945d, #e2bc84 42%, #c2874d);
    box-shadow:
        inset 0 1px 0 rgba(255,255,255,.36),
        0 6px 14px rgba(91,62,35,.12);
    color: #3f2b1a;
}
.sidebar-brand h1 {
    font-size: 2.05rem;
    margin: 0;
    line-height: 1;
    font-weight: 800;
    letter-spacing: 0;
    text-shadow: 0 1px 0 rgba(255,255,255,.30);
}
.sidebar-brand p {
    margin: .35rem 0 0 0;
    opacity: .82;
    font-size: .88rem;
}
.st-key-sidebar_studyroom_brand {
    position: relative;
    margin: .1rem 0 .85rem;
    padding: .6rem .35rem .7rem;
    border: 1px solid #725643;
    border-radius: 10px;
    background: #412f22;
    box-shadow: 0 2px 4px #62482912;
    text-align: center;
}
.st-key-sidebar_studyroom_brand:has(details[open]) {
    border-color: #b89a72;
    background: #e8d2b0;
}
.st-key-sidebar_studyroom_brand summary {
    display: block;
    cursor: pointer;
    list-style: none;
    border-radius: 6px;
}
.st-key-sidebar_studyroom_brand summary::-webkit-details-marker {
    display: none;
}
.st-key-sidebar_studyroom_brand summary:focus-visible {
    outline: 2px solid #b89a72;
    outline-offset: 1px;
}
.st-key-sidebar_studyroom_brand h1 {
    margin: 0;
    padding: 0;
}
.st-key-sidebar_studyroom_brand img {
    display: block;
    width: 100%;
    height: auto;
    aspect-ratio: 4 / 1;
    object-fit: cover;
    object-position: center 54%;
}
.st-key-sidebar_studyroom_brand .brand-logo-mocha {
    position: relative;
    display: block;
    aspect-ratio: 4 / 1;
}
.brand-logo-mocha::before,
.brand-logo-mocha::after {
    content: "";
    position: absolute;
    inset: 0;
}
/* The cut points align with the artwork's icon and the Study/Room boundary. */
.brand-logo-mocha::before {
    background: var(--brand-bubble-art) center 54% / cover no-repeat;
    mask: var(--brand-mocha-art) center 54% / cover no-repeat;
    clip-path: inset(0 70% 0 0);
}
.brand-logo-mocha::after {
    background: linear-gradient(90deg, #ffe094 0 61.6%, #ebb858 61.6% 100%);
    mask: var(--brand-mocha-art) center 54% / cover no-repeat;
    clip-path: inset(0 0 0 30%);
}
.st-key-sidebar_studyroom_brand details:not([open]) .brand-logo-white,
.st-key-sidebar_studyroom_brand details[open] .brand-logo-mocha {
    display: none;
}
.st-key-sidebar_studyroom_brand p {
    margin: .15rem 0 0;
    font-size: .8rem;
}
.st-key-sidebar_studyroom_brand:has(details:not([open])) p {
    color: #ceb99c;
}
.sidebar-notice {
    border: 1px solid rgba(139,96,54,.20);
    border-radius: 8px;
    padding: 9px 10px;
    margin: .75rem 0 1rem 0;
    background:
        linear-gradient(180deg, rgba(255,255,255,.78), rgba(255,252,244,.84)),
        #fffdf7;
    font-size: .78rem;
    line-height: 1.45;
    box-shadow: 0 2px 8px rgba(91,62,35,.06);
}
.sidebar-notice strong {
    display: block;
    font-size: .82rem;
    margin-bottom: 2px;
    color: #6f4a27;
}
.st-key-sidebar_profile_panel [data-testid="stForm"] {
    background-color: #ede4d7;
    border-color: #d2c3ae;
}
.st-key-sidebar_avatar :is([data-testid="stTextInputRootElement"], [data-baseweb="input"]) {
    max-width: 3rem;
}
.st-key-sidebar_avatar input {
    padding-inline: .25rem;
    text-align: center;
}
[data-testid="stSidebar"] .stButton > button,
[data-testid="stSidebar"] [data-testid="stFormSubmitButton"] button,
[data-testid="stSidebar"] [data-testid="stLinkButton"] a {
    border: 1px solid rgba(120,76,35,.34) !important;
    border-radius: 8px !important;
    background:
        linear-gradient(180deg, #f4d5a7, #d79d63) !important;
    color: #4f3219 !important;
    font-weight: 700 !important;
    box-shadow:
        inset 0 1px 0 rgba(255,255,255,.28),
        0 3px 8px rgba(91,62,35,.14) !important;
    opacity: 1 !important;
}
[data-testid="stSidebar"] .stButton > button:hover,
[data-testid="stSidebar"] [data-testid="stFormSubmitButton"] button:hover,
[data-testid="stSidebar"] [data-testid="stLinkButton"] a:hover {
    border-color: rgba(104,64,28,.45) !important;
    background:
        linear-gradient(180deg, #f8dfb9, #c9894f) !important;
    color: #3f2915 !important;
    opacity: 1 !important;
}
[data-testid="stSidebar"] .stButton > button:active,
[data-testid="stSidebar"] [data-testid="stFormSubmitButton"] button:active,
[data-testid="stSidebar"] [data-testid="stLinkButton"] a:active {
    transform: translateY(1px);
    box-shadow:
        inset 0 1px 3px rgba(69,42,20,.22),
        0 1px 4px rgba(91,62,35,.10) !important;
}
[data-testid="stSidebar"] .stButton > button[kind="secondary"] {
    border-color: rgba(137,54,43,.36) !important;
    background:
        linear-gradient(180deg, #f0c0ad, #cf7e6f) !important;
    color: #4b241e !important;
}
[data-testid="stSidebar"] .stButton > button[kind="secondary"]:hover {
    border-color: rgba(122,43,34,.46) !important;
    background:
        linear-gradient(180deg, #f5cab9, #bc6e61) !important;
    color: #3f1f1a !important;
    opacity: 1 !important;
}
.st-key-sidebar_exit .stButton {
    padding-top: .75rem;
}
:is(.st-key-join_action, [data-testid="stSidebar"] .st-key-sidebar_exit) button[kind] {
    border: 1px solid #ad7367 !important;
    border-radius: 8px !important;
    background: linear-gradient(180deg, #f0c0ad, #d39787) !important;
    color: #40201b !important;
    font-weight: 700 !important;
    box-shadow: none !important;
}
:is(.st-key-join_action, [data-testid="stSidebar"] .st-key-sidebar_exit) button[kind] p {
    color: #40201b !important;
}
:is(.st-key-join_action, [data-testid="stSidebar"] .st-key-sidebar_exit) button[kind]:hover {
    background: linear-gradient(180deg, #f5cab9, #ce8a79) !important;
}
.st-key-join_panel [data-testid="stForm"] {
    padding: clamp(1rem, 3vw, 1.75rem);
    border: 1px solid rgba(166, 124, 82, .14);
    border-radius: 16px;
    background: linear-gradient(145deg, #fffcf6, #fcf6ec);
    box-shadow: 0 2px 8px rgba(94, 60, 31, .03);
}
.st-key-join_panel h3 {
    border-inline-start: 3px solid #c98071;
    padding-inline-start: .7rem;
    color: #4d3323;
}
.st-key-join_panel [data-baseweb="input"],
.st-key-join_panel [data-baseweb="select"] > div {
    background-color: #fffdf8;
}
.st-key-join_fields {
    margin-inline: auto;
}
.st-key-join_action {
    padding-top: .25rem;
}
@media (max-width: 600px) {
    .st-key-join_fields [data-testid="stHorizontalBlock"] {
        flex-direction: column;
        gap: .75rem;
    }
    .st-key-join_fields [data-testid="stColumn"] {
        width: 100%;
        flex: auto;
    }
}
[data-testid="stSidebar"] [data-testid="stExpander"] details {
    border: 1px solid rgba(139,96,54,.20);
    border-radius: 8px;
    background:
        linear-gradient(180deg, rgba(242,222,190,.78), rgba(232,207,170,.82)),
        #ead3ac;
    box-shadow: 0 2px 8px rgba(91,62,35,.06);
}
[data-testid="stSidebar"] [data-testid="stExpander"] summary {
    color: #5d3b20;
    font-weight: 700;
    opacity: 1;
}
[data-testid="stSidebar"] [data-testid="stExpander"] summary:hover {
    color: #4a2f1a;
    background: rgba(232,200,159,.20);
    opacity: 1;
}
[data-testid="stSidebar"] [data-testid="stAlert"] {
    border: 1px solid rgba(77,145,103,.34);
    border-radius: 8px;
    background: #e4f5df;
    color: #264b32;
    box-shadow: 0 2px 8px rgba(91,62,35,.06);
}
[data-testid="stSidebar"] [data-testid="stAlert"] * {
    color: inherit;
}
[data-testid="InputInstructions"] {
    display: none;
}
.study-summary {
    border: 1px solid rgba(77,145,103,.34);
    border-radius: 8px;
    padding: 9px 10px;
    margin: .75rem 0 1rem 0;
    background: #e4f5df;
    color: #264b32;
    font-size: .78rem;
    line-height: 1.45;
    box-shadow: 0 2px 8px rgba(91,62,35,.06);
}
.study-summary strong {
    display:block;
    font-size:.86rem;
    margin-bottom:3px;
}
.study-summary ul {
    margin: 6px 0 0 1.1rem;
    padding: 0;
}
.study-summary li {
    margin: 2px 0;
}
.study-summary ul.study-summary-radio {
    margin-left: 0;
    list-style: none;
}
.study-summary-radio li {
    display: grid;
    grid-template-columns: 1.125rem minmax(0, 1fr);
    align-items: start;
    gap: .375rem;
}
.study-summary-radio-icon {
    text-align: center;
}
.quick-checkin {
    border: 1px solid rgba(139,96,54,.24);
    border-radius: 12px;
    padding: 0 16px 16px 16px;
    margin-bottom: 16px;
    background:
        linear-gradient(180deg, rgba(255,255,255,.80), rgba(255,248,235,.90)),
        #fff8ea;
    box-shadow: 0 10px 24px rgba(91,62,35,.10);
    color: #2f241b;
}
.quick-page-spacer {
    height: 1.2rem;
}
.quick-checkin h2 {
    margin: 0 -16px 12px -16px;
    padding: 12px 16px;
    border-radius: 12px 12px 0 0;
    border-bottom: 1px solid rgba(139,96,54,.22);
    background:
        linear-gradient(180deg, rgba(255,255,255,.16), rgba(104,68,32,.10)),
        linear-gradient(90deg, #c8945d, #e2bc84 42%, #c2874d);
    color: #3f2b1a;
    font-size: 1.4rem;
    line-height: 1.25;
    text-shadow: 0 1px 0 rgba(255,255,255,.30);
}
.quick-checkin p {
    margin: 6px 0;
    line-height: 1.5;
    color: #4f3825;
}
.quick-main-page-prompt {
    margin-top: 14px !important;
}
.quick-main-page-prompt span {
    display: block;
}
.quick-checkin-subject {
    font-size: 1.65rem;
    font-weight: 800;
    line-height: 1.25;
    margin: 10px 0 8px 0;
    color: #2f241b;
}
.quick-stats {
    display:grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 8px;
    margin: 12px 0;
}
.quick-recent-title {
    margin: 14px 0 6px 0;
    font-size: .9rem;
    font-weight: 700;
    color: #6f4a27;
}
.quick-recent-stats {
    display:grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 8px;
    margin: 6px 0 12px 0;
}
.quick-stat {
    border: 1px solid rgba(139,96,54,.20);
    border-radius: 8px;
    padding: 10px;
    background:
        linear-gradient(180deg, rgba(255,255,255,.82), rgba(255,249,238,.88)),
        #fffaf0;
    color: #2f241b;
    box-shadow: 0 2px 8px rgba(91,62,35,.06);
}
.quick-stat-label {
    font-size: .78rem;
    color: #7a5a3a;
}
.quick-stat-value {
    font-size: 1.35rem;
    font-weight: 800;
    line-height: 1.2;
    margin-top: 2px;
    color: #4d321d;
}
.quick-link {
    display:inline-block;
    margin-top: 8px;
    border: 1px solid rgba(120,76,35,.34);
    border-radius: 8px;
    padding: 8px 13px;
    background: linear-gradient(180deg, #c9955d, #a86f38);
    color: #fffaf0 !important;
    font-weight: 700;
    text-decoration: none !important;
    box-shadow: inset 0 1px 0 rgba(255,255,255,.28), 0 3px 8px rgba(91,62,35,.14);
}
.quick-link:hover {
    background: linear-gradient(180deg, #d1a06c, #99602f);
    color: #fffaf0 !important;
}
@media (max-width: 640px) {
    .quick-stats {grid-template-columns: 1fr;}
    .quick-recent-stats {grid-template-columns: 1fr;}
}
.sidebar-stats {
    display:grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 6px;
    margin: .75rem 0 1rem 0;
}
.sidebar-stat {
    border: 1px solid rgba(139,96,54,.22);
    border-radius: 8px;
    padding: 7px 6px;
    background:
        linear-gradient(180deg, rgba(255,255,255,.80), rgba(255,249,238,.86)),
        #fffaf0;
    box-shadow: 0 2px 7px rgba(91,62,35,.07);
}
.sidebar-stat-label {
    font-size: .68rem;
    color: #7a5a3a;
    line-height: 1.2;
}
.sidebar-stat-value {
    font-size: 1.05rem;
    font-weight: 700;
    line-height: 1.25;
    margin-top: 2px;
    color: #4d321d;
}
.sidebar-credit {
    color: #8a735c;
    font-size: .74rem;
    margin-top: 1.25rem;
    text-align: center;
}
.room-card {
    position: relative;
    z-index: 0;
    border: 1px solid rgba(135,92,52,.45);
    border-radius: 10px 10px 8px 8px;
    padding: 0;
    margin-bottom: 0;
    background: #fffaf2;
    min-height: 108px;
    box-shadow:
        5px 7px 0 rgba(120,76,38,.18),
        0 12px 18px rgba(75,48,24,.16),
        inset -2px 0 0 rgba(120,76,38,.16),
        inset 0 -4px 0 rgba(120,76,38,.18);
    color: #24303f;
}
.room-card::before,
.room-card::after {
    content: "";
    position: absolute;
    bottom: -11px;
    width: 9px;
    height: 16px;
    border-radius: 999px;
    background:
        linear-gradient(90deg, #6f7680 0%, #a9b0b8 32%, #c8cdd3 48%, #8e98a3 74%, #626b75 100%);
    box-shadow:
        0 2px 3px rgba(52,64,84,.18),
        inset 0 -2px 0 rgba(52,64,84,.18);
    opacity: .72;
    z-index: -1;
}
.room-card::before {
    left: 24px;
}
.room-card::after {
    right: 24px;
}
.room-card.quick-checkin-card {
    border-color: rgba(102,112,133,.46);
    background: #f6f7f9;
    box-shadow:
        5px 7px 0 rgba(102,112,133,.14),
        0 12px 18px rgba(52,64,84,.12),
        inset -2px 0 0 rgba(102,112,133,.14),
        inset 0 -4px 0 rgba(102,112,133,.12);
}
.desk-surface {
    border-radius: 0 0 8px 8px;
    padding: 8px 9px 10px 9px;
    background:
        linear-gradient(180deg, rgba(255,255,255,.10), rgba(0,0,0,.06)),
        #cf8847;
    border-top: 6px solid #bd7433;
}
.quick-checkin-card .desk-surface {
    background:
        linear-gradient(180deg, rgba(255,255,255,.12), rgba(0,0,0,.06)),
        #7f8790;
    border-top-color: #667085;
}
.seat-note {
    box-sizing: border-box;
    height: 58px;
    padding: 7px 9px 6px 9px;
    background: #fffaf2;
    border-radius: 8px 8px 0 0;
    border-bottom: 1px solid rgba(135,92,52,.16);
}
.quick-checkin-card .seat-note {
    background: #f2f2ef;
}
.avatar {
    position: relative;
    font-size: 1.32rem;
    width: 34px;
    height: 34px;
    min-width: 34px;
    flex: 0 0 34px;
    display:flex;
    align-items:center;
    justify-content:center;
    border-radius: 50%;
    background: #fff7df;
    border: 2px solid rgba(143,96,45,.30);
    box-shadow: 0 2px 0 rgba(143,96,45,.18);
    color: #24303f;
}
.you-badge {
    position: absolute;
    left: 50%;
    bottom: -7px;
    transform: translateX(-50%);
    border: 1px solid rgba(181,118,32,.40);
    border-radius: 999px;
    padding: 0 4px;
    background: #fff1c6;
    color: #8a4b0f;
    font-size: .48rem;
    font-weight: 800;
    line-height: 1.25;
    white-space: nowrap;
    box-shadow: 0 1px 2px rgba(16,24,40,.12);
}
.quick-checkin-card .avatar {
    background: #e7e5df;
    border-color: rgba(92,88,80,.30);
    box-shadow: 0 2px 0 rgba(92,88,80,.14);
}
.card-top {
    display:flex;
    align-items:center;
    gap: 8px;
    height: 100%;
    min-width: 0;
}
.room-card:not(.quick-checkin-card) .avatar {
    margin-inline-start: 6px;
}
.lesson-viewing-avatar {
    font-family: "Apple Color Emoji", "Segoe UI Emoji", "Noto Color Emoji", sans-serif;
}
.radio-channel-badge {
    position: absolute;
    inset-block-start: -8px;
    inset-inline-start: -13px;
    z-index: 1;
    display: inline-grid;
    place-items: center;
    width: 22px;
    height: 22px;
    border: 1px solid #d5b477;
    border-radius: 50%;
    background: #fcf0d2;
    box-shadow: 0 2px 4px rgba(103, 70, 32, .16);
    font-size: .9rem;
    line-height: 1;
}
.profile-comment {
    position: relative;
    z-index: 1;
    min-width: 0;
    box-sizing: border-box;
    height: 2.55rem;
    display: flex;
    align-items: center;
    font-size: .64rem;
    line-height: 1.3;
    color: #2f241b;
    background: #fffaf2;
    border: 1px solid rgba(101,63,29,.22);
    border-radius: 11px;
    padding: 5px 7px;
    margin-bottom: 6px;
    box-shadow: 0 2px 0 rgba(101,63,29,.10);
    overflow-wrap: anywhere;
    overflow: visible;
}
.profile-comment::before {
    content: "";
    position: absolute;
    left: 15px;
    top: -8px;
    width: 0;
    height: 0;
    border-left: 7px solid transparent;
    border-right: 7px solid transparent;
    border-bottom: 8px solid #fffaf2;
    z-index: 2;
    filter: drop-shadow(0 -1px 0 rgba(101,63,29,.16));
}
.quick-checkin-card .profile-comment {
    background: #f2f2ef;
}
.quick-checkin-card .profile-comment::before {
    border-bottom-color: #f2f2ef;
}
.participant-name {
    margin: 0;
    padding: 0;
    font-size: .76rem;
    line-height: 1.25;
    color: #241a12;
    text-align: left;
    min-width: 0;
    flex: 1 1 auto;
    overflow-wrap: anywhere;
}
.participant-name strong {
    display: block;
    white-space: normal;
}
.participant-detail {
    font-size: .76rem;
    line-height: 1.25;
    color: #344054;
    min-width: 0;
    overflow-wrap: anywhere;
}
.desk-info-row {
    display: grid;
    grid-template-columns: 1.15rem minmax(0, 1fr);
    align-items: center;
    column-gap: 2px;
    color: #fff8e8;
    font-size: .72rem;
    line-height: 1.25;
    opacity: .96;
    text-shadow: 0 1px 0 rgba(70,38,16,.28);
    min-height: 1.1rem;
}
.desk-info-icon {
    width: 1.15rem;
    text-align: center;
    font-size: .74rem;
    line-height: 1;
}
.desk-info-text {
    min-width: 0;
    overflow-wrap: anywhere;
}
.desk-info-line {
    display: flex;
    align-items: center;
    gap: 4px;
    flex-wrap: wrap;
    min-height: 1.1rem;
}
.desk-line {
    display: none;
}
.small-muted {color: #475467; opacity:.78; font-size:.72rem; line-height:1.25;}
.desk-surface .small-muted,
.desk-surface .participant-detail {
    color: #fff8e8;
    opacity: .96;
    text-shadow: 0 1px 0 rgba(70,38,16,.28);
}
.card-meta-row {
    display:block;
    margin-top: 4px;
}
.card-difficulty {
    display:inline-block;
    flex: 0 0 auto;
    border: 1px solid rgba(128,128,128,.22);
    border-radius: 999px;
    padding: 1px 5px;
    font-size: .58rem;
    font-weight: 700;
    line-height: 1.25;
}
.card-difficulty.placeholder {
    visibility: hidden;
}
.card-difficulty.easy {
    color: #067647;
    background: #d9f8e8;
    border-color: rgba(18,183,106,.30);
}
.card-difficulty.normal {
    color: #175cd3;
    background: #dceaff;
    border-color: rgba(47,113,244,.26);
}
.card-difficulty.hard {
    color: #b42318;
    background: #ffe1de;
    border-color: rgba(240,68,56,.28);
}
.st-key-current_classroom {
    padding-top: 14px;
    margin: 18px 0 18px 0;
}
.activity-room-header {
    border: 1px solid rgba(128,128,128,.22);
    border-radius: 12px;
    padding: 12px 14px;
    margin-top: 16px;
    background: rgba(128,128,128,.035);
}
[data-testid="stMain"] [data-testid="stExpander"] details {
    border: 1px solid rgba(115,88,55,.28);
    border-radius: 14px;
    overflow: hidden;
    background:
        linear-gradient(180deg, rgba(238,225,202,.72), rgba(221,203,173,.82)),
        repeating-linear-gradient(90deg, rgba(255,255,255,.22) 0 1px, transparent 1px 42px);
    box-shadow: 0 8px 18px rgba(82,61,38,.10);
}
[data-testid="stMain"] [data-testid="stExpander"] summary {
    min-height: 46px;
    border-left: 12px solid #8c6036;
    background:
        linear-gradient(90deg, #b98248 0 16px, #e7c793 16px 18px, #f3dfbd 18px),
        #f3dfbd;
    color: #3b2a1b;
    font-weight: 700;
}
[data-testid="stMain"] [data-testid="stExpander"] summary:hover {
    background:
        linear-gradient(90deg, #a8733d 0 16px, #e7c793 16px 18px, #f7e7ca 18px),
        #f7e7ca;
}
[data-testid="stMain"] [data-testid="stExpander"] details:has(.st-key-empty_room_list) {
    border: 1px solid rgba(152,162,179,.24);
    border-radius: 12px;
    background: linear-gradient(180deg, rgba(248,250,252,.86), rgba(238,242,247,.88));
    box-shadow: 0 6px 14px rgba(52,64,84,.08);
}
[data-testid="stMain"] [data-testid="stExpander"] details:has(.st-key-empty_room_list) summary {
    min-height: 42px;
    border-left: 8px solid #a8733d;
    background: #f3dfbd;
    color: #3b2a1b;
    font-weight: 650;
}
[data-testid="stMain"] [data-testid="stExpander"] details:has(.st-key-empty_room_list) summary:hover {
    background: #f7e7ca;
}
.st-key-empty_room_list button[kind] {
    border-color: #cbd5e1;
    border-radius: 8px;
    background: #f8fafc;
    color: #475467;
}
.st-key-empty_room_list button p {
    color: #475467;
    font-size: .85rem;
}
.st-key-empty_room_list button:disabled {
    opacity: 1;
}
.st-key-empty_room_list button:enabled:hover {
    border-color: #94a3b8;
    background: #e9eff6;
}
[data-testid="stMain"] :is(.st-key-current_classroom, details:has(.room-desk-area)) {
    border: 1px solid rgba(115,88,55,.28);
    border-radius: 14px;
    overflow: hidden;
    background: #f6efe1;
    box-shadow: 0 8px 18px rgba(82,61,38,.10);
}
[data-testid="stMain"] details:has(.room-desk-area) > summary {
    padding-block-end: .75rem;
    border-radius: 0;
}
[data-testid="stMain"] details:has(.room-desk-area) > [data-testid="stExpanderDetails"] {
    border-top: 0;
    padding: 0;
}
[data-testid="stMain"] details:has([class*="st-key-occupied_room_action_"]) {
    position: relative;
    anchor-scope: --occupied-room-summary;
}
[data-testid="stMain"] details:has([class*="st-key-occupied_room_action_"]) > summary {
    anchor-name: --occupied-room-summary;
    padding-inline-end: 8.25rem;
}
[data-testid="stMain"] details:has([class*="st-key-occupied_room_action_"]) > summary strong {
    line-height: 2.125rem;
}
[data-testid="stMain"] details [data-testid="stLayoutWrapper"]:has(> [class*="st-key-occupied_room_action_"]) {
    position: absolute;
    top: 1.875rem;
    top: anchor(--occupied-room-summary 50%, 1.875rem);
    inset-inline-end: .75rem;
    transform: translateY(-50%);
    width: max-content;
    z-index: 2;
}
[class*="st-key-occupied_room_action_"] button {
    min-height: 2rem;
    padding: .25rem .6rem;
}
[class*="st-key-occupied_room_action_"] button p {
    font-size: .8rem;
}
[class*="st-key-occupied_room_action_"] button:hover {
    border-color: #72818c;
    background: #e7edf1;
    color: #2f424f;
}
.room-desk-area {
    --room-desk-columns: 3;
    --room-desk-max-width: 180px;
    --room-column-gap: 10px;
    --room-inline-padding: 16px;
    container: room-desks / inline-size;
    isolation: isolate;
    overflow: hidden;
    padding-inline: var(--room-inline-padding);
    border-top: 1px solid #c9ac80;
}
.st-key-current_classroom .room-desk-area {
    border-top-color: transparent;
}
.room-seat {
    --room-row-width: calc(100cqw + 2 * var(--room-inline-padding));
    position: relative;
    display: flex;
    min-width: 0;
    padding: 9px 0 26px;
}
.room-seat > .room-card {
    width: 100%;
    min-width: 0;
}
.room-seat::before,
.room-seat::after {
    content: var(--room-row-decoration, none);
    position: absolute;
    pointer-events: none;
    z-index: -1;
}
/* The first seat paints the full row, including empty spaces in the last row. */
.room-seat::before {
    inset-block: 0;
    inset-inline-start: calc(-1 * var(--room-inline-padding));
    width: var(--room-row-width);
    background:
        repeating-linear-gradient(90deg, rgba(116,78,39,.16) 0 1px, transparent 1px 72px) left bottom / 100% 44px no-repeat,
        linear-gradient(180deg, #e8d6b8, #d2b58a) left bottom / 100% 44px no-repeat,
        #faf4e6;
    box-shadow: inset 0 -1px 0 rgba(120,76,38,.20);
}
.room-seat::after {
    top: 18px;
    inset-inline-start: calc(18px - var(--room-inline-padding));
    width: calc(var(--room-row-width) - 36px);
    height: 112px;
    background:
        linear-gradient(90deg, transparent 0 4px, rgba(199,207,216,.92) 4px 124px, transparent 124px),
        linear-gradient(90deg, transparent 0 4px, rgba(174,150,118,.34) 4px 124px, transparent 124px),
        linear-gradient(90deg, rgba(185,196,207,.90) 0 4px, transparent 4px 60px, rgba(185,196,207,.72) 60px 64px, transparent 64px 120px, rgba(185,196,207,.90) 120px 124px, transparent 124px),
        linear-gradient(90deg, transparent 0 4px, rgba(185,196,207,.70) 4px 124px, transparent 124px),
        linear-gradient(115deg, transparent 0 12%, rgba(255,255,255,.38) 12% 18%, transparent 18% 32%, rgba(255,255,255,.26) 32% 38%, transparent 38%),
        radial-gradient(circle at 12% 14%, rgba(255,255,255,.32), transparent 18%),
        linear-gradient(90deg, transparent 0 4px, rgba(222,240,248,.70) 4px 60px, rgba(255,255,255,.38) 60px 68px, rgba(222,240,248,.58) 68px 120px, transparent 120px);
    background-repeat: repeat-x;
    background-size: 158px 6px, 158px 8px, 158px 112px, 158px 4px, 158px 112px, 158px 112px, 158px 112px;
    background-position: 0 0, 0 104px, 0 0, 0 51px, 0 0, 0 0, 0 0;
    filter: drop-shadow(0 8px 12px rgba(73,63,50,.08));
}
.room-heading {
    display: grid;
    gap: 6px;
    min-width: 0;
}
.st-key-current_board {
    display: grid;
    grid-template-columns: minmax(0, 1fr);
    align-items: end;
    padding: 10px 12px;
    border: 6px solid #a67c52;
    border-radius: 12px;
    background:
        linear-gradient(180deg, rgba(255,255,255,.08), rgba(0,0,0,.06)),
        #295f4e;
    box-shadow: inset 0 0 0 1px rgba(255,255,255,.18), 0 5px 0 rgba(96,64,35,.22);
    color: #fff8dc;
}
.st-key-current_board:has(.st-key-current_board_action) {
    grid-template-columns: minmax(0, 1fr) auto;
}
.st-key-current_board_action button {
    background: #f3eddb;
    border-color: #e1d7b9;
    color: #284a3d;
    font-weight: 650;
    min-height: 2rem;
    padding: .25rem .65rem;
    white-space: nowrap;
}
.st-key-current_board_action button p {
    font-size: .8rem;
    color: #284a3d;
}
.st-key-current_board_action button:hover {
    background: #fff8df;
    color: #284a3d;
}
.room-heading h3 {
    margin:0;
    padding: 12px 0 8px;
    font-size:1.08rem;
    color: #fff8dc;
    text-shadow: 0 1px 0 rgba(0,0,0,.18);
}
.room-count {
    border: 1px solid rgba(255,255,255,.28);
    border-radius: 999px;
    padding: 2px 10px;
    font-size: .82rem;
    background: rgba(255,255,255,.14);
    color: #fff8dc;
    white-space: nowrap;
}
.room-counts {
    display: flex;
    flex-wrap: wrap;
    gap: 4px;
    min-width: 0;
}
.room-tag {
    border-radius: 999px;
    padding: 2px 9px;
    font-size: .78rem;
    background: rgba(255,255,255,.13);
    color: #fff8dc;
    white-space: nowrap;
}
.room-tag.recent {
    background: rgba(255,255,255,.10);
    color: #e6f5ee;
}
.room-members {
    display:grid;
    grid-template-columns: repeat(var(--room-desk-columns), minmax(0, var(--room-desk-max-width)));
    justify-content: start;
    column-gap: var(--room-column-gap);
    margin: 0;
}
.st-key-current_classroom_controls {
    padding: 0 16px 8px;
}
.st-key-current_lesson_picker {
    margin-top: .75rem;
    padding-bottom: .5rem;
}
@media (width > 760px) {
    .room-seat:nth-child(3n + 1) { --room-row-decoration: ""; }
}
@media (380px < width <= 760px) {
    .room-desk-area { --room-desk-columns: 2; }
    .room-seat:nth-child(2n + 1) { --room-row-decoration: ""; }
}
@media (max-width: 760px) {
    .room-heading h3 {
        font-size: 1rem;
        line-height: 1.35;
        overflow-wrap: anywhere;
    }
}
@media (max-width: 380px) {
    .room-desk-area { --room-desk-columns: 1; }
    .room-seat { --room-row-decoration: ""; }
}
@container room-desks (750px <= width < 940px) {
    .room-members { --room-desk-columns: 4; }
    .room-members > .room-seat:not(:nth-child(4n + 1)) { --room-row-decoration: none; }
    .room-members > .room-seat:nth-child(4n + 1) { --room-row-decoration: ""; }
}
@container room-desks (width >= 940px) {
    .room-members { --room-desk-columns: 5; }
    .room-members > .room-seat:not(:nth-child(5n + 1)) { --room-row-decoration: none; }
    .room-members > .room-seat:nth-child(5n + 1) { --room-row-decoration: ""; }
}
@supports (opacity: calc(1px / 1px)) and (opacity: mod(1, 2)) and (opacity: round(down, 1, 1)) {
    .room-members {
        /* Fit up to three smaller desks first. Additional columns need a full-width desk. */
        /* Allow for container-unit rounding when a desk fits exactly. */
        --room-width-with-gap: calc(100cqw + var(--room-column-gap) + .001px);
        --room-compact-slot: calc(150px + var(--room-column-gap));
        --room-full-slot: calc(var(--room-desk-max-width) + var(--room-column-gap));
        --room-compact-columns: clamp(1, round(down, calc(var(--room-width-with-gap) / var(--room-compact-slot)), 1), 3);
        --room-full-columns: round(down, calc(var(--room-width-with-gap) / var(--room-full-slot)), 1);
        --room-desk-columns: max(var(--room-compact-columns), var(--room-full-columns));
    }
    .room-seat::before,
    .room-seat::after {
        content: "";
        opacity: calc(1 - min(1, mod(var(--room-seat-index), var(--room-desk-columns))));
    }
}
.st-key-radio_rooms_layout .room-heading h3,
[data-testid="stMain"] details:has(.room-desk-area) > summary strong {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
}
[data-testid="stMain"] details:has(.room-desk-area) > summary p {
    font-size: .78rem;
    line-height: 1.4;
}
[data-testid="stMain"] details:has(.room-desk-area) > summary strong {
    display: block;
    margin-bottom: 2px;
    font-size: 1rem;
}
@media (max-width: 600px) {
    .st-key-radio_rooms_layout .room-heading h3,
    [data-testid="stMain"] details:has(.room-desk-area) > summary strong {
        white-space: normal;
        overflow-wrap: anywhere;
    }
    [data-testid="stMain"] details:has([class*="st-key-occupied_room_action_"]) > summary {
        padding-inline-end: .75rem;
    }
    [data-testid="stMain"] details:has([class*="st-key-occupied_room_action_"]) > summary strong {
        line-height: 1.35;
    }
    [data-testid="stMain"] details [data-testid="stLayoutWrapper"]:has(> [class*="st-key-occupied_room_action_"]) {
        position: static;
        transform: none;
        margin: .5rem .75rem .5rem auto;
    }
}
@media (max-width: 480px) {
    .st-key-current_board:has(.st-key-current_board_action) {
        grid-template-columns: minmax(0, 1fr);
        gap: 6px;
    }
    .st-key-current_board > [data-testid="stLayoutWrapper"]:has(.st-key-current_board_action) {
        justify-self: end;
    }
    .st-key-radio_rooms_layout .room-heading h3,
    [data-testid="stMain"] details:has(.room-desk-area) > summary strong {
        font-size: clamp(.8rem, 3.8vw, 1rem);
    }
    .st-key-radio_rooms_layout .room-counts > span {
        padding-inline: 4px;
        font-size: .72rem;
    }
}
@media (max-width: 380px) {
    .st-key-current_classroom_controls {
        padding-inline: 10px;
    }
    .room-desk-area {
        --room-inline-padding: 10px;
    }
    .st-key-radio_rooms_layout .st-key-current_board {
        padding-inline: 8px;
    }
}
.st-key-radio_main_panel {
    border-color: #ddcdae;
    border-radius: 16px;
    background: radial-gradient(ellipse at top, #fffdf7 0%, #f9f1e1 82%);
    box-shadow: 0 3px 10px rgba(83, 61, 37, .09);
}
.st-key-radio_brand h3 {
    padding-top: 2px;
    color: #382a1d;
    font-family: Georgia, serif;
    font-size: 1.55rem;
    letter-spacing: .015em;
}
.st-key-radio_brand {
    position: relative;
}
.st-key-radio_brand > [data-testid="stLayoutWrapper"]:has(> .st-key-radio_minimize) {
    position: absolute;
    inset: 0 0 auto auto;
    z-index: 1;
}
.radio-panel-toggle {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: .5rem;
    min-height: 2rem;
    padding: .25rem .65rem;
    border: 1px solid #ddcdae;
    border-radius: 8px;
    background: #fffaf0;
    color: #544631;
    font-size: .84rem;
    font-weight: 650;
    cursor: pointer;
}
.radio-panel-toggle:hover {
    background: #f3e7d0;
}
.radio-panel-toggle:focus-visible {
    outline: 2px solid #8e633e;
    outline-offset: 2px;
}
.radio-panel-toggle[data-radio-toggle="minimize"] {
    width: 2rem;
    padding: 0;
    font-size: 1.1rem;
}
.st-key-radio_restore .radio-panel-toggle {
    min-height: 2.5rem;
    padding: .35rem .75rem;
    border-color: #bd915a;
    background: #efd0a3;
    color: #50341f;
    font-size: .98rem;
    font-weight: 700;
    box-shadow: 0 2px 5px rgba(96, 60, 31, .14);
}
.st-key-radio_restore .radio-panel-toggle:hover {
    background: #e8bc81;
}
.st-key-radio_restore .radio-panel-toggle img {
    width: 48px;
    height: auto;
}
.radio-panel-status:not([hidden]) {
    display: inline-flex;
    align-items: center;
    gap: .25rem;
    padding: .1rem .4rem;
    border-radius: 999px;
    background: #eff6e8;
    color: #305b39;
    font-size: .7rem;
    white-space: nowrap;
}
.radio-panel-status::before {
    content: "";
    width: .4rem;
    height: .4rem;
    border-radius: 50%;
    background: currentColor;
}
.radio-panel-status[data-playback="muted"] {
    background: #f4eadb;
    color: #65513b;
}
.st-key-classroom_comment_tools {
    position: relative;
}
.st-key-classroom_comment_toggle button {
    border-color: #d5b38d;
    background: #f7e8d7;
    color: #62442d;
}
.st-key-classroom_comment_toggle button:hover,
.st-key-classroom_comment_toggle button:active {
    border-color: #c29b70;
    background: #f1ddc4;
    color: #533721;
}
.st-key-classroom_comment_toggle button:focus-visible {
    outline: 2px solid #996d45;
    outline-offset: 2px;
}
.st-key-classroom_comment_tools > [data-testid="stLayoutWrapper"]:has(> .st-key-classroom_comment_popup) {
    position: absolute;
    inset: calc(100% + .25rem) auto auto 0;
    z-index: 10;
    width: min(100%, 22rem);
    min-width: 0;
}
.st-key-classroom_comment_popup {
    padding: .9rem;
    border: 1px solid #ded4c4;
    border-radius: .85rem;
    background: #fffcf6;
    box-shadow: 0 .5rem 1.5rem rgb(62 46 25 / 15%);
}
.st-key-classroom_comment_popup [data-testid="stFormSubmitButton"] button[kind="primaryFormSubmit"] {
    border-color: #bf997c;
    background: #f1dcc9;
    color: #503422;
}
.st-key-classroom_comment_popup [data-testid="stFormSubmitButton"] button[kind="primaryFormSubmit"]:hover {
    border-color: #ab805e;
    background: #e9cdb4;
    color: #442a1b;
}
@media (max-width: 600px) {
    .st-key-classroom_comment_tools > [data-testid="stLayoutWrapper"]:has(> .st-key-classroom_comment_popup) {
        position: fixed;
        inset: auto 0 0;
        z-index: 1000;
        width: 100%;
    }
    .st-key-classroom_comment_popup {
        max-height: 70dvh;
        overflow-y: auto;
        padding: .9rem 1rem max(1rem, env(safe-area-inset-bottom));
        border-radius: .85rem .85rem 0 0;
    }
    .st-key-classroom_comment_popup input {
        font-size: 16px;
    }
}
.st-key-radio_rooms_layout:not([data-radio-collapsed]) [data-testid="stLayoutWrapper"]:has(> .st-key-radio_restore),
.st-key-radio_rooms_layout[data-radio-collapsed] [data-testid="stColumn"]:has(.st-key-radio_main_panel) {
    display: none;
}
@media (max-width: 540px) {
    .st-key-radio_restore .radio-panel-toggle:has(.radio-panel-status:not([hidden])) {
        display: grid;
        grid-template-columns: auto auto;
        justify-items: start;
        row-gap: .15rem;
    }
    .st-key-radio_restore .radio-panel-toggle:has(.radio-panel-status:not([hidden])) img {
        grid-row: span 2;
    }
}
@media (max-width: 480px) {
    .st-key-radio_rooms_layout[data-radio-collapsed] .st-key-classroom_title_row {
        gap: .25rem;
    }
    .st-key-radio_rooms_layout[data-radio-collapsed] .st-key-classroom_title_row h3 {
        font-size: 1.05rem;
    }
    .st-key-radio_restore .radio-panel-toggle {
        gap: .3rem;
        padding-inline: .45rem;
        font-size: .82rem;
    }
    .st-key-radio_restore .radio-panel-toggle img {
        width: 32px;
    }
}
.radio-listeners {
    display: grid;
    justify-items: start;
    gap: .4rem;
    max-width: 580px;
    margin-inline: auto;
    padding: .65rem .75rem;
    border: 1px solid #e1d3b8;
    border-radius: 10px;
    background: #f5eddb;
    color: #544631;
    font-size: .75rem;
}
.radio-listener-channels {
    display: flex;
    flex-wrap: wrap;
    gap: .3rem .45rem;
}
.radio-listener-tag {
    display: inline-grid;
    grid-template-columns: 1.125rem minmax(0, 1fr);
    align-items: center;
    gap: .375rem;
    max-width: 100%;
    padding: .15rem .45rem;
    border-radius: 999px;
    background: #fffaf0;
    font-variant-numeric: tabular-nums;
}
.radio-listener-icon {
    text-align: center;
}
@media (min-width: 1024px) {
    .stApp:has(.st-key-radio_rooms_layout) [data-testid="stSidebar"][aria-expanded="true"] {
        max-width: 268px;
    }
    [data-testid="stMainBlockContainer"]:has(.st-key-radio_rooms_layout) {
        padding-inline: 2rem 1rem;
    }
    .st-key-radio_rooms_layout [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] .st-key-radio_main_panel) > [data-testid="stColumn"]:first-child {
        flex: 1 1 0;
        min-width: 0;
    }
    .st-key-radio_rooms_layout [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:has(.st-key-radio_main_panel) {
        flex: 0 0 clamp(15rem, 24vw, 21rem);
        min-width: 0;
    }
    .st-key-radio_rooms_layout [data-testid="stLayoutWrapper"]:has(> .st-key-radio_main_panel) {
        position: sticky;
        top: 4rem;
        max-height: calc(100dvh - 5rem);
        overflow-y: auto;
    }
}
@media (width < 1024px) {
    .st-key-radio_rooms_layout [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] .st-key-radio_main_panel) {
        flex-direction: column;
    }
    .st-key-radio_rooms_layout [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] .st-key-radio_main_panel) > [data-testid="stColumn"] {
        width: 100%;
        flex: auto;
    }
}
</style>
"""
st.markdown(CUSTOM_CSS + HINT_CSS, unsafe_allow_html=True)
mount_help_popovers()


def now_iso() -> str:
    return datetime.now(JST).isoformat(timespec="seconds")


def get_conn():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, check_same_thread=False, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=10000")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db():
    with get_conn() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS participants (
                session_id TEXT PRIMARY KEY,
                nickname TEXT NOT NULL,
                avatar TEXT,
                avatar_color TEXT,
                comment TEXT,
                activity TEXT NOT NULL,
                detail TEXT,
                mood TEXT,
                difficulty TEXT,
                participation_type TEXT,
                expires_at TEXT,
                joined_at TEXT NOT NULL,
                last_seen TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS feedback (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                nickname TEXT,
                activity TEXT,
                detail TEXT,
                category TEXT NOT NULL,
                body TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS presence_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                event_type TEXT NOT NULL,
                session_id TEXT NOT NULL,
                nickname TEXT,
                activity TEXT,
                detail TEXT,
                comment TEXT,
                mood TEXT,
                difficulty TEXT,
                participation_type TEXT,
                room_count INTEGER NOT NULL,
                total_count INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                access_via TEXT
            );

            CREATE TABLE IF NOT EXISTS study_segments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                activity TEXT NOT NULL,
                detail TEXT,
                participation_type TEXT,
                started_at TEXT NOT NULL,
                ended_at TEXT
            );

            CREATE TABLE IF NOT EXISTS exit_surveys (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                nickname TEXT,
                activity TEXT,
                detail TEXT,
                participation_type TEXT,
                total_minutes INTEGER,
                total_label TEXT,
                understanding TEXT NOT NULL,
                summary_json TEXT,
                created_at TEXT NOT NULL
            );
            """
        )
        init_access_log(conn)
        if RADIO_CHANNELS:
            init_radio(conn)
        columns = {row["name"] for row in conn.execute("PRAGMA table_info(participants)").fetchall()}
        if "avatar" not in columns:
            conn.execute("ALTER TABLE participants ADD COLUMN avatar TEXT")
        if "avatar_color" not in columns:
            conn.execute("ALTER TABLE participants ADD COLUMN avatar_color TEXT")
        if "comment" not in columns:
            conn.execute("ALTER TABLE participants ADD COLUMN comment TEXT")
        if "difficulty" not in columns:
            conn.execute("ALTER TABLE participants ADD COLUMN difficulty TEXT")
        if "participation_type" not in columns:
            conn.execute("ALTER TABLE participants ADD COLUMN participation_type TEXT")
        if "expires_at" not in columns:
            conn.execute("ALTER TABLE participants ADD COLUMN expires_at TEXT")
        event_columns = {row["name"] for row in conn.execute("PRAGMA table_info(presence_events)").fetchall()}
        if "comment" not in event_columns:
            conn.execute("ALTER TABLE presence_events ADD COLUMN comment TEXT")
        if "mood" not in event_columns:
            conn.execute("ALTER TABLE presence_events ADD COLUMN mood TEXT")
        if "difficulty" not in event_columns:
            conn.execute("ALTER TABLE presence_events ADD COLUMN difficulty TEXT")
        if "participation_type" not in event_columns:
            conn.execute("ALTER TABLE presence_events ADD COLUMN participation_type TEXT")
        if "access_via" not in event_columns:
            if not conn.in_transaction:
                conn.execute("BEGIN IMMEDIATE")
            if not any(row["name"] == "access_via" for row in conn.execute("PRAGMA table_info(presence_events)")):
                conn.execute("ALTER TABLE presence_events ADD COLUMN access_via TEXT")
        for table_name in ("participants", "feedback", "presence_events", "study_segments", "exit_surveys"):
            conn.execute(
                f"UPDATE {table_name} SET activity = ? WHERE activity = ?",
                ("フリールーム", "その他"),
            )


def cleanup_stale():
    cutoff = (datetime.now(JST) - timedelta(minutes=PRESENCE_TIMEOUT_MINUTES)).isoformat(timespec="seconds")
    current = now_iso()
    with get_conn() as conn:
        stale_rows = conn.execute(
            """
            SELECT * FROM participants
            WHERE
                (
                    COALESCE(participation_type, 'regular') = 'quick'
                    AND expires_at IS NOT NULL
                    AND expires_at < ?
                )
                OR
                (
                    COALESCE(participation_type, 'regular') != 'quick'
                    AND last_seen < ?
                )
            """,
            (current, cutoff),
        ).fetchall()
        conn.execute(
            """
            DELETE FROM participants
            WHERE
                (
                    COALESCE(participation_type, 'regular') = 'quick'
                    AND expires_at IS NOT NULL
                    AND expires_at < ?
                )
                OR
                (
                    COALESCE(participation_type, 'regular') != 'quick'
                    AND last_seen < ?
                )
            """,
            (current, cutoff),
        )
        for row in stale_rows:
            segment_ended_at = row["expires_at"] if (row["participation_type"] or "regular") == "quick" else row["last_seen"]
            close_open_study_segment(conn, row["session_id"], segment_ended_at)
            log_presence_event(
                conn,
                "自動退室",
                row["session_id"],
                row["nickname"],
                row["activity"],
                row["detail"],
                row["comment"],
                row["mood"],
                row["difficulty"],
                row["participation_type"] or "regular",
            )
    if stale_rows:
        sync_status_summary()


def log_presence_event(
    conn,
    event_type,
    session_id,
    nickname,
    activity,
    detail,
    comment,
    mood,
    difficulty,
    participation_type="regular",
    access_via=None,
):
    room_count = conn.execute(
        "SELECT COUNT(*) FROM participants WHERE activity = ?",
        (activity,),
    ).fetchone()[0]
    total_count = conn.execute("SELECT COUNT(*) FROM participants").fetchone()[0]
    conn.execute(
        """
        INSERT INTO presence_events
            (
                event_type, session_id, nickname, activity, detail, comment,
                mood, difficulty, participation_type, room_count, total_count, created_at, access_via
            )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            event_type,
            session_id,
            nickname,
            activity,
            detail,
            comment,
            mood,
            difficulty,
            participation_type,
            room_count,
            total_count,
            now_iso(),
            access_via,
        ),
    )


def close_open_study_segment(conn, session_id, ended_at=None):
    conn.execute(
        """
        UPDATE study_segments
        SET ended_at = ?
        WHERE session_id = ? AND ended_at IS NULL
        """,
        (ended_at or now_iso(), session_id),
    )


def start_study_segment(conn, session_id, activity, detail, participation_type="regular", started_at=None):
    conn.execute(
        """
        INSERT INTO study_segments
            (session_id, activity, detail, participation_type, started_at, ended_at)
        VALUES (?, ?, ?, ?, ?, NULL)
        """,
        (
            session_id,
            activity,
            detail,
            participation_type,
            started_at or now_iso(),
        ),
    )


def format_duration_seconds(total_seconds) -> str:
    total_seconds = max(0, int(total_seconds))
    total_minutes = total_seconds // 60
    if total_minutes < 1:
        return "1分未満"
    if total_minutes < 60:
        return f"{total_minutes}分"

    hours, minutes = divmod(total_minutes, 60)
    if minutes == 0:
        return f"{hours}時間"
    return f"{hours}時間{minutes}分"


def study_summary_from_segments(session_id, since) -> dict | None:
    current = now_iso()
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT activity, detail, started_at, COALESCE(ended_at, ?) AS ended_at
            FROM study_segments
            WHERE session_id = ? AND started_at >= ?
            ORDER BY started_at
            """,
            (current, session_id, since),
        ).fetchall()

    total_seconds = 0
    breakdown = {}
    for row in rows:
        started_at = parse_iso_datetime(row["started_at"])
        ended_at = parse_iso_datetime(row["ended_at"])
        if not started_at or not ended_at or ended_at < started_at:
            continue
        raw_seconds = (ended_at - started_at).total_seconds()
        if raw_seconds <= 0:
            continue
        seconds = max(1, int(raw_seconds))
        key = (row["activity"], row["detail"] or "学習中")
        breakdown[key] = breakdown.get(key, 0) + seconds
        total_seconds += seconds

    if total_seconds <= 0:
        return None

    return {
        "total_label": format_duration_seconds(total_seconds),
        "items": [
            {
                "activity": activity,
                "detail": detail,
                "duration_label": format_duration_seconds(seconds),
                "duration_minutes": seconds // 60,
            }
            for (activity, detail), seconds in breakdown.items()
        ],
        "total_minutes": total_seconds // 60,
    }


def upsert_presence(
    session_id,
    nickname,
    avatar,
    avatar_color,
    comment,
    activity,
    detail,
    mood,
    difficulty,
    event_type=None,
    participation_type="regular",
    expires_at=None,
    switch_segment=False,
    access_via=None,
):
    with get_conn() as conn:
        if switch_segment:
            conn.execute("BEGIN IMMEDIATE")
            previous = conn.execute(
                "SELECT activity, detail FROM participants WHERE session_id = ?", (session_id,)
            ).fetchone()
            if previous is not None and tuple(previous) == (activity, detail):
                return
        current = now_iso()
        conn.execute(
            """
            INSERT INTO participants
                (
                    session_id, nickname, avatar, avatar_color, comment, activity, detail,
                    mood, difficulty, participation_type, expires_at, joined_at, last_seen
                )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(session_id) DO UPDATE SET
                nickname=excluded.nickname,
                avatar=excluded.avatar,
                avatar_color=excluded.avatar_color,
                comment=excluded.comment,
                activity=excluded.activity,
                detail=excluded.detail,
                mood=excluded.mood,
                difficulty=excluded.difficulty,
                participation_type=excluded.participation_type,
                expires_at=excluded.expires_at,
                last_seen=excluded.last_seen
            """,
            (
                session_id,
                nickname,
                avatar,
                avatar_color,
                comment,
                activity,
                detail,
                mood,
                difficulty,
                participation_type,
                expires_at,
                current,
                current,
            ),
        )
        if event_type:
            if event_type == "入室" or switch_segment:
                close_open_study_segment(conn, session_id, current)
                start_study_segment(conn, session_id, activity, detail, participation_type, current)
            log_presence_event(
                conn,
                event_type,
                session_id,
                nickname,
                activity,
                detail,
                comment,
                mood,
                difficulty,
                participation_type,
                access_via=access_via,
            )
    if event_type:
        sync_status_summary()


def leave_room(session_id):
    with get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT * FROM participants WHERE session_id = ?", (session_id,)).fetchone()
        if row:
            left_at = datetime.now(JST)
            closed_at = left_at.isoformat(timespec="seconds")
            radio_seconds = summarize_radio_session(conn, session_id, left_at.timestamp()) if RADIO_CHANNELS else {}
            conn.execute("DELETE FROM participants WHERE session_id = ?", (session_id,))
            close_open_study_segment(conn, session_id, closed_at)
            log_presence_event(
                conn,
                "退室",
                row["session_id"],
                row["nickname"],
                row["activity"],
                row["detail"],
                row["comment"],
                row["mood"],
                row["difficulty"],
                row["participation_type"] or "regular",
            )
            conn.commit()
            summary = study_summary_from_segments(session_id, row["joined_at"])
            if summary is None and radio_seconds:
                summary = {"items": [], "total_minutes": 0, "total_label": format_duration_seconds(0)}
            if summary:
                summary.update(
                    {
                        "survey_key": f"{row['session_id']}:{closed_at}",
                        "session_id": row["session_id"],
                        "nickname": row["nickname"],
                        "activity": row["activity"],
                        "detail": row["detail"],
                        "participation_type": row["participation_type"] or "regular",
                        "left_at": closed_at,
                        "radio_seconds": radio_seconds,
                    }
                )
            sync_status_summary()
            return summary
    return None


def quick_cleanup_where(activity=None, detail=None):
    clauses = ["COALESCE(participation_type, 'regular') = 'quick'"]
    params = []
    if activity:
        clauses.append("activity = ?")
        params.append(activity)
    if detail:
        clauses.append("detail = ?")
        params.append(detail)
    return " AND ".join(clauses), params


def count_quick_participants(activity=None, detail=None):
    where_sql, params = quick_cleanup_where(activity, detail)
    with get_conn() as conn:
        return conn.execute(
            f"SELECT COUNT(*) FROM participants WHERE {where_sql}",
            params,
        ).fetchone()[0]


def force_leave_quick_participants(activity=None, detail=None):
    where_sql, params = quick_cleanup_where(activity, detail)
    removed_count = 0
    with get_conn() as conn:
        rows = conn.execute(
            f"SELECT * FROM participants WHERE {where_sql} ORDER BY activity, detail, joined_at",
            params,
        ).fetchall()
        if not rows:
            return 0

        session_ids = [row["session_id"] for row in rows]
        placeholders = ",".join("?" for _ in session_ids)
        conn.execute(
            f"DELETE FROM participants WHERE session_id IN ({placeholders})",
            session_ids,
        )
        closed_at = now_iso()
        for row in rows:
            close_open_study_segment(conn, row["session_id"], closed_at)
            log_presence_event(
                conn,
                "管理者退室",
                row["session_id"],
                row["nickname"],
                row["activity"],
                row["detail"],
                row["comment"],
                row["mood"],
                row["difficulty"],
                row["participation_type"] or "quick",
            )
        removed_count = len(rows)
    sync_status_summary()
    return removed_count


def fetch_participants():
    cleanup_stale()
    with get_conn() as conn:
        return conn.execute(
            "SELECT * FROM participants ORDER BY activity, joined_at"
        ).fetchall()


def add_feedback(session_id, nickname, activity, detail, category, body):
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO feedback
                (session_id, nickname, activity, detail, category, body, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (session_id, nickname, activity, detail, category, body[:1000], now_iso()),
        )


def add_exit_survey(summary, understanding):
    if not summary or understanding not in UNDERSTANDING_LABELS:
        return

    summary_payload = {
        "items": summary.get("items", []),
        "total_minutes": summary.get("total_minutes", 0),
        "total_label": summary.get("total_label", ""),
        "left_at": summary.get("left_at", ""),
    }
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO exit_surveys
                (
                    session_id, nickname, activity, detail, participation_type,
                    total_minutes, total_label, understanding, summary_json, created_at
                )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                summary.get("session_id", ""),
                summary.get("nickname", ""),
                summary.get("activity", ""),
                summary.get("detail", ""),
                summary.get("participation_type", "regular"),
                int(summary.get("total_minutes", 0) or 0),
                summary.get("total_label", ""),
                understanding,
                json.dumps(summary_payload, ensure_ascii=False),
                now_iso(),
            ),
        )


def get_config_value(name) -> str:
    env_value = os.getenv(name, "").strip()
    if env_value:
        return env_value
    try:
        return str(st.secrets.get(name, "")).strip()
    except Exception:
        return ""


def post_json_webhook(payload, timeout=10, webhook_url=None, token=None) -> tuple[bool, str]:
    webhook_url = webhook_url if webhook_url is not None else get_config_value("FEEDBACK_WEBHOOK_URL")
    if not webhook_url:
        return True, ""

    token = token if token is not None else get_config_value("FEEDBACK_WEBHOOK_TOKEN")
    body = dict(payload)
    if token:
        body["token"] = token

    request = urllib.request.Request(
        webhook_url,
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers={
            "Content-Type": "application/json; charset=utf-8",
            "User-Agent": "StudyRoomStatusSync/1.0",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            if 200 <= response.status < 300:
                return True, ""
            return False, f"送信先からエラーが返りました。status={response.status}"
    except urllib.error.HTTPError as exc:
        try:
            error_body = exc.read().decode("utf-8", errors="replace")[:300]
        except Exception:
            error_body = ""
        return False, f"送信先からエラーが返りました。status={exc.code} body={error_body}"
    except (TimeoutError, OSError, urllib.error.URLError) as exc:
        return False, f"送信先に接続できませんでした。{exc}"


def send_feedback_webhook(payload) -> tuple[bool, str]:
    return post_json_webhook(payload)


def post_status_webhook(label, payload, webhook_url, token):
    ok, error = post_json_webhook(payload, webhook_url=webhook_url, token=token)
    if not ok:
        print(f"[status-sync:{label}] failed: {error}")
    return ok


def status_presence_expiry(row):
    if row["participation_type"] == "quick":
        return row["expires_at"]
    last_seen = parse_iso_datetime(row["last_seen"])
    if last_seen is None:
        return None
    return (last_seen + timedelta(minutes=PRESENCE_TIMEOUT_MINUTES)).isoformat(timespec="seconds")


def fetch_status_summary_counts():
    with get_conn() as conn:
        total_online = conn.execute("SELECT COUNT(*) FROM participants").fetchone()[0]
        activity_rows = conn.execute(
            """
            SELECT activity, COUNT(*) AS online_count
            FROM participants
            GROUP BY activity
            """
        ).fetchall()
        participant_rows = conn.execute(
            """
            SELECT
                session_id, activity, detail, avatar, avatar_color,
                mood, difficulty, participation_type, joined_at, last_seen, expires_at
            FROM participants
            ORDER BY activity, joined_at
            """
        ).fetchall()
    rooms = {activity: 0 for activity in ACTIVITY_OPTIONS}
    rooms.update({row["activity"]: row["online_count"] for row in activity_rows})
    participants = [
        {
            "session_id": row["session_id"],
            "activity": row["activity"],
            "detail": row["detail"],
            "avatar": normalize_avatar(row["avatar"]),
            "avatar_color": normalize_avatar_color(row["avatar_color"]),
            "mood": row["mood"] or DEFAULT_MOOD,
            "difficulty": normalize_difficulty(row["difficulty"]),
            "participation_type": row["participation_type"] or "regular",
            "joined_at": row["joined_at"],
            "presence_expires_at": status_presence_expiry(row),
        }
        for row in participant_rows
    ]
    return total_online, rooms, participants


def build_status_summary():
    total_online, rooms, participants = fetch_status_summary_counts()
    return {
        "type": "status_summary",
        "total_online": total_online,
        "free_room_online": rooms.get("フリールーム", 0),
        "rooms": rooms,
        "participants": participants,
        "updated_at": now_iso(),
    }


@st.cache_resource
def status_summary_sync_state():
    return {"lock": threading.Lock(), "pending": False, "running": False, "refresh_at": 0.0}


def sync_status_summary(*, refresh=False):
    webhook_url = get_config_value("STATUS_IMAGE_WEBHOOK_URL")
    if not webhook_url:
        if refresh:
            return
        gas_url = get_config_value("FEEDBACK_WEBHOOK_URL")
        if gas_url:
            threading.Thread(
                target=post_status_webhook,
                args=("gas", build_status_summary(), gas_url, get_config_value("FEEDBACK_WEBHOOK_TOKEN")),
                daemon=True,
            ).start()
        return

    token = get_config_value("STATUS_IMAGE_WEBHOOK_TOKEN")
    state = status_summary_sync_state()
    with state["lock"]:
        now = time.monotonic()
        if refresh and now < state["refresh_at"]:
            return
        state["refresh_at"] = now + STATUS_REFRESH_SECONDS
        state["pending"] = True
        if state["running"]:
            return
        state["running"] = True

    def publish():
        while True:
            with state["lock"]:
                if not state["pending"]:
                    state["running"] = False
                    return
                state["pending"] = False
            try:
                if not post_status_webhook("worker", build_status_summary(), webhook_url, token):
                    time.sleep(2)
                    post_status_webhook("worker", build_status_summary(), webhook_url, token)
            except (sqlite3.Error, ValueError) as exc:
                print(f"[status-sync:worker] failed: {exc}")
            # Coalesce changes during the write and respect KV's per-key write interval.
            time.sleep(1.1)

    threading.Thread(target=publish, daemon=True).start()


def status_worker_base_url() -> str:
    base_url = get_config_value("STATUS_IMAGE_BASE_URL")
    if base_url:
        return base_url.rstrip("/")

    webhook_url = get_config_value("STATUS_IMAGE_WEBHOOK_URL")
    if webhook_url.endswith("/sync"):
        return webhook_url[:-5].rstrip("/")
    return webhook_url.rstrip("/")


@st.cache_resource
def radio_badge_sync_state():
    return {
        "lock": threading.Lock(),
        "published": {},
        "in_flight": False,
        "next_attempt": 0.0,
        "refresh_at": 0.0,
    }


def sync_room_radio_badges(channels):
    base_url = status_worker_base_url()
    token = get_config_value("STATUS_IMAGE_WEBHOOK_TOKEN")
    if not base_url or not token:
        return

    state = radio_badge_sync_state()
    with state["lock"]:
        now = time.monotonic()
        if state["in_flight"] or now < state["next_attempt"]:
            return
        if channels == state["published"] and (not channels or now < state["refresh_at"]):
            return
        state["in_flight"] = True
        state["next_attempt"] = now + 10

    def publish():
        try:
            ok, error = post_json_webhook(
                {"channels": channels},
                webhook_url=f"{base_url}/sync/radio",
                token=token,
            )
            if ok:
                with state["lock"]:
                    state["published"] = channels
                    state["refresh_at"] = time.monotonic() + 180
            else:
                print(f"[status-sync:radio] failed: {error}")
                with state["lock"]:
                    state["next_attempt"] = time.monotonic() + 30
        finally:
            with state["lock"]:
                state["in_flight"] = False

    threading.Thread(target=publish, daemon=True).start()


def fetch_unchecked_participants_from_worker(base_url: str):
    if not base_url:
        return None

    request = urllib.request.Request(
        f"{base_url}/unchecked.json",
        headers={"User-Agent": "StudyRoomUncheckedPresence/1.0"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=4) as response:
            if response.status != 200:
                return None
            payload = json.loads(response.read().decode("utf-8"))
    except Exception:
        return None

    participants = payload.get("participants", [])
    if not isinstance(participants, list):
        return None

    allowed_activities = set(ACTIVITY_OPTIONS)
    rows = []
    for index, participant in enumerate(participants):
        if not isinstance(participant, dict):
            continue
        activity = str(participant.get("activity") or "")
        if activity not in allowed_activities:
            continue
        detail = str(participant.get("detail") or "その他")
        if detail not in DETAIL_OPTIONS:
            detail = "その他"
        rows.append({
            "session_id": str(participant.get("session_id") or f"unchecked:{index}"),
            "nickname": QUICK_JOIN_NICKNAME,
            "avatar": LESSON_VIEWING_AVATAR,
            "avatar_color": "",
            "comment": "授業ページを表示中",
            "activity": activity,
            "detail": detail,
            "mood": LESSON_VIEWING_LABEL,
            "difficulty": "表示なし",
            "participation_type": "unchecked",
            "joined_at": str(participant.get("joined_at") or now_iso()),
            "expires_at": str(participant.get("expires_at") or ""),
        })
    return rows


class UncheckedPresencePoller:
    def __init__(self, base_url: str):
        self.base_url = base_url
        self.participants = []
        self.lock = threading.Lock()
        self.thread = threading.Thread(target=self._poll_loop, daemon=True)
        self.thread.start()

    def get_participants(self):
        with self.lock:
            return list(self.participants)

    def _poll_loop(self):
        while True:
            try:
                participants = fetch_unchecked_participants_from_worker(self.base_url)
                if participants is not None:
                    with self.lock:
                        self.participants = participants
            except Exception:
                pass
            time.sleep(UNCHECKED_PRESENCE_POLL_INTERVAL_SECONDS)


@st.cache_resource(show_spinner=False)
def get_unchecked_presence_poller(base_url: str):
    return UncheckedPresencePoller(base_url)


def load_unchecked_participants():
    base_url = status_worker_base_url()
    if not base_url:
        return []
    return get_unchecked_presence_poller(base_url).get_participants()


def get_admin_password() -> str:
    return get_config_value("STUDY_ROOM_ADMIN_PASSWORD")


def csv_safe(value) -> str:
    text = str(value or "")
    if text.startswith(("=", "+", "-", "@")):
        return "'" + text
    return text


def fetch_feedback(limit=500):
    with get_conn() as conn:
        return conn.execute(
            """
            SELECT * FROM feedback
            ORDER BY id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()


def fetch_presence_events(limit=500):
    with get_conn() as conn:
        return conn.execute(
            """
            SELECT * FROM presence_events
            ORDER BY id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()


def fetch_exit_surveys(limit=500):
    with get_conn() as conn:
        return conn.execute(
            """
            SELECT * FROM exit_surveys
            ORDER BY id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()


def feedback_csv(rows) -> str:
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["id", "created_at", "category", "nickname", "activity", "detail", "body"])
    for row in rows:
        writer.writerow(
            [
                row["id"],
                row["created_at"],
                csv_safe(row["category"]),
                csv_safe(row["nickname"]),
                csv_safe(row["activity"]),
                csv_safe(row["detail"]),
                csv_safe(row["body"]),
            ]
        )
    return output.getvalue()


def presence_events_csv(rows) -> str:
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(
        [
            "id",
            "created_at",
            "event_type",
            "nickname",
            "activity",
            "detail",
            "comment",
            "mood",
            "difficulty",
            "participation_type",
            "room_count",
            "total_count",
            "session_id",
            "access_via",
        ]
    )
    for row in rows:
        writer.writerow(
            [
                row["id"],
                row["created_at"],
                csv_safe(row["event_type"]),
                csv_safe(row["nickname"]),
                csv_safe(row["activity"]),
                csv_safe(row["detail"]),
                csv_safe(row["comment"]),
                csv_safe(row["mood"]),
                csv_safe(row["difficulty"]),
                csv_safe(row["participation_type"]),
                row["room_count"],
                row["total_count"],
                row["session_id"],
                csv_safe(row["access_via"]),
            ]
        )
    return output.getvalue()


def exit_surveys_csv(rows) -> str:
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(
        [
            "id",
            "created_at",
            "understanding",
            "understanding_label",
            "nickname",
            "activity",
            "detail",
            "participation_type",
            "total_minutes",
            "total_label",
            "session_id",
            "summary_json",
        ]
    )
    for row in rows:
        writer.writerow(
            [
                row["id"],
                row["created_at"],
                csv_safe(row["understanding"]),
                csv_safe(UNDERSTANDING_LABELS.get(row["understanding"], row["understanding"])),
                csv_safe(row["nickname"]),
                csv_safe(row["activity"]),
                csv_safe(row["detail"]),
                csv_safe(row["participation_type"]),
                row["total_minutes"],
                csv_safe(row["total_label"]),
                row["session_id"],
                csv_safe(row["summary_json"]),
            ]
        )
    return output.getvalue()


def rows_to_csv(headers, rows) -> str:
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([label for _, label in headers])
    for row in rows:
        writer.writerow([csv_safe(row[key]) for key, _ in headers])
    return output.getvalue()


def fetch_admin_analytics(start_at, end_at):
    bounds = (start_at.isoformat(), end_at.isoformat())
    with get_conn() as conn:
        join_filter = "event_type = '入室' AND created_at >= ? AND created_at < ?"
        daily_rows = conn.execute(f"""
            SELECT substr(created_at, 1, 10) AS date, COUNT(*) AS join_count
            FROM presence_events
            WHERE {join_filter}
            GROUP BY date ORDER BY date
        """, bounds).fetchall()
        activity_rows = conn.execute(f"""
            SELECT activity, COUNT(*) AS join_count
            FROM presence_events
            WHERE {join_filter}
            GROUP BY activity ORDER BY join_count DESC, activity
        """, bounds).fetchall()
        hourly_rows = conn.execute(f"""
            SELECT substr(created_at, 12, 2) AS hour, COUNT(*) AS join_count
            FROM presence_events
            WHERE {join_filter}
            GROUP BY hour ORDER BY hour
        """, bounds).fetchall()
        study_time_rows = conn.execute("""
            WITH clipped AS (
                SELECT s.activity,
                    MIN(unixepoch(COALESCE(s.ended_at, p.last_seen)), unixepoch(:end_at))
                        - MAX(unixepoch(s.started_at), unixepoch(:start_at)) AS seconds
                FROM study_segments AS s
                LEFT JOIN participants AS p ON p.session_id = s.session_id
                WHERE unixepoch(s.started_at) < unixepoch(:end_at)
                  AND unixepoch(COALESCE(s.ended_at, p.last_seen)) > unixepoch(:start_at)
            )
            SELECT activity, COUNT(*) AS segment_count, SUM(seconds) AS total_seconds,
                   ROUND(SUM(seconds) / 60.0, 1) AS total_minutes
            FROM clipped
            WHERE seconds > 0
            GROUP BY activity ORDER BY total_seconds DESC, activity
        """, {"start_at": bounds[0], "end_at": bounds[1]}).fetchall()
        first_join = conn.execute("""
            SELECT MIN(substr(created_at, 1, 10))
            FROM presence_events WHERE event_type = '入室'
        """).fetchone()[0]
    return {
        "daily": daily_rows,
        "activity": activity_rows,
        "hourly": hourly_rows,
        "study_time": study_time_rows,
        "first_join": first_join,
    }


ANALYTICS_CSV_HEADERS = {
    "daily": [("date", "日付"), ("join_count", "入室回数")],
    "activity": [("activity", "部屋"), ("join_count", "入室回数")],
    "hourly": [("hour", "時間帯"), ("join_count", "入室回数")],
    "study_time": [
        ("activity", "部屋"),
        ("segment_count", "学習区間数"),
        ("total_minutes", "延べ学習時間（分）"),
    ],
}


def rows_to_dataframe(rows):
    return pd.DataFrame([dict(row) for row in rows])


def fetch_admin_stats():
    cleanup_stale()
    with get_conn() as conn:
        feedback_total = conn.execute("SELECT COUNT(*) FROM feedback").fetchone()[0]
        event_total = conn.execute("SELECT COUNT(*) FROM presence_events").fetchone()[0]
        survey_total = conn.execute("SELECT COUNT(*) FROM exit_surveys").fetchone()[0]
        active_rooms = conn.execute("""
            SELECT activity, COUNT(*) AS count
            FROM participants GROUP BY activity ORDER BY count DESC, activity
        """).fetchall()
    return feedback_total, event_total, survey_total, active_rooms


def safe_text(value) -> str:
    return html.escape(str(value or ""), quote=True)


def normalize_difficulty(value) -> str:
    if value == "やさしめ":
        return "やさしい"
    if value in DIFFICULTY_OPTIONS:
        return value
    return DEFAULT_DIFFICULTY


def normalize_avatar(value) -> str:
    return str(value or "").strip() or DEFAULT_AVATAR


def normalize_avatar_color(value) -> str:
    value = str(value or "").strip()
    return value if value in AVATAR_COLOR_LABELS_BY_VALUE else DEFAULT_AVATAR_COLOR


def load_saved_preferences() -> dict:
    context = getattr(st, "context", None)
    cookies = getattr(context, "cookies", {}) if context else {}
    raw_value = cookies.get(PREFERENCES_COOKIE_NAME, "") if cookies else ""
    if not raw_value:
        return {}
    try:
        preferences = json.loads(urllib.parse.unquote(raw_value))
    except (json.JSONDecodeError, TypeError):
        return {}
    if not isinstance(preferences, dict):
        return {}
    return preferences


def saved_value(preferences, key, default, allowed=None):
    value = str(preferences.get(key, "") or "")
    if allowed is not None and value not in allowed:
        return default
    return value or default


def persist_preferences_to_browser(preferences):
    payload = json.dumps(preferences, ensure_ascii=False)
    payload_literal = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")
    cookie_name = json.dumps(PREFERENCES_COOKIE_NAME)
    components.html(
        f"""
        <script>
        const cookieName = {cookie_name};
        const preferences = JSON.parse({payload_literal});
        const encoded = encodeURIComponent(JSON.stringify(preferences));
        document.cookie = `${{cookieName}}=${{encoded}}; max-age=31536000; path=/; SameSite=Lax`;
        </script>
        """,
        height=0,
        width=0,
    )


def current_preferences() -> dict:
    return {
        "session_id": st.session_state.session_id,
        "nickname": st.session_state.nickname,
        "avatar": st.session_state.avatar,
        "avatar_color": st.session_state.avatar_color,
        "comment": st.session_state.comment,
        "activity": st.session_state.activity,
        "detail": st.session_state.detail,
        "mood": st.session_state.mood,
        "difficulty": st.session_state.difficulty,
    }


def query_value(name) -> str:
    value = st.query_params.get(name, "")
    if isinstance(value, list):
        return str(value[0]) if value else ""
    return str(value or "")


def valid_session_id(value) -> str | None:
    try:
        return str(uuid.UUID(str(value or "")))
    except ValueError:
        return None


def sync_session_id_to_url():
    if query_value("quick").lower() in {"1", "true", "yes"}:
        return
    if query_value("sid") != st.session_state.session_id:
        st.query_params["sid"] = st.session_state.session_id


def clear_room_link_params():
    room_link_keys = {"course", "lesson", "takeover"}
    if room_link_keys.intersection(st.query_params):
        st.query_params.from_dict({
            key: st.query_params.get_all(key)
            for key in st.query_params
            if key not in room_link_keys
        })


def lesson_to_detail(value) -> str | None:
    cleaned = value.strip()
    if cleaned.isdigit():
        number = int(cleaned)
        if 1 <= number <= 8:
            return f"第{number}回"
    if cleaned in DETAIL_OPTIONS:
        return cleaned
    if cleaned.lower() in {"other", "etc"}:
        return "その他"
    return None


def get_course_lesson_request() -> dict | None:
    course_code = query_value("course").strip().lower()
    activity = QUICK_COURSE_CODES.get(course_code)
    detail = lesson_to_detail(query_value("lesson"))

    if not course_code and not query_value("lesson"):
        return None

    if not activity or not detail:
        return {
            "error": "リンクの科目または授業回の指定が正しくありません。授業ページのリンクを確認してください。",
        }

    return {
        "course_code": course_code,
        "activity": activity,
        "detail": detail,
    }


def get_quick_join_request() -> dict | None:
    if query_value("quick").lower() not in {"1", "true", "yes"}:
        return None
    request = get_course_lesson_request()
    if request is None:
        return {
            "error": "簡易参加リンクの科目または授業回の指定がありません。授業ページのリンクを確認してください。",
        }
    return request


def build_main_page_url(course_code, detail, takeover_id=None) -> str:
    lesson_value = "other"
    if detail in DETAIL_OPTIONS:
        detail_index = DETAIL_OPTIONS.index(detail)
        if 0 <= detail_index < 8:
            lesson_value = str(detail_index + 1)
    query_params = {"course": course_code, "lesson": lesson_value}
    if takeover_id:
        query_params["takeover"] = takeover_id
    query = urllib.parse.urlencode(query_params)
    return f"/?{query}"


def fetch_activity_detail_counts(activity, detail):
    cleanup_stale()
    with get_conn() as conn:
        total_count = conn.execute(
            "SELECT COUNT(*) FROM participants",
        ).fetchone()[0]
        activity_count = conn.execute(
            "SELECT COUNT(*) FROM participants WHERE activity = ?",
            (activity,),
        ).fetchone()[0]
        detail_count = conn.execute(
            "SELECT COUNT(*) FROM participants WHERE activity = ? AND detail = ?",
            (activity, detail),
        ).fetchone()[0]
    return total_count, activity_count, detail_count


def fetch_recent_activity_entry_counts(activity):
    current = datetime.now(JST)
    cutoffs = {
        "24h": (current - timedelta(hours=24)).isoformat(timespec="seconds"),
        "7d": (current - timedelta(days=7)).isoformat(timespec="seconds"),
    }
    with get_conn() as conn:
        return {
            key: conn.execute(
                """
                SELECT COUNT(*)
                FROM presence_events
                WHERE event_type = '入室'
                  AND activity = ?
                  AND created_at >= ?
                """,
                (activity, cutoff),
            ).fetchone()[0]
            for key, cutoff in cutoffs.items()
        }


def fetch_participant(session_id):
    if not session_id:
        return None
    with get_conn() as conn:
        return conn.execute(
            "SELECT * FROM participants WHERE session_id = ?",
            (session_id,),
        ).fetchone()


def parse_iso_datetime(value) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def elapsed_study_time(joined_at) -> str:
    joined_dt = parse_iso_datetime(str(joined_at or ""))
    if not joined_dt:
        return "入室から計測中"

    elapsed = datetime.now(JST) - joined_dt
    total_minutes = max(0, int(elapsed.total_seconds() // 60))
    if total_minutes < 1:
        return "入室から1分未満"
    if total_minutes < 60:
        return f"入室から{total_minutes}分"

    hours, minutes = divmod(total_minutes, 60)
    if minutes == 0:
        return f"入室から{hours}時間"
    return f"入室から{hours}時間{minutes}分"


def remaining_checkin_time(expires_at) -> str:
    expires_dt = parse_iso_datetime(str(expires_at or ""))
    if not expires_dt:
        return "残り時間を確認中"

    remaining = expires_dt - datetime.now(JST)
    remaining_seconds = max(0, int(remaining.total_seconds()))
    if remaining_seconds < 60:
        return "あと1分未満"

    total_minutes = (remaining_seconds + 59) // 60
    return f"あと{total_minutes}分"


def render_study_summary(summary):
    if not summary:
        return

    items_html = "".join(
        (
            "<li>"
            f"{safe_text(item['activity'])} {safe_text(item['detail'])}: "
            f"{safe_text(item['duration_label'])}"
            "</li>"
        )
        for item in summary["items"]
    )
    st.markdown(
        f"""
        <div class="study-summary">
          <strong>おつかれさまでした</strong>
          今回は{safe_text(summary["total_label"])}、学習に取り組みました。
          <ul>{items_html}</ul>
        </div>
        """,
        unsafe_allow_html=True,
    )
    copy_summary = st.components.v2.component(
        "studyroom_copy_summary",
        html="""
        <div>
          <div style="display:flex; flex-wrap:wrap; gap:8px; align-items:center;">
            <button id="copy-study-summary" type="button" style="
              border:1px solid rgba(120,76,35,.34);
              border-radius:8px;
              padding:7px 12px;
              background:linear-gradient(180deg, #c9955d, #a86f38);
              color:#fffaf0;
              font-weight:700;
              cursor:pointer;
              box-shadow:inset 0 1px 0 rgba(255,255,255,.28), 0 3px 8px rgba(91,62,35,.14);
            ">学習時間をコピー</button>
            <span id="copy-study-summary-status" role="status" style="font-size:12px; color:#6f4a27;"></span>
          </div>
          <div style="margin-top:5px; font-size:12px; line-height:1.4; color:#6f4a27;">
            コピーした内容は、スプレッドシートに貼り付けるなどして、ご自身の学習時間の管理に活用できます。
          </div>
        </div>
        """,
        js="""
        export default function ({ parentElement, data }) {
          const button = parentElement.querySelector("#copy-study-summary");
          const status = parentElement.querySelector("#copy-study-summary-status");
          async function copyStudyTime() {
            try {
              await navigator.clipboard.writeText(data.text);
              status.textContent = "コピーしました";
            } catch {
              status.textContent = "コピーできませんでした";
            }
          }
          button.addEventListener("click", copyStudyTime);
          return () => button.removeEventListener("click", copyStudyTime);
        }
        """,
    )
    copy_summary(key="copy_study_summary", data={"text": build_study_summary_copy_text(summary)})
    radio_items = "".join(
        f'<li><span class="study-summary-radio-icon" aria-hidden="true">{safe_text(info["icon"])}</span>'
        f'<span>{safe_text(info["name"])}：{format_duration_seconds(summary["radio_seconds"][channel])}</span></li>'
        for channel, info in ACTIVE_CHANNELS.items()
        if channel in summary.get("radio_seconds", {})
    )
    if radio_items:
        st.markdown(
            f'<div class="study-summary"><strong>今回のRadio再生時間</strong>'
            f'<ul class="study-summary-radio" role="list">{radio_items}</ul></div>',
            unsafe_allow_html=True,
        )
    render_exit_survey(summary)


def render_exit_survey(summary):
    survey_key = summary.get("survey_key")
    if not survey_key:
        return

    answered_key = st.session_state.get("exit_survey_answered_key")
    st.markdown("#### 今日の学習内容はどうでしたか？")
    st.caption("回答は任意です。授業改善の参考にさせていただきます。")

    if answered_key == survey_key:
        st.success("回答ありがとうございました。")
        return

    cols = st.columns(len(UNDERSTANDING_OPTIONS))
    for col, (value, label) in zip(cols, UNDERSTANDING_OPTIONS):
        with col:
            if st.button(label, key=f"exit_survey_{value}_{survey_key}", use_container_width=True):
                add_exit_survey(summary, value)
                st.session_state.exit_survey_answered_key = survey_key
                st.success("回答ありがとうございました。")


def build_study_summary_copy_text(summary):
    date_text = datetime.now(JST).strftime("%Y/%m/%d")
    lines = ["日付\t部屋\t授業回\t集計時間（分）"]
    for item in summary["items"]:
        lines.append(
            "\t".join(
                [
                    date_text,
                    str(item["activity"]),
                    str(item["detail"]),
                    str(item.get("duration_minutes", 0)),
                ]
            )
        )
    lines.append("\t".join([date_text, "合計", "", str(summary.get("total_minutes", 0))]))
    return "\n".join(lines)


def render_quick_checkin_panel(request):
    if not request or request.get("error"):
        return

    activity = request["activity"]
    detail = request["detail"]
    total_count, activity_count, detail_count = fetch_activity_detail_counts(activity, detail)
    recent_counts = fetch_recent_activity_entry_counts(activity)
    main_page_url = build_main_page_url(request["course_code"], detail, st.session_state.session_id)
    st.markdown(
        f"""
        <section class="quick-checkin">
          <h2>チェックインしました</h2>
          <p class="quick-checkin-subject">{safe_text(activity)} {safe_text(detail)}</p>
          <div class="quick-stats">
            <div class="quick-stat">
              <div class="quick-stat-label">StudyRoom全体</div>
              <div class="quick-stat-value">{total_count}人</div>
            </div>
            <div class="quick-stat">
              <div class="quick-stat-label">この科目を学習中</div>
              <div class="quick-stat-value">{activity_count}人</div>
            </div>
            <div class="quick-stat">
              <div class="quick-stat-label">この授業回を学習中</div>
              <div class="quick-stat-value">{detail_count}人</div>
            </div>
          </div>
          <div class="quick-recent-title">この科目の最近の入室</div>
          <div class="quick-recent-stats">
            <div class="quick-stat">
              <div class="quick-stat-label">24時間以内</div>
              <div class="quick-stat-value">{recent_counts["24h"]}人</div>
            </div>
            <div class="quick-stat">
              <div class="quick-stat-label">7日以内</div>
              <div class="quick-stat-value">{recent_counts["7d"]}人</div>
            </div>
          </div>
          <p>{QUICK_JOIN_TIMEOUT_MINUTES}分間、この授業回を学習中の匿名の学生として表示されます。</p>
          <p>授業動画のタブに戻って、学習を続けてください。このタブは閉じても大丈夫です。</p>
          <p class="quick-main-page-prompt">
            <span>よければStudyRoomのメインページも開いてみてください。</span>
            <span>同じ時間に学んでいる人の気配を感じながら、学習を続けられます。</span>
            <span>退室時には今回の学習時間も確認できます。</span>
          </p>
          <a class="quick-link" href="{safe_text(main_page_url)}" target="_self">StudyRoomを開く</a>
        </section>
        """,
        unsafe_allow_html=True,
    )


def render_quick_checkin_page(request, error=None):
    st.markdown(
        """
        <div class="quick-page-spacer"></div>
        <div class="sidebar-brand">
          <h1>📚 StudyRoom</h1>
          <p>みんなのオンライン自習室</p>
        </div>
        """,
        unsafe_allow_html=True,
    )
    st.caption(
        "ここは発言しなくても参加できる自習室です。"
        "顔出し・音声・チャットなしで、同じ時間に学んでいる人の気配だけを感じられます。"
    )
    if error:
        st.error(error)
        return
    render_quick_checkin_panel(request)


def text_width(value) -> int:
    return sum(1 if ord(char) <= 0x7F else 2 for char in value)


def validate_nickname(value) -> str | None:
    if not value:
        return "ニックネームを入力してください。"
    if text_width(value) > NICKNAME_MAX_WIDTH:
        return "ニックネームは全角10文字、または半角20文字以内にしてください。"
    return None


def validate_comment(value) -> str | None:
    if text_width(value) > COMMENT_MAX_WIDTH:
        return "コメントは全角20文字、または半角40文字以内にしてください。"
    return None


def validate_avatar(value) -> str | None:
    text = normalize_avatar(value)
    if PROHIBITED_AVATAR_CHARS.intersection(text):
        return "この文字は使用できません。別の文字を選んでください。"

    if not regex.fullmatch(r"\X", text) or not regex.search(r"[\p{L}\p{N}\p{P}\p{S}]", text):
        return "教室画像に表示する文字や絵文字は、見た目で1文字分を入力してください。"
    return None


def validate_feedback(value) -> str | None:
    if not value:
        return "内容を入力してください。"
    if len(value) > FEEDBACK_MAX_CHARS:
        return f"内容は{FEEDBACK_MAX_CHARS}文字以内にしてください。"
    return None


def room_sort_key(activity, members):
    if st.session_state.joined and activity == st.session_state.activity:
        return (0, 0)
    if members:
        return (1, ACTIVITY_OPTIONS.index(activity) if activity in ACTIVITY_OPTIONS else 999)
    return (2, ACTIVITY_OPTIONS.index(activity) if activity in ACTIVITY_OPTIONS else 999)


def detail_sort_rank(detail):
    if detail in DETAIL_OPTIONS[:8]:
        return DETAIL_OPTIONS.index(detail) + 1
    if detail == "その他":
        return 0
    return -1


def participant_sort_key(participant):
    # Match comparePresenceParticipants in cloudflare_worker_status.js.
    participation_type = participant["participation_type"] or "regular"
    return (
        0 if participation_type == "regular" else 1,
        -detail_sort_rank(participant["detail"]),
        participant["joined_at"] or "",
    )


def is_admin_route() -> bool:
    return st.query_params.get("admin") == "1"


@st.cache_data(ttl=60, show_spinner=False)
def fetch_page_view_analytics(base_url, token, start_at, end_at):
    query = urllib.parse.urlencode({"from": start_at.isoformat(), "to": end_at.isoformat()})
    request = urllib.request.Request(
        f"{base_url}/admin/page-views.json?{query}",
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/json",
            "User-Agent": "StudyRoomAdminAnalytics/1.0",
        },
    )
    with urllib.request.urlopen(request, timeout=5) as response:
        payload = json.load(response)
    if not isinstance(payload, dict) or payload.get("ok") is not True or not isinstance(payload.get("rows"), list):
        raise ValueError("Unexpected page view analytics response")
    return payload


def render_page_view_usage(start_at, end_at):
    st.caption(
        "授業ページで在室状況の画像が読み込まれた回数です。再読み込みも含みます。"
        "匿名のため、同じ人の複数回の閲覧や、閲覧後に入室したかどうかは区別できません。"
        "Workerに残っている直近31日以内の記録を表示します。"
    )
    base_url = status_worker_base_url()
    token = get_config_value("STATUS_IMAGE_WEBHOOK_TOKEN")
    if not base_url or not token:
        st.info("@ROOMの集計を表示するには、状態画像Workerの接続設定が必要です。")
        return
    try:
        payload = fetch_page_view_analytics(base_url, token, start_at, end_at)
    except (OSError, ValueError):
        st.warning("@ROOMの集計を取得できませんでした。Workerの接続と設定を確認してください。")
        return
    rows = sorted(payload["rows"], key=lambda row: (row["date"], row["activity"], row["lesson"]))
    st.metric("授業ページ表示回数", f"{sum(row['views'] for row in rows):,}回")
    headers = [("date", "日付"), ("activity", "科目"), ("lesson", "授業回"), ("views", "表示回数")]
    st.download_button("@ROOM表示回数CSV", "\ufeff" + rows_to_csv(headers, rows),
                       file_name="studyroom_room_page_views.csv", mime="text/csv")
    if rows:
        frame = rows_to_dataframe(rows).rename(columns=dict(headers))
        st.bar_chart(frame.groupby("日付")["表示回数"].sum(), height=240, y_label="表示回数")
        st.dataframe(frame, width="stretch", hide_index=True)
    else:
        st.caption("指定期間に集計できる授業ページの記録はありません。")


def render_radio_usage(first_day, last_day):
    with get_conn() as conn:
        has_history = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'radio_playback_daily'"
        ).fetchone()
    if not has_history:
        st.info("この環境ではStudyRoom Radioの集計を開始していません。")
        return
    with get_conn() as conn:
        rows = [dict(row) for row in fetch_radio_usage(conn, first_day, last_day)]
    for row in rows:
        row["channel"] = ACTIVE_CHANNELS.get(row["channel"], {}).get("name", row["channel"])
    st.caption(
        "チャンネルを再生し始めた回数と、再生中に届いた状態更新に基づく延べ時間です。"
        "ミュート中も含みます。ブラウザを閉じた場合などは最後に状態を確認できた時点までを計上します。"
    )
    starts, duration = st.columns(2)
    starts.metric("Radio再生開始回数", f"{sum(row['starts'] for row in rows):,}回")
    total_seconds = sum(row["seconds"] for row in rows)
    duration.metric("Radio延べ再生時間", format_duration_seconds(total_seconds) if total_seconds else "0分")
    headers = [("date", "日付"), ("channel", "チャンネル"), ("starts", "再生開始回数"), ("minutes", "延べ再生時間（分）")]
    st.download_button("Radio再生集計CSV", "\ufeff" + rows_to_csv(headers, rows),
                       file_name="studyroom_radio_usage.csv", mime="text/csv")
    if rows:
        frame = rows_to_dataframe(rows)[[name for name, _ in headers]].rename(columns=dict(headers))
        st.bar_chart(frame.pivot(index="日付", columns="チャンネル", values="延べ再生時間（分）").fillna(0),
                     height=240, y_label="延べ再生時間（分）")
        st.dataframe(frame, width="stretch", hide_index=True)
    else:
        st.caption("指定期間に集計できるRadioの再生記録はありません。")


def render_usage_overview(active_rooms):
    st.subheader("期間別の利用状況")
    now = datetime.now(JST)
    today = now.date()
    start_col, end_col = st.columns(2)
    first_day = start_col.date_input("開始日", today - timedelta(days=29), max_value=today)
    last_day = end_col.date_input("終了日", today, max_value=today)
    if first_day <= last_day:
        start_at = datetime.combine(first_day, datetime.min.time(), tzinfo=JST)
        period_end = datetime.combine(last_day + timedelta(days=1), datetime.min.time(), tzinfo=JST)
        end_at = min(period_end, now)
        analytics = fetch_admin_analytics(start_at, end_at)
        first_join = analytics["first_join"]
        if first_join:
            st.caption(f"保存されている最初の入室記録：{first_join}（日本時間）")
            if first_day.isoformat() < first_join:
                st.info("指定期間の一部は、現在のデータベースに入室記録がありません。")
        else:
            st.info("現在のデータベースに入室記録はありません。")

        join_count = sum(row["join_count"] for row in analytics["daily"])
        study_seconds = sum(row["total_seconds"] for row in analytics["study_time"])
        joins, study = st.columns(2)
        joins.metric("期間内の入室回数", f"{join_count:,}回")
        study.metric("期間内の延べ学習時間", format_duration_seconds(study_seconds) if study_seconds else "0分")
        st.caption("学習時間は指定期間内に重なる時間を合算します。入室中の区間は最終更新まで含みます。")

        sections = (
            ("日別", "daily", "日別入室回数", "日別CSV", "studyroom_daily_usage.csv"),
            ("部屋別", "activity", "部屋別入室回数", "部屋別CSV", "studyroom_activity_usage.csv"),
            ("時間帯", "hourly", "時間帯別入室回数", "時間帯CSV", "studyroom_hourly_usage.csv"),
            ("学習時間", "study_time", "部屋別の延べ学習時間", "学習時間CSV", "studyroom_study_time_summary.csv"),
        )
        tabs = st.tabs([s[0] for s in sections] + ["@ROOM閲覧", "Radio再生", "アクセス経路"])
        for tab, (_, key, title, csv_label, filename) in zip(tabs, sections):
            headers = ANALYTICS_CSV_HEADERS[key]
            rows = analytics[key]
            with tab:
                st.download_button(csv_label, data="\ufeff" + rows_to_csv(headers, rows),
                                   file_name=filename, mime="text/csv")
                if rows:
                    frame = rows_to_dataframe(rows)[[name for name, _ in headers]].rename(columns=dict(headers))
                    axis_label, value_label = headers[0][1], headers[-1][1]
                    st.bar_chart(frame.set_index(axis_label)[[value_label]], height=240, y_label=value_label)
                    st.dataframe(frame, width="stretch", hide_index=True)
                else:
                    st.caption("指定期間に集計できる記録はありません。")
        with tabs[-3]:
            render_page_view_usage(start_at, period_end)
        with tabs[-2]:
            render_radio_usage(first_day, last_day)
        with tabs[-1]:
            with get_conn() as conn:
                visits = fetch_access_usage(conn, start_at, period_end)
            headers = [
                ("source", "経路"), ("visits", "訪問数"),
                ("entered", "入室に至った訪問数"), ("entry_rate", "入室率"),
                *((f"{key}_rate", label + "割合") for key, label in ACCESS_DEVICE_TYPES.items()),
            ]
            st.caption("指定期間にStudyRoomを開いた訪問が対象です。同じタブ・経路での再読み込みや再入室は1訪問として集計します。")
            frame = rows_to_dataframe(visits)[[key for key, _ in headers]].rename(columns=dict(headers))
            st.dataframe(frame, width="stretch", hide_index=True)
            csv_rows = [{key: str(row[key]) for key, _ in headers} for row in visits]
            st.download_button("アクセス経路CSV", "\ufeff" + rows_to_csv(headers, csv_rows),
                               file_name="studyroom_access.csv", mime="text/csv")
    else:
        st.error("終了日は開始日以降にしてください。")

    st.subheader("現在の部屋別人数")
    if active_rooms:
        st.dataframe(
            [{"部屋": row["activity"], "入室者": row["count"]} for row in active_rooms],
            width="stretch",
            hide_index=True,
        )
    else:
        st.caption("現在の入室者はいません。")


def render_admin_dashboard():
    admin_password = get_admin_password()
    if not admin_password:
        st.error("管理者パスワードが設定されていません。")
        st.caption("Streamlit Community CloudのSecretsに STUDY_ROOM_ADMIN_PASSWORD を設定してください。")
        st.stop()

    if "admin_authenticated" not in st.session_state:
        st.session_state.admin_authenticated = False

    if not st.session_state.admin_authenticated:
        st.title("StudyRoom Admin")
        entered_password = st.text_input("管理者パスワード", type="password")
        if st.button("ログイン", type="primary"):
            if hmac.compare_digest(entered_password, admin_password):
                st.session_state.admin_authenticated = True
                st.rerun()
            else:
                st.error("パスワードが違います。")
        st.stop()

    st.title("StudyRoom Admin")
    st.caption("この画面は管理者用です。通常画面からはリンクしていません。")

    action_col1, action_col2 = st.columns([1, 1])
    with action_col1:
        if st.button("最新の状態に更新", type="primary", use_container_width=True):
            st.rerun()
    with action_col2:
        if st.button("ログアウト", use_container_width=True):
            st.session_state.admin_authenticated = False
            st.rerun()

    feedback_total, event_total, survey_total, active_rooms = fetch_admin_stats()
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("現在の入室者", f"{sum(row['count'] for row in active_rooms):,}人")
    c2.metric("意見・要望", f"{feedback_total:,}件")
    c3.metric("入退室履歴", f"{event_total:,}件")
    c4.metric("退室アンケート", f"{survey_total:,}件")

    overview_tab, events_tab, survey_tab, feedback_tab = st.tabs(
        ["利用状況", "入退室履歴", "退室アンケート", "意見・要望"]
    )

    with overview_tab:
        render_usage_overview(active_rooms)

    with events_tab:
        event_rows = fetch_presence_events(limit=500)
        st.download_button(
            "入退室履歴CSVをダウンロード",
            data="\ufeff" + presence_events_csv(event_rows),
            file_name="studyroom_presence_events.csv",
            mime="text/csv",
            use_container_width=True,
        )
        if event_rows:
            st.dataframe(
                [
                    {
                        "日時": row["created_at"],
                        "種別": row["event_type"],
                        "アクセス経路": ACCESS_SOURCES.get(row["access_via"], ""),
                        "ニックネーム": row["nickname"] or "",
                        "部屋": row["activity"] or "",
                        "授業回": row["detail"] or "",
                        "コメント": row["comment"] or "",
                        "状態": row["mood"] or "",
                        "体感難易度": row["difficulty"] or "",
                        "部屋人数": row["room_count"],
                        "全体人数": row["total_count"],
                    }
                    for row in event_rows
                ],
                use_container_width=True,
                hide_index=True,
            )
        else:
            st.caption("入退室履歴はまだありません。")

    with survey_tab:
        survey_rows = fetch_exit_surveys(limit=500)
        st.download_button(
            "退室アンケートCSVをダウンロード",
            data="\ufeff" + exit_surveys_csv(survey_rows),
            file_name="studyroom_exit_surveys.csv",
            mime="text/csv",
            use_container_width=True,
        )
        if survey_rows:
            survey_display_rows = [
                {
                    "日時": row["created_at"],
                    "理解度": UNDERSTANDING_LABELS.get(row["understanding"], row["understanding"]),
                    "ニックネーム": row["nickname"] or "",
                    "部屋": row["activity"] or "",
                    "授業回": row["detail"] or "",
                    "学習時間（分）": row["total_minutes"] or 0,
                }
                for row in survey_rows
            ]
            survey_df = pd.DataFrame(survey_display_rows)
            summary_df = (
                survey_df.groupby(["部屋", "授業回", "理解度"], dropna=False)
                .size()
                .reset_index(name="回答数")
            )
            st.subheader("回答集計")
            st.dataframe(summary_df, use_container_width=True, hide_index=True)
            st.subheader("回答一覧")
            st.dataframe(survey_df, use_container_width=True, hide_index=True)
        else:
            st.caption("退室アンケートの回答はまだありません。")

    with feedback_tab:
        feedback_rows = fetch_feedback(limit=500)
        st.download_button(
            "意見・要望CSVをダウンロード",
            data="\ufeff" + feedback_csv(feedback_rows),
            file_name="studyroom_feedback.csv",
            mime="text/csv",
            use_container_width=True,
        )
        if feedback_rows:
            for row in feedback_rows[:50]:
                st.markdown(
                    f"**{safe_text(row['category'])}** "
                    f"<span style='opacity:.65'>{safe_text(row['created_at'])}</span>",
                    unsafe_allow_html=True,
                )
                st.caption(
                    f"{row['nickname'] or '未入室'} / {row['activity'] or '-'} / {row['detail'] or '-'}"
                )
                st.write(row["body"])
        else:
            st.caption("意見・要望はまだありません。")


RADIO_CHANNELS = load_remote_channels(get_config_value("STUDY_ROOM_RADIO_MEDIA_BASE_URL") or RADIO_MEDIA_BASE_URL)
init_db()

if is_admin_route():
    render_admin_dashboard()
    st.stop()

def record_current_access():
    visit_id = st.session_state.get("access_visit_id")
    if not valid_visit_id(visit_id):
        return
    try:
        with get_conn() as conn:
            save_access_visit(
                conn, visit_id, st.session_state.access_source,
                access_device(st.context.headers.get("User-Agent")),
                st.session_state.access_started_at, st.session_state.get("access_entered_at"),
            )
    except sqlite3.Error:
        logging.getLogger(__name__).warning("Could not record anonymous StudyRoom access", exc_info=True)


def receive_access_visit():
    visit_id = st.session_state["access_visit"].get("visit")
    if valid_visit_id(visit_id):
        st.session_state.access_visit_id = visit_id
        record_current_access()


if "access_source" not in st.session_state:
    st.session_state.access_source = access_source(query_value("source"))
    st.session_state.access_started_at = now_iso()
    st.session_state.access_fallback = uuid.uuid4().hex

visit_component = st.components.v2.component("studyroom_access_visit", js=VISIT_COMPONENT_JS)
visit_component(
    key="access_visit", height=0,
    data={"source": st.session_state.access_source, "fallback": st.session_state.access_fallback},
    on_visit_change=receive_access_visit,
)

saved_preferences = load_saved_preferences()
course_lesson_request = get_course_lesson_request()

if "session_id" not in st.session_state:
    query_session_id = valid_session_id(query_value("sid"))
    saved_session_id = valid_session_id(saved_value(saved_preferences, "session_id", ""))
    st.session_state.session_id = query_session_id or saved_session_id or str(uuid.uuid4())
if "joined" not in st.session_state:
    st.session_state.joined = False
if "nickname" not in st.session_state:
    st.session_state.nickname = saved_value(saved_preferences, "nickname", "")
if "avatar" not in st.session_state:
    st.session_state.avatar = normalize_avatar(saved_value(saved_preferences, "avatar", DEFAULT_AVATAR))
if "avatar_color" not in st.session_state:
    st.session_state.avatar_color = normalize_avatar_color(saved_value(saved_preferences, "avatar_color", DEFAULT_AVATAR_COLOR))
if "comment" not in st.session_state:
    st.session_state.comment = saved_value(saved_preferences, "comment", DEFAULT_COMMENT)
if "activity" not in st.session_state:
    st.session_state.activity = saved_value(saved_preferences, "activity", ACTIVITY_OPTIONS[0], ACTIVITY_OPTIONS)
if "detail" not in st.session_state:
    st.session_state.detail = saved_value(saved_preferences, "detail", "第1回", DETAIL_OPTIONS)
if "mood" not in st.session_state:
    st.session_state.mood = saved_value(saved_preferences, "mood", DEFAULT_MOOD, MOOD_OPTIONS)
if "difficulty" not in st.session_state:
    st.session_state.difficulty = normalize_difficulty(saved_value(saved_preferences, "difficulty", DEFAULT_DIFFICULTY))
if "participation_type" not in st.session_state:
    st.session_state.participation_type = "regular"
if "expires_at" not in st.session_state:
    st.session_state.expires_at = None
if "quick_join_registered_key" not in st.session_state:
    st.session_state.quick_join_registered_key = None
if "takeover_loaded_id" not in st.session_state:
    st.session_state.takeover_loaded_id = None
if "last_study_summary" not in st.session_state:
    st.session_state.last_study_summary = None
if "last_feedback_at" not in st.session_state:
    st.session_state.last_feedback_at = None

existing_participant = fetch_participant(st.session_state.session_id)
if existing_participant and not st.session_state.joined:
    st.session_state.nickname = existing_participant["nickname"] or st.session_state.nickname
    st.session_state.avatar = normalize_avatar(existing_participant["avatar"] or st.session_state.avatar)
    st.session_state.avatar_color = normalize_avatar_color(existing_participant["avatar_color"] or st.session_state.avatar_color)
    st.session_state.comment = existing_participant["comment"] or st.session_state.comment
    st.session_state.activity = existing_participant["activity"] or st.session_state.activity
    st.session_state.detail = existing_participant["detail"] or st.session_state.detail
    st.session_state.mood = existing_participant["mood"] or st.session_state.mood
    st.session_state.difficulty = normalize_difficulty(existing_participant["difficulty"])
    st.session_state.participation_type = existing_participant["participation_type"] or "regular"
    st.session_state.expires_at = existing_participant["expires_at"]
    st.session_state.joined = True

takeover_id = query_value("takeover").strip()
if (
    takeover_id
    and takeover_id != st.session_state.session_id
    and takeover_id != st.session_state.takeover_loaded_id
):
    takeover_row = fetch_participant(takeover_id)
    if takeover_row:
        st.session_state.session_id = takeover_row["session_id"]
        st.session_state.nickname = takeover_row["nickname"] or QUICK_JOIN_NICKNAME
        st.session_state.avatar = normalize_avatar(takeover_row["avatar"] or DEFAULT_AVATAR)
        st.session_state.avatar_color = normalize_avatar_color(takeover_row["avatar_color"] or DEFAULT_AVATAR_COLOR)
        st.session_state.comment = takeover_row["comment"] or DEFAULT_COMMENT
        st.session_state.activity = takeover_row["activity"] or ACTIVITY_OPTIONS[0]
        st.session_state.detail = takeover_row["detail"] or "第1回"
        st.session_state.mood = takeover_row["mood"] or DEFAULT_MOOD
        st.session_state.difficulty = normalize_difficulty(takeover_row["difficulty"])
        st.session_state.participation_type = takeover_row["participation_type"] or "quick"
        st.session_state.expires_at = takeover_row["expires_at"]
        st.session_state.joined = True
        st.session_state.quick_join_registered_key = None
        st.session_state.takeover_loaded_id = takeover_id

quick_join_request = get_quick_join_request()
quick_join_error = None
course_lesson_error = None
if quick_join_request:
    quick_join_error = quick_join_request.get("error")
    if not quick_join_error:
        quick_join_key = f"{quick_join_request['course_code']}:{quick_join_request['detail']}"
        registered_expires_dt = parse_iso_datetime(st.session_state.expires_at)
        registered_expired = registered_expires_dt and registered_expires_dt <= datetime.now(JST)
        should_register_quick_join = (
            st.session_state.quick_join_registered_key != quick_join_key
            or (registered_expired and not st.session_state.joined)
        )
        if should_register_quick_join:
            expires_at = (
                datetime.now(JST) + timedelta(minutes=QUICK_JOIN_TIMEOUT_MINUTES)
            ).isoformat(timespec="seconds")
            st.session_state.nickname = QUICK_JOIN_NICKNAME
            st.session_state.avatar = QUICK_JOIN_AVATAR
            st.session_state.avatar_color = DEFAULT_AVATAR_COLOR
            st.session_state.comment = QUICK_JOIN_COMMENT
            st.session_state.activity = quick_join_request["activity"]
            st.session_state.detail = quick_join_request["detail"]
            st.session_state.mood = QUICK_JOIN_MOOD
            st.session_state.difficulty = QUICK_JOIN_DIFFICULTY
            st.session_state.participation_type = "quick"
            st.session_state.expires_at = expires_at
            st.session_state.joined = True
            st.session_state.quick_join_registered_key = quick_join_key
            st.session_state.last_study_summary = None
            upsert_presence(
                st.session_state.session_id,
                QUICK_JOIN_NICKNAME,
                QUICK_JOIN_AVATAR,
                DEFAULT_AVATAR_COLOR,
                QUICK_JOIN_COMMENT,
                quick_join_request["activity"],
                quick_join_request["detail"],
                QUICK_JOIN_MOOD,
                QUICK_JOIN_DIFFICULTY,
                event_type="入室",
                participation_type="quick",
                expires_at=expires_at,
            )
elif course_lesson_request:
    course_lesson_error = course_lesson_request.get("error")
    requested_key = (
        f"{course_lesson_request['course_code']}:{course_lesson_request['detail']}"
        if not course_lesson_error
        else None
    )
    if not course_lesson_error:
        if st.session_state.participation_type == "quick" and st.session_state.joined:
            st.session_state.participation_type = "regular"
            st.session_state.expires_at = None
            st.session_state.activity = course_lesson_request["activity"]
            st.session_state.detail = course_lesson_request["detail"]
        elif not st.session_state.joined and st.session_state.quick_join_registered_key != requested_key:
            st.session_state.activity = course_lesson_request["activity"]
            st.session_state.detail = course_lesson_request["detail"]
            st.session_state.quick_join_registered_key = requested_key

if st.session_state.participation_type != "quick" and st.session_state.nickname != QUICK_JOIN_NICKNAME:
    persist_preferences_to_browser(current_preferences())

if quick_join_request:
    render_quick_checkin_page(quick_join_request, quick_join_error)
    st.stop()

sync_session_id_to_url()

@st.fragment(run_every="10s")
def radio_listener_summary():
    with get_conn() as conn:
        listeners = active_listeners(conn)
    channel_counts = {channel: 0 for channel in RADIO_CHANNELS}
    for channel in listeners.values():
        if channel in channel_counts:
            channel_counts[channel] += 1
    counts = "".join(
        '<span class="radio-listener-tag">'
        f'<span class="radio-listener-icon" aria-hidden="true">{safe_text(info["icon"])}</span>'
        f'<span>{safe_text(info["name"])} {channel_counts[channel]}人</span>'
        '</span>'
        for channel, info in RADIO_CHANNELS.items()
    )
    st.html(
        '<div class="radio-listeners">'
        f'<strong>🎧 Radioで再生中 {len(listeners)}人</strong>'
        f'<div class="radio-listener-channels">{counts}</div>'
        '</div>'
    )


@st.fragment
def radio_player_area():
    if st.session_state.joined:
        render_radio(get_conn, st.session_state.session_id, RADIO_CHANNELS)
    else:
        st.caption("入室すると学習用BGMを再生できます。")


def render_join_form(course_request):
    if course_request and course_request.get("error"):
        st.error(course_request["error"])

    with st.container(key="join_panel", width=620), st.form("join_room"):
        st.subheader("オンライン自習室に入室", anchor=False)
        with st.container(key="join_fields", width=536):
            name_col, room_col = st.columns(2, gap="small")
            with name_col:
                with field_help(
                    "ニックネーム",
                    "本名や学籍番号は入力しないでください。全角10文字、または半角20文字以内です。",
                    key="join-nickname",
                ):
                    nickname = st.text_input(
                        "ニックネーム",
                        value=st.session_state.nickname,
                        placeholder="例：でこぴん",
                        label_visibility="collapsed",
                        width=260,
                    )
            with room_col:
                activity = st.selectbox(
                    "入室する部屋",
                    ACTIVITY_OPTIONS,
                    index=ACTIVITY_OPTIONS.index(st.session_state.activity)
                    if st.session_state.activity in ACTIVITY_OPTIONS else 0,
                    width=260,
                )
        with st.container(key="join_action", horizontal=True, horizontal_alignment="center"):
            submitted = st.form_submit_button("入室する", type="primary", width=152)
        if not submitted:
            return

        nickname = nickname.strip()
        nickname_error = validate_nickname(nickname)
        if nickname_error:
            st.error(nickname_error)
            return

    avatar = normalize_avatar(st.session_state.avatar)
    if validate_avatar(avatar):
        avatar = DEFAULT_AVATAR
    comment = st.session_state.comment.strip() or DEFAULT_COMMENT
    if validate_comment(comment):
        comment = DEFAULT_COMMENT
    detail = (
        course_request["detail"]
        if course_request and course_request.get("activity") == activity and activity not in ROOMS_WITHOUT_LESSONS
        else "その他"
    )

    upsert_presence(
        st.session_state.session_id,
        nickname,
        avatar,
        st.session_state.avatar_color,
        comment=comment,
        activity=activity,
        detail=detail,
        mood=st.session_state.mood,
        difficulty=st.session_state.difficulty,
        event_type="入室",
        access_via=st.session_state.access_source,
    )
    if "access_entered_at" not in st.session_state:
        st.session_state.access_entered_at = now_iso()
        record_current_access()
    st.session_state.update(
        nickname=nickname,
        avatar=avatar,
        comment=comment,
        activity=activity,
        detail=detail,
        participation_type="regular",
        expires_at=None,
        quick_join_registered_key=None,
        last_study_summary=None,
        room_lesson_picker=None,
        joined=True,
    )
    st.rerun()


def render_sidebar_notice():
    if st.session_state.participation_type == "quick" and st.session_state.joined:
        st.markdown(
            f"""
            <div class="sidebar-notice">
              授業ページからの簡易参加です。表示名や状態は固定され、{QUICK_JOIN_TIMEOUT_MINUTES}分後に自動退室扱いになります。
            </div>
            """,
            unsafe_allow_html=True,
        )
    else:
        st.markdown(
            f"""
            <div class="sidebar-notice">
              ここは発言しなくても参加できる自習室です。顔出し・音声・チャットなしで、同じ時間に学んでいる人の気配を感じられます。
              <br><br>
              入室後、ブラウザを閉じるなどして更新が止まった場合、{PRESENCE_TIMEOUT_MINUTES}分後に自動退室扱いになります。
              退室ボタンを押すと、今回取り組んだ科目ごとの学習時間を確認できます。
              <br><br>
              教室の表示は10秒ごとに更新されます。
              ニックネームやコメントには、本名・学籍番号などの個人情報を書かないでください。
              <br><br>
              表示テーマは「System」または「Light」をお使いください。
            </div>
            """,
            unsafe_allow_html=True,
        )


def move_to_study_room(activity, detail):
    if not st.session_state.joined or activity not in ACTIVITY_OPTIONS or detail not in DETAIL_OPTIONS:
        return

    upsert_presence(
        st.session_state.session_id,
        st.session_state.nickname,
        st.session_state.avatar,
        st.session_state.avatar_color,
        st.session_state.comment,
        activity,
        detail,
        st.session_state.mood,
        st.session_state.difficulty,
        event_type="更新",
        switch_segment=True,
    )
    st.session_state.update(activity=activity, detail=detail, room_selection_changed=True, room_lesson_picker=None)


def toggle_room_lesson_picker(activity):
    selected = st.session_state.get("room_lesson_picker")
    st.session_state.room_lesson_picker = None if selected == activity else activity


def render_room_lessons(activity):
    st.caption(f"現在の授業回は {st.session_state.detail} です。")
    with st.container(horizontal=True, gap="small"):
        for detail in DETAIL_OPTIONS:
            st.button(
                detail,
                key=f"room_lesson_{activity}_{detail}",
                disabled=detail == st.session_state.detail,
                on_click=move_to_study_room,
                args=(activity, detail),
            )


def render_room_move_button(activity, label, *, disabled=False):
    st.button(
        label,
        key=f"move_to_{activity}",
        help="入室後に部屋を移動できます。" if disabled else f"{activity}に移動します。",
        disabled=disabled,
        on_click=move_to_study_room,
        args=(activity, "その他"),
    )


with st.sidebar:
    with st.container(key="sidebar_studyroom_brand", gap=None):
        logo_dir = Path(__file__).with_name("static")
        white_logo = b64encode((logo_dir / "studyroom-logo-white.webp").read_bytes()).decode("ascii")
        mocha_logo = b64encode((logo_dir / "studyroom-logo-mocha.webp").read_bytes()).decode("ascii")
        cream_bubble = b64encode((logo_dir / "studyroom-logo-cream-bubble.webp").read_bytes()).decode("ascii")
        st.html(
            "<details><summary><h1>"
            f'<img class="brand-logo-white" src="data:image/webp;base64,{white_logo}" alt="StudyRoom">'
            f'<span class="brand-logo-mocha" role="img" aria-label="StudyRoom" '
            f"style=\"--brand-mocha-art: url('data:image/webp;base64,{mocha_logo}'); "
            f"--brand-bubble-art: url('data:image/webp;base64,{cream_bubble}')\"></span>"
            "</h1></summary></details>"
            "<p>みんなのオンライン自習室</p>"
        )
    sidebar_status = st.empty()
    if st.session_state.joined:
        with st.container(key="sidebar_exit"):
            if st.button("退室して学習記録を表示する", width="stretch"):
                st.session_state.last_study_summary = leave_room(st.session_state.session_id)
                st.session_state.joined = False
                st.session_state.participation_type = "regular"
                st.session_state.expires_at = None
                st.session_state.classroom_comment_open = False
                st.session_state.detail = "その他"
                st.session_state.room_lesson_picker = None
                st.session_state.quick_join_registered_key = None
                clear_room_link_params()
                st.rerun()
    else:
        render_sidebar_notice()
    st.divider()

    if quick_join_error:
        st.error(quick_join_error)
    elif course_lesson_error and st.session_state.joined:
        st.error(course_lesson_error)

    if st.session_state.participation_type == "quick" and st.session_state.joined:
        st.header("簡易参加中")
        st.caption("授業ページから自動で入室しています。名前や状態は固定表示です。")
        difficulty_label = DIFFICULTY_META.get(
            st.session_state.difficulty,
            DIFFICULTY_META["ふつう"],
        )["label"]
        st.markdown(
            f"""
            <div class="sidebar-notice">
              <strong>{safe_text(st.session_state.activity)} / {safe_text(st.session_state.detail)}</strong>
              表示名：{safe_text(st.session_state.nickname)}<br>
              コメント：{safe_text(st.session_state.comment)}<br>
              状態：{safe_text(st.session_state.mood)}<br>
              体感：{safe_text(difficulty_label)}
            </div>
            """,
            unsafe_allow_html=True,
        )
    elif st.session_state.joined:
        with st.container(key="sidebar_profile_panel"), st.form("studyroom_sidebar_profile"):
            st.subheader("表示情報の変更", anchor=False)
            with field_help(
                "ニックネーム",
                "本名や学籍番号は入力しない運用を想定しています。全角10文字、または半角20文字以内です。",
                key="profile-nickname",
            ):
                nickname = st.text_input(
                    "ニックネーム",
                    value=st.session_state.nickname,
                    placeholder="例：でこぴん",
                    label_visibility="collapsed",
                    key="sidebar_nickname",
                )
            with field_help(
                "アイコンの文字",
                "文字や絵文字を1つ設定できます。空欄の場合は 🧑‍💻 が表示されます。設定した文字は授業ページの教室画像にも反映されます。",
                key="profile-avatar",
            ):
                avatar = st.text_input(
                    "アイコンの文字",
                    value="" if st.session_state.avatar == DEFAULT_AVATAR else st.session_state.avatar,
                    placeholder=DEFAULT_AVATAR,
                    label_visibility="collapsed",
                    key="sidebar_avatar",
                )
            current_avatar_color = normalize_avatar_color(st.session_state.avatar_color)
            with field_help(
                "アイコンの色",
                "アイコンの背景色を選びます。設定した色は授業ページの教室画像にも反映されます。",
                key="profile-avatar-color",
            ):
                avatar_color_label = st.selectbox(
                    "アイコンの色",
                    list(AVATAR_COLOR_OPTIONS.keys()),
                    index=list(AVATAR_COLOR_OPTIONS.values()).index(current_avatar_color),
                    label_visibility="collapsed",
                    key="sidebar_avatar_color",
                )
            avatar_color = AVATAR_COLOR_OPTIONS[avatar_color_label]
            with field_help(
                "学習状態",
                "「動画視聴中」や「復習中」など、今の学習の様子を選びます。選んだ状態は、教室の自分の机に表示されます。",
                key="profile-mood",
            ):
                mood = st.selectbox(
                    "学習状態",
                    MOOD_OPTIONS,
                    index=MOOD_OPTIONS.index(st.session_state.mood)
                    if st.session_state.mood in MOOD_OPTIONS else 0,
                    label_visibility="collapsed",
                    key="sidebar_mood",
                )
            with field_help(
                "体感難易度",
                "具体的な内容は表示せず、参加者カードに体感難易度だけを表示します。",
                key="profile-difficulty",
            ):
                difficulty = st.selectbox(
                    "体感難易度",
                    DIFFICULTY_OPTIONS,
                    index=DIFFICULTY_OPTIONS.index(normalize_difficulty(st.session_state.difficulty)),
                    label_visibility="collapsed",
                    key="sidebar_difficulty",
                )

            changes_submitted = st.form_submit_button("変更を反映", width="stretch")

        if changes_submitted:
            cleaned = nickname.strip() or st.session_state.nickname
            cleaned_avatar = normalize_avatar(avatar)
            nickname_error = validate_nickname(cleaned)
            avatar_error = validate_avatar(cleaned_avatar)
            if nickname_error:
                st.error(nickname_error)
            elif avatar_error:
                st.error(avatar_error)
            else:
                st.session_state.nickname = cleaned
                st.session_state.avatar = cleaned_avatar
                st.session_state.avatar_color = avatar_color
                st.session_state.mood = mood
                st.session_state.difficulty = difficulty
                st.session_state.participation_type = "regular"
                st.session_state.expires_at = None
                st.session_state.quick_join_registered_key = None
                upsert_presence(
                    st.session_state.session_id,
                    cleaned,
                    cleaned_avatar,
                    avatar_color,
                    st.session_state.comment,
                    st.session_state.activity,
                    st.session_state.detail,
                    mood,
                    difficulty,
                    event_type="更新",
                )
                persist_preferences_to_browser(current_preferences())
                st.success("表示を更新しました。")

    st.divider()
    st.subheader("相談・お問い合わせ", anchor=False)
    st.link_button("Discordで相談・情報交換", DISCORD_INVITE_URL, width="stretch")
    st.caption("利用にはDiscordアカウントが必要です。")

    st.markdown("**意見・要望**")
    with st.form("feedback_form", clear_on_submit=True, border=False):
        st.caption("StudyRoomの改善提案や不具合をお知らせください。")
        feedback_category = st.selectbox(
            "種類",
            ["使いやすさ", "機能要望", "不具合", "その他"],
        )
        with field_help(
            "内容",
            f"{FEEDBACK_MAX_CHARS}文字以内で入力してください。授業内容の質問や緊急の連絡には使用しないでください。",
            key="feedback-body",
        ):
            feedback_body = st.text_area(
                "内容",
                placeholder="気づいたこと、ほしい機能、使いにくい点など",
                height=110,
                label_visibility="collapsed",
            )
        feedback_submitted = st.form_submit_button("送信する", use_container_width=True)

    if feedback_submitted:
        cleaned_feedback = feedback_body.strip()
        feedback_error = validate_feedback(cleaned_feedback)
        now = datetime.now(JST)
        last_feedback_at = st.session_state.last_feedback_at
        if feedback_error:
            st.error(feedback_error)
        elif last_feedback_at and (now - last_feedback_at).total_seconds() < FEEDBACK_COOLDOWN_SECONDS:
            st.error("連続送信は少し時間をおいてからお願いします。")
        else:
            feedback_payload = {
                "session_id": st.session_state.session_id,
                "nickname": st.session_state.nickname if st.session_state.joined else "",
                "activity": st.session_state.activity if st.session_state.joined else "",
                "detail": st.session_state.detail if st.session_state.joined else "",
                "category": feedback_category,
                "body": cleaned_feedback,
                "created_at": now_iso(),
            }
            webhook_ok, webhook_error = send_feedback_webhook(feedback_payload)
            if not webhook_ok:
                st.error(f"送信できませんでした。時間をおいてもう一度お試しください。{webhook_error}")
                st.stop()

            add_feedback(
                feedback_payload["session_id"],
                feedback_payload["nickname"],
                feedback_payload["activity"],
                feedback_payload["detail"],
                feedback_payload["category"],
                feedback_payload["body"],
            )
            st.session_state.last_feedback_at = now
            st.success("送信しました。ありがとうございます。")

    st.divider()
    if st.session_state.joined:
        render_sidebar_notice()
    st.markdown('<div class="sidebar-credit">Copyright 2026 Yosuke Tsuchiya</div>', unsafe_allow_html=True)


@st.fragment(run_every="10s")
def live_area():
    if st.session_state.joined:
        expires_at = st.session_state.expires_at
        expires_dt = parse_iso_datetime(expires_at)
        if st.session_state.participation_type == "quick" and expires_dt and expires_dt <= datetime.now(JST):
            st.session_state.joined = False
        else:
            upsert_presence(
                st.session_state.session_id,
                st.session_state.nickname,
                st.session_state.avatar,
                st.session_state.avatar_color,
                st.session_state.comment,
                st.session_state.activity,
                st.session_state.detail,
                st.session_state.mood,
                st.session_state.difficulty,
                participation_type=st.session_state.participation_type,
                expires_at=expires_at,
            )
            sync_status_summary(refresh=True)

    registered_participants = list(fetch_participants())
    participants = registered_participants + load_unchecked_participants()
    entered_count = sum((p["participation_type"] or "regular") == "regular" for p in registered_participants)
    radio_playback = {}
    if RADIO_CHANNELS:
        with get_conn() as conn:
            radio_playback = active_listeners(conn, audible_only=False)
        sync_room_radio_badges(radio_playback)
    unique_activities = len({p["activity"] for p in participants})

    with sidebar_status.container():
        st.html(
            f"""
            <div class="sidebar-stats">
              <div class="sidebar-stat">
                <div class="sidebar-stat-label">学習中</div>
                <div class="sidebar-stat-value">{len(participants)}人</div>
              </div>
              <div class="sidebar-stat">
                <div class="sidebar-stat-label">部屋数</div>
                <div class="sidebar-stat-value">{unique_activities}</div>
              </div>
              <div class="sidebar-stat">
                <div class="sidebar-stat-label">入室中</div>
                <div class="sidebar-stat-value">{entered_count}人</div>
              </div>
            </div>
            """,
        )

    if not participants:
        st.info("現在はまだ誰もいません。最初の一人として入室してみてください。")

    members_by_activity = {activity: [] for activity in ACTIVITY_OPTIONS}
    for participant in participants:
        members_by_activity.setdefault(participant["activity"], []).append(participant)

    active_rooms = [
        (activity, members)
        for activity, members in members_by_activity.items()
        if members or (st.session_state.joined and activity == st.session_state.activity)
    ]
    empty_rooms = [
        (activity, members)
        for activity, members in members_by_activity.items()
        if not members and not (st.session_state.joined and activity == st.session_state.activity)
    ]
    active_rooms.sort(key=lambda item: room_sort_key(item[0], item[1]))

    for activity, room_members in active_rooms:
        room_members = sorted(room_members, key=participant_sort_key)
        activity_text = safe_text(activity)
        is_my_room = st.session_state.joined and activity == st.session_state.activity
        room_count_text = f"{len(room_members)}人が学習中"
        recent_counts = fetch_recent_activity_entry_counts(activity)
        recent_24h_text = f"最近24h {recent_counts['24h']}人"
        recent_7d_text = f"最近7日 {recent_counts['7d']}人"
        tags = [f'<span class="room-count">{room_count_text}</span>']
        tags.append(f'<span class="room-tag recent">{safe_text(recent_24h_text)}</span>')
        tags.append(f'<span class="room-tag recent">{safe_text(recent_7d_text)}</span>')
        counts_html = "".join(tags)
        member_cards = []
        for seat_index, p in enumerate(room_members):
            mine = p["session_id"] == st.session_state.session_id
            label = safe_text(p["nickname"])
            avatar_text = safe_text(normalize_avatar(p["avatar"]))
            avatar_color = normalize_avatar_color(p["avatar_color"])
            participation_type = p["participation_type"] or "regular"
            is_indirect_presence = participation_type in {"quick", "unchecked"}
            lesson_viewing = participation_type == "unchecked"
            avatar_style = "" if is_indirect_presence else f' style="background:{safe_text(avatar_color)};"'
            avatar_class = "avatar lesson-viewing-avatar" if lesson_viewing else "avatar"
            you_badge_html = '<span class="you-badge">あなた</span>' if mine else ""
            radio_channel = RADIO_CHANNELS.get(radio_playback.get(p["session_id"]))
            radio_badge = (
                f'<span class="radio-channel-badge" role="img" aria-label="{safe_text(radio_channel["name"])}を再生中" '
                f'title="{safe_text(radio_channel["name"])}を再生中">{safe_text(radio_channel["icon"])}</span>'
                if radio_channel else ""
            )
            comment_text = safe_text(p["comment"] or "一緒に学習中")
            detail_text = safe_text(p["detail"] or "学習中")
            mood_text = safe_text(LESSON_VIEWING_LABEL if lesson_viewing else p["mood"] or "学習中")
            time_icon = "⏳" if is_indirect_presence else "⏱"
            time_text = (
                remaining_checkin_time(p["expires_at"])
                if is_indirect_presence
                else elapsed_study_time(p["joined_at"])
            )
            time_text = safe_text(time_text)
            difficulty_meta = DIFFICULTY_META.get(normalize_difficulty(p["difficulty"]))
            difficulty_html = ""
            if difficulty_meta:
                difficulty_class = safe_text(difficulty_meta["class"])
                difficulty_label = safe_text(difficulty_meta["label"])
                difficulty_html = f'<span class="card-difficulty {difficulty_class}">{difficulty_label}</span>'
            else:
                difficulty_html = '<span class="card-difficulty placeholder">体感</span>'
            card_class = "room-card"
            if mine:
                card_class += " my-card"
            if is_indirect_presence:
                card_class += " quick-checkin-card"
            member_cards.append(
                f'<div class="room-seat" style="--room-seat-index: {seat_index}">'
                f'<div class="{card_class}">'
                '<div class="seat-note">'
                '<div class="card-top">'
                f'<div class="{avatar_class}"{avatar_style}>{avatar_text}{radio_badge}{you_badge_html}</div>'
                '<div class="participant-name">'
                '<div>'
                f'<strong>{label}</strong>'
                '</div>'
                '</div>'
                '</div>'
                '</div>'
                '<div class="desk-surface">'
                f'<div class="profile-comment">{comment_text}</div>'
                '<div class="card-meta-row">'
                '<div class="desk-info-row">'
                '<span class="desk-info-icon">🗂️</span>'
                '<span class="desk-info-line">'
                f'<span class="desk-info-text">{detail_text}</span>'
                f'{difficulty_html}'
                '</span>'
                '</div>'
                '</div>'
                '<div class="desk-info-row">'
                '<span class="desk-info-icon" aria-hidden="true">📖</span>'
                f'<span class="desk-info-text">{mood_text}</span>'
                '</div>'
                '<div class="desk-info-row">'
                f'<span class="desk-info-icon">{time_icon}</span>'
                f'<span class="desk-info-text">{time_text}</span>'
                '</div>'
                '</div>'
                '</div>'
                '</div>'
            )

        members_html = "".join(member_cards)
        desk_html = f'<div class="room-desk-area"><div class="room-members">{members_html}</div></div>'
        if is_my_room:
            with st.container(key="current_classroom", gap=None):
                with st.container(key="current_classroom_controls", gap=None):
                    with st.container(key="current_board", horizontal=True, vertical_alignment="bottom", gap="small"):
                        st.html(
                            '<div class="room-heading">'
                            f'<h3 title="{activity_text}">📘 {activity_text}</h3>'
                            f'<div class="room-counts">{counts_html}</div>'
                            '</div>'
                        )
                        if activity not in ROOMS_WITHOUT_LESSONS:
                            with st.container(key="current_board_action", width="content"):
                                st.button(
                                    "授業回を変更",
                                    key=f"current_lesson_{activity}",
                                    on_click=toggle_room_lesson_picker,
                                    args=(activity,),
                                )
                    if activity not in ROOMS_WITHOUT_LESSONS and st.session_state.get("room_lesson_picker") == activity:
                        with st.container(key="current_lesson_picker"):
                            render_room_lessons(activity)
                st.html(desk_html)
        else:
            room_stats = f"{room_count_text}　{recent_24h_text} / {recent_7d_text}"
            with st.expander(f"**📘 {activity}**\n{room_stats}"):
                if st.session_state.joined and activity in ACTIVITY_OPTIONS:
                    with st.container(key=f"occupied_room_action_{ACTIVITY_OPTIONS.index(activity)}", width="content"):
                        render_room_move_button(activity, "この部屋に移動")
                st.html(desk_html)

    if empty_rooms:
        with st.expander("空き部屋一覧", expanded=st.session_state.joined):
            with st.container(key="empty_room_list", horizontal=True):
                for activity, _ in empty_rooms:
                    render_room_move_button(
                        activity,
                        f"📘 {activity}",
                        disabled=not st.session_state.joined,
                    )

    if st.session_state.pop("room_selection_changed", False):
        persist_preferences_to_browser(current_preferences())


def toggle_classroom_comment():
    state = st.session_state
    state.classroom_comment_open = not state.get("classroom_comment_open", False)
    if state.classroom_comment_open:
        state.classroom_comment_draft = "" if state.comment == DEFAULT_COMMENT else state.comment
        state.classroom_comment_error = None


def save_classroom_comment():
    state = st.session_state
    comment = state.classroom_comment_draft.strip() or DEFAULT_COMMENT
    state.classroom_comment_error = validate_comment(comment)
    if state.classroom_comment_error:
        return
    if comment != state.comment:
        upsert_presence(
            state.session_id,
            state.nickname,
            state.avatar,
            state.avatar_color,
            comment,
            state.activity,
            state.detail,
            state.mood,
            state.difficulty,
            event_type="更新",
        )
        state.comment = comment
        state.classroom_comment_saved = True
    state.classroom_comment_open = False


def render_classroom_comment():
    has_comment = st.session_state.comment not in ("", DEFAULT_COMMENT)
    with st.container(key="classroom_comment_tools", gap=None):
        st.button(
            "ひとことを編集" if has_comment else "ひとことを書く",
            key="classroom_comment_toggle",
            icon="💬",
            on_click=toggle_classroom_comment,
        )
        if st.session_state.get("classroom_comment_open", False):
            with st.container(key="classroom_comment_popup"), st.form("classroom_comment", border=False):
                st.text_input(
                    "吹き出しのコメント",
                    key="classroom_comment_draft",
                    placeholder="例：今日は第3回を復習",
                )
                st.caption(
                    "机の吹き出しに表示されます。全角20文字、または半角40文字以内。"
                    "空欄で保存すると「一緒に学習中」に戻ります。"
                )
                if st.session_state.classroom_comment_error:
                    st.error(st.session_state.classroom_comment_error)
                with st.container(horizontal=True, gap="small"):
                    st.form_submit_button("保存", type="primary", on_click=save_classroom_comment)
                    st.form_submit_button("閉じる", on_click=toggle_classroom_comment)
        if st.session_state.pop("classroom_comment_saved", False):
            persist_preferences_to_browser(current_preferences())


def render_room_main(mark_url=None):
    if not st.session_state.joined:
        if st.session_state.last_study_summary:
            render_study_summary(st.session_state.last_study_summary)
        render_join_form(course_lesson_request)
    with st.container(
        key="classroom_title_row", horizontal=True, horizontal_alignment="distribute", vertical_alignment="center"
    ):
        with st.container(width="content"):
            render_help(
                "学習中の部屋",
                "入室中の参加者のニックネーム、コメント、授業回、状態が表示されます。\n\n"
                "📖付きのグレーの机は、@ROOMの授業ページ閲覧中の学生を表しています。",
                key="classroom-heading",
                heading=True,
            )
        if mark_url:
            with st.container(key="radio_restore", width="content"):
                render_radio_panel_toggle(mark_url)
    if st.session_state.joined:
        if st.session_state.participation_type == "regular":
            render_classroom_comment()
        st.caption(
            "**部屋を移動**　学習中の部屋を開き、「この部屋に移動」を押します。空いている部屋は「空き部屋一覧」から選べます。  \n"
            "**授業回を変更**　移動直後は「その他」です。黒板の「授業回を変更」から選べます。"
        )
    live_area()


if RADIO_CHANNELS:
    radio_mark = Path(__file__).with_name("radio_player") / "radio-mark.png"
    mark_url = f"data:image/png;base64,{b64encode(radio_mark.read_bytes()).decode('ascii')}"
    with st.container(key="radio_rooms_layout"):
        rooms_column, radio_column = st.columns(2, gap="medium")
        with rooms_column:
            render_room_main(mark_url)
        with radio_column, st.container(key="radio_main_panel", border=True):
            with st.container(key="radio_brand", gap=None, horizontal_alignment="center"):
                with st.container(key="radio_minimize", width="content"):
                    render_radio_panel_toggle()
                st.html(
                    f'<img src="{mark_url}" alt="" width="72" height="36" '
                    'style="display:block;max-width:100%;height:auto;margin-inline:auto">'
                )
                st.subheader("StudyRoom Radio", anchor=False, text_alignment="center")
            radio_player_area()
            radio_listener_summary()
else:
    render_room_main()

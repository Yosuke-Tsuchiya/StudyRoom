import re


ACCESS_SOURCES = {
    "direct": "通常アクセス",
    "atroom_qr": "@ROOM画像のQR",
    "lecture_qr": "講義資料のQR",
    "announcement": "学内のお知らせ",
}

ACCESS_DEVICE_TYPES = {
    "phone": "スマートフォン",
    "desktop": "PC",
    "tablet": "タブレット",
    "unknown": "不明",
}

VISIT_COMPONENT_JS = """
const reported = new WeakMap();

export default function ({ parentElement, data, setTriggerValue }) {
  const key = "studyroom-access:" + data.source;
  let id = data.fallback;
  try {
    id = sessionStorage.getItem(key) || id;
    sessionStorage.setItem(key, id);
  } catch {
    // Use the Streamlit session's ID when browser storage is unavailable.
  }
  if (!/^[a-f0-9]{32}$/.test(id)) id = data.fallback;
  if (reported.get(parentElement) === id) return;
  reported.set(parentElement, id);
  setTriggerValue("visit", id);
}
"""


def init_access_log(conn):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS access_visits (
            visit_id TEXT PRIMARY KEY,
            source TEXT NOT NULL,
            device TEXT NOT NULL,
            visited_at TEXT NOT NULL,
            entered_at TEXT
        )
    """)
    conn.execute("CREATE INDEX IF NOT EXISTS access_visits_date ON access_visits (visited_at)")


def access_source(value):
    return value if value in ACCESS_SOURCES else "direct"


def access_device(user_agent):
    agent = str(user_agent or "").lower()
    if "ipad" in agent or "tablet" in agent or ("android" in agent and "mobile" not in agent):
        return "tablet"
    if any(token in agent for token in ("iphone", "ipod", "mobile")):
        return "phone"
    if any(token in agent for token in ("windows nt", "macintosh", "x11", "cros", "linux")):
        return "desktop"
    return "unknown"


def valid_visit_id(value):
    return isinstance(value, str) and re.fullmatch(r"[a-f0-9]{32}", value) is not None


def save_access_visit(conn, visit_id, source, device, visited_at, entered_at=None):
    conn.execute("""
        INSERT INTO access_visits (visit_id, source, device, visited_at, entered_at)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(visit_id) DO UPDATE SET
            entered_at = COALESCE(access_visits.entered_at, excluded.entered_at)
        WHERE access_visits.source = excluded.source AND access_visits.entered_at IS NULL
            AND excluded.entered_at IS NOT NULL
    """, (visit_id, source, device, visited_at, entered_at))


def fetch_access_usage(conn, start_at, period_end):
    counts = {
        source: {"source": name, "visits": 0, "entered": 0, **dict.fromkeys(ACCESS_DEVICE_TYPES, 0)}
        for source, name in ACCESS_SOURCES.items()
    }
    for row in conn.execute("""
        SELECT source, device, COUNT(*) AS visits, COUNT(entered_at) AS entered
        FROM access_visits
        WHERE visited_at >= ? AND visited_at < ?
        GROUP BY source, device
    """, (start_at.isoformat(), period_end.isoformat())):
        if row["source"] in counts:
            group = counts[row["source"]]
            group["visits"] += row["visits"]
            group["entered"] += row["entered"]
            device = row["device"] if row["device"] in ACCESS_DEVICE_TYPES else "unknown"
            group[device] += row["visits"]
    for group in counts.values():
        visits = group["visits"]
        group["entry_rate"] = f'{group["entered"] / visits:.1%}' if visits else "—"
        for device in ACCESS_DEVICE_TYPES:
            group[f"{device}_rate"] = f"{group[device] / visits:.1%}" if visits else "—"
    return list(counts.values())

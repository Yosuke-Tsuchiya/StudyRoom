import classroomQrCodes from "./status_qr_codes.js";

const STATUS_KEY = "status-summary";
const LEGACY_STATUS_TTL_MS = 3 * 60 * 1000;
const RADIO_BADGES_KEY = "radio-badges";
const RADIO_BADGES_TTL_SECONDS = 270;
const VIEW_RETENTION_MS = 7 * 24 * 60 * 60 * 1000;
const VIEW_ANALYTICS_RETENTION_MS = 31 * 24 * 60 * 60 * 1000;
const JST_OFFSET_MS = 9 * 60 * 60 * 1000;
const UNCHECKED_PRESENCE_MINUTES = 15;
const UNCHECKED_PRESENCE_MS = UNCHECKED_PRESENCE_MINUTES * 60 * 1000;
const LESSON_VIEWING_LABEL = "授業ページ閲覧中";
const LESSON_VIEWING_AVATAR = "📖";
const MAX_EVENTS_PER_LESSON = 10000;
const LESSON_NUMBERS = ["1", "2", "3", "4", "5", "6", "7", "8"];
const CLASSROOM_ROWS = 2;
const CLASSROOM_COLUMNS = 4;
const CLASSROOM_TOP = 178;
const CLASSROOM_ROW_HEIGHT = 170;
const CLASSROOM_IMAGE_HEIGHT = CLASSROOM_TOP + CLASSROOM_ROWS * CLASSROOM_ROW_HEIGHT + 2;

const RADIO_BADGES = new Map([
  ["campus-cafe", { icon: "☕", label: "Campus Cafe" }],
  ["lo-fi-study", { icon: "📻", label: "Lo-Fi Study" }],
  ["piano-room", { icon: "🎹", label: "Piano Room" }],
]);

const COURSES = {
  "free-room": { room: "フリールーム", label: "フリールーム" },
  "info-basic": { room: "情報基礎A・B", label: "情報基礎A・B" },
  "internet-tech": { room: "インターネット技術Ⅰ・Ⅱ", label: "インターネット技術Ⅰ・Ⅱ" },
  "data-algorithms": {
    room: "データ構造とアルゴリズムⅠ・Ⅱ",
    label: "データ構造とアルゴリズムⅠ・Ⅱ",
  },
  programming: { room: "実践プログラミングⅠ・Ⅱ", label: "実践プログラミングⅠ・Ⅱ" },
  "secure-programming": {
    room: "初級セキュアプログラミング",
    label: "初級セキュアプログラミング",
  },
  seminar: { room: "基礎ゼミA・B", label: "基礎ゼミA・B" },
  certification: { room: "資格勉強", label: "資格勉強" },
};

const SVG_HEADERS = {
  "content-type": "image/svg+xml; charset=utf-8",
  "cache-control": "no-store, no-cache, must-revalidate, max-age=0",
  pragma: "no-cache",
};

const JSON_HEADERS = {
  "content-type": "application/json; charset=utf-8",
  "cache-control": "no-store",
};

export default {
  async fetch(request, env) {
    const url = new URL(request.url);

    if (request.method === "POST" && url.pathname === "/sync") {
      return syncStatusSummary(request, env);
    }

    if (request.method === "POST" && url.pathname === "/sync/radio") {
      return syncRadioBadges(request, env);
    }

    if (request.method === "GET") {
      const statusMatch = url.pathname.match(/^\/status\/([a-z0-9-]+)\.svg$/);
      if (statusMatch) {
        return renderStatusImage(env, statusMatch[1], url.searchParams.get("lesson"));
      }

      const viewMatch = url.pathname.match(
        /^\/views\/([a-z0-9-]+)\/lesson-([1-8])(?:\/part-[1-5])?\.svg$/
      );
      if (viewMatch) {
        return renderPageViewImage(env, viewMatch[1], viewMatch[2]);
      }

      if (url.pathname === "/unchecked.json") {
        return renderUncheckedJson(env);
      }

      if (url.pathname === "/admin/page-views.json") {
        if (!env.STATUS_TOKEN || request.headers.get("Authorization") !== `Bearer ${env.STATUS_TOKEN}`) {
          return json({ ok: false, error: "unauthorized" }, 403);
        }
        return renderPageViewAnalytics(env, url);
      }

      return new Response("StudyRoom status worker", {
        status: 200,
        headers: { "content-type": "text/plain; charset=utf-8" },
      });
    }

    return new Response("Method Not Allowed", { status: 405 });
  },
};

async function syncStatusSummary(request, env) {
  const payload = await request.json().catch(() => null);
  if (!payload || payload.token !== env.STATUS_TOKEN || payload.type !== "status_summary") {
    return json({ ok: false, error: "unauthorized" }, 403);
  }

  await env.STATUS_KV.put(
    STATUS_KEY,
    JSON.stringify({
      total_online: Number(payload.total_online || 0),
      rooms: payload.rooms || {},
      participants: Array.isArray(payload.participants) ? payload.participants : [],
      updated_at: payload.updated_at || new Date().toISOString(),
    })
  );

  return json({ ok: true });
}

async function renderStatusImage(env, courseCode, lesson) {
  const course = COURSES[courseCode] || COURSES["free-room"];
  const qrCourse = Object.hasOwn(COURSES, courseCode) ? courseCode : "free-room";
  const qrLesson = LESSON_NUMBERS.includes(lesson) ? lesson : "other";
  const now = Date.now();
  const summary = await getStatusSummary(env);
  const syncedAt = Date.parse(summary.updated_at);
  const checkedParticipants = Array.isArray(summary.participants)
    ? summary.participants.filter((participant) => {
      if (participant?.activity !== course.room) return false;
      const expiresAt = participant.presence_expires_at === undefined
        ? syncedAt + LEGACY_STATUS_TTL_MS
        : Date.parse(participant.presence_expires_at);
      return expiresAt > now;
    })
    : [];
  const radioChannels = checkedParticipants.length ? await getRadioBadgeChannels(env, now) : {};
  const uncheckedParticipants = await getUncheckedParticipants(env, courseCode, course.room, now);
  const participants = [...checkedParticipants, ...uncheckedParticipants];
  const updatedAt = Number.isFinite(syncedAt) ? formatDateTime(summary.updated_at) : "–";

  return svgResponse(renderStudyRoomStatusSvg({
    courseLabel: course.label,
    checkedOnline: checkedParticipants.length,
    recentViews: uncheckedParticipants.length,
    participants,
    updatedAt,
    now,
    radioChannels,
    qrCode: classroomQrCodes[`${qrCourse}:${qrLesson}`],
  }));
}

async function syncRadioBadges(request, env) {
  const payload = await request.json().catch(() => null);
  if (!env.STATUS_TOKEN || payload?.token !== env.STATUS_TOKEN) {
    return json({ ok: false, error: "unauthorized" }, 403);
  }
  if (!payload.channels || typeof payload.channels !== "object" || Array.isArray(payload.channels)) {
    return json({ ok: false, error: "invalid channels" }, 400);
  }

  const channels = Object.fromEntries(Object.entries(payload.channels).filter(
    ([sessionId, channel]) => /^[\da-f]{8}(?:-[\da-f]{4}){3}-[\da-f]{12}$/i.test(sessionId) && RADIO_BADGES.has(channel)
  ));
  const expiresAt = Date.now() + RADIO_BADGES_TTL_SECONDS * 1000;
  await env.STATUS_KV.put(
    RADIO_BADGES_KEY,
    JSON.stringify({ channels, expiresAt }),
    { expirationTtl: RADIO_BADGES_TTL_SECONDS }
  );
  return json({ ok: true });
}

async function getRadioBadgeChannels(env, now) {
  try {
    const snapshot = await env.STATUS_KV.get(RADIO_BADGES_KEY, { type: "json", cacheTtl: 30 });
    return snapshot?.expiresAt > now ? snapshot.channels : {};
  } catch {
    return {};
  }
}

async function renderPageViewImage(env, courseCode, lesson) {
  const course = COURSES[courseCode] || COURSES["free-room"];
  const now = Date.now();
  const events = await recordPageView(env, courseCode, lesson, now);
  const last24h = countSince(events, now - 24 * 60 * 60 * 1000);
  const last7d = countSince(events, now - VIEW_RETENTION_MS);

  return svgResponse(renderPageViewSvg({
    courseLabel: course.label,
    lessonLabel: `第${lesson}回`,
    last24h,
    last7d,
    updatedAt: formatDateTime(new Date(now).toISOString()),
  }));
}

async function renderUncheckedJson(env) {
  const now = Date.now();
  return json({
    ok: true,
    participants: await getAllUncheckedParticipants(env, now),
    updated_at: new Date(now).toISOString(),
  });
}

async function getStatusSummary(env) {
  try {
    return await env.STATUS_KV.get(STATUS_KEY, { type: "json", cacheTtl: 30 }) ?? {};
  } catch {
    return {};
  }
}

async function recordPageView(env, courseCode, lesson, now) {
  const key = `page-views:${courseCode}:lesson-${lesson}`;
  const raw = await env.STATUS_KV.get(key);
  let events = [];
  if (raw) {
    try {
      events = JSON.parse(raw);
    } catch {
      events = [];
    }
  }

  const minTime = now - VIEW_ANALYTICS_RETENTION_MS;
  events = events.filter((timestamp) => Number(timestamp) >= minTime);

  events.push(now);
  if (events.length > MAX_EVENTS_PER_LESSON) {
    events = events.slice(events.length - MAX_EVENTS_PER_LESSON);
  }
  await env.STATUS_KV.put(key, JSON.stringify(events));

  return events;
}

async function renderPageViewAnalytics(env, url) {
  const now = Date.now();
  const retainedFrom = now - VIEW_ANALYTICS_RETENTION_MS;
  const from = Date.parse(url.searchParams.get("from") || "");
  const to = Date.parse(url.searchParams.get("to") || "");
  if (!Number.isFinite(from) || !Number.isFinite(to) || from >= to) {
    return json({ ok: false, error: "invalid period" }, 400);
  }
  const lessons = Object.entries(COURSES).flatMap(([code, course]) =>
    LESSON_NUMBERS.map((lesson) => ({
      key: `page-views:${code}:lesson-${lesson}`, activity: course.room, lesson: Number(lesson),
    }))
  );
  const stored = await env.STATUS_KV.get(lessons.map(({ key }) => key), "text");
  const rows = [];
  for (const { key, activity, lesson } of lessons) {
    const raw = stored.get(key);
    if (!raw) continue;
    let events;
    try {
      events = JSON.parse(raw);
    } catch {
      continue;
    }
    if (!Array.isArray(events)) continue;
    const counts = new Map();
    for (const timestamp of events) {
      const time = Number(timestamp);
      if (!Number.isFinite(time) || time < Math.max(from, retainedFrom) || time >= to || time > now) continue;
      const date = new Date(time + JST_OFFSET_MS).toISOString().slice(0, 10);
      counts.set(date, (counts.get(date) || 0) + 1);
    }
    for (const [date, views] of counts) {
      rows.push({ date, activity, lesson, views });
    }
  }
  return json({ ok: true, retained_from: new Date(retainedFrom).toISOString(), rows });
}

async function getUncheckedParticipants(env, courseCode, roomName, now) {
  const minTime = now - UNCHECKED_PRESENCE_MS;
  const results = [];

  for (const lesson of LESSON_NUMBERS) {
    const key = `page-views:${courseCode}:lesson-${lesson}`;
    const raw = await env.STATUS_KV.get(key);
    if (!raw) continue;

    let events = [];
    try {
      events = JSON.parse(raw);
    } catch {
      events = [];
    }

    for (const timestamp of events) {
      const recordedAt = Number(timestamp);
      if (recordedAt < minTime) continue;
      results.push({
        session_id: `unchecked:${courseCode}:lesson-${lesson}:${recordedAt}`,
        nickname: "匿名学生さん",
        activity: roomName,
        detail: `第${lesson}回`,
        avatar: LESSON_VIEWING_AVATAR,
        avatar_color: "",
        comment: "授業ページを表示中",
        mood: LESSON_VIEWING_LABEL,
        difficulty: "表示なし",
        participation_type: "unchecked",
        joined_at: new Date(recordedAt).toISOString(),
        expires_at: new Date(recordedAt + UNCHECKED_PRESENCE_MS).toISOString(),
      });
    }
  }

  return results;
}

async function getAllUncheckedParticipants(env, now) {
  const participants = [];
  for (const [courseCode, course] of Object.entries(COURSES)) {
    participants.push(...await getUncheckedParticipants(env, courseCode, course.room, now));
  }
  return participants;
}

function countSince(events, minTime) {
  return events.filter((timestamp) => Number(timestamp) >= minTime).length;
}

function renderStudyRoomStatusSvg({ courseLabel, checkedOnline, recentViews, participants, updatedAt, now, radioChannels, qrCode }) {
  const sortedParticipants = [...participants].sort(comparePresenceParticipants);
  const visibleParticipants = sortedParticipants.slice(0, CLASSROOM_ROWS * CLASSROOM_COLUMNS);
  const overflowCount = Math.max(0, sortedParticipants.length - visibleParticipants.length);
  const message = checkedOnline > 0 || recentViews > 0 ? "この授業を受けている人の気配" : "まだ人の気配はありません";
  const overflowText = overflowCount > 0
    ? `<text x="92" y="138" font-family="'Yu Gothic', Meiryo, sans-serif" font-size="13" fill="#d9f0e2">座席は${visibleParticipants.length}件まで表示</text>`
    : "";
  const rows = Array.from(
    { length: CLASSROOM_ROWS },
    (_, row) => renderClassroomRow(row, visibleParticipants, radioChannels, now)
  ).join("");
  return `
<svg xmlns="http://www.w3.org/2000/svg" width="960" height="${CLASSROOM_IMAGE_HEIGHT}" viewBox="0 0 960 ${CLASSROOM_IMAGE_HEIGHT}" role="img" aria-label="${escapeXml(courseLabel)} 全体を受けている人の気配">
  <defs>
    <linearGradient id="statusFloor" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="#e8d6b8"/>
      <stop offset="1" stop-color="#d2b58a"/>
    </linearGradient>
    <pattern id="statusFloorBoards" width="72" height="44" patternUnits="userSpaceOnUse">
      <path d="M.5 0v44" stroke="#744e27" stroke-opacity=".16"/>
    </pattern>
    <g id="statusRowBackground">
      <rect x="0" y="0" width="956" height="${CLASSROOM_ROW_HEIGHT}" fill="#fff8ea"/>
      <rect class="status-row-floor" x="0" y="126" width="956" height="44" fill="url(#statusFloor)"/>
      <rect x="0" y="126" width="956" height="44" fill="url(#statusFloorBoards)"/>
      <path d="M0 169.5H956" stroke="#a87e52" stroke-opacity=".34"/>
    </g>
    <filter id="statusSoftShadow" x="-20%" y="-20%" width="140%" height="150%">
      <feDropShadow dx="0" dy="4" stdDeviation="3" flood-color="#7b4d24" flood-opacity=".18"/>
    </filter>
    <clipPath id="statusFrameClip">
      <rect x="2" y="2" width="956" height="${CLASSROOM_IMAGE_HEIGHT - 4}" rx="13"/>
    </clipPath>
  </defs>
  <rect x="1.5" y="1.5" width="957" height="${CLASSROOM_IMAGE_HEIGHT - 3}" rx="14" fill="#fff8ea"/>
  <g clip-path="url(#statusFrameClip)">
    <g transform="translate(2 ${CLASSROOM_TOP})">
      ${rows}
    </g>
  </g>

  <rect x="48" y="26" width="864" height="128" rx="13" fill="#a96f3d" filter="url(#statusSoftShadow)"/>
  <rect x="55" y="33" width="850" height="114" rx="9" fill="#376b59"/>
  <text x="92" y="80" font-family="'Yu Gothic', Meiryo, sans-serif" font-size="26" font-weight="700" fill="#f6fff8">${escapeXml(courseLabel)} 全体</text>
  <text x="92" y="119" font-family="'Yu Gothic', Meiryo, sans-serif" font-size="22" fill="#d9f0e2">${escapeXml(message)}</text>
  <text x="874" y="65" text-anchor="end" font-family="'Yu Gothic', Meiryo, sans-serif" font-size="17" font-weight="700" fill="#f6fff8">StudyRoom入室中 ${checkedOnline}人</text>
  <text x="874" y="89" text-anchor="end" font-family="'Yu Gothic', Meiryo, sans-serif" font-size="15" fill="#d9f0e2">授業ページ閲覧 ${recentViews}回（直近${UNCHECKED_PRESENCE_MINUTES}分）</text>
  ${overflowText}
  <text x="874" y="126" text-anchor="end" font-family="Arial, sans-serif" font-size="12" fill="#d9f0e2">Updated: ${escapeXml(updatedAt)}</text>
  ${renderClassroomQr(qrCode)}
  <rect class="status-frame-border" x="1.5" y="1.5" width="957" height="${CLASSROOM_IMAGE_HEIGHT - 3}" rx="14" fill="none" stroke="#b98048" stroke-width="3"/>
</svg>`.trim();
}

function renderClassroomQr([size, encoded]) {
  const path = [];
  for (let y = 0; y < size; y++) {
    for (let x = 0; x < size; x++) {
      const bit = y * size + x;
      const digit = Number.parseInt(encoded[bit >> 2], 16);
      if (digit & (8 >> (bit % 4))) path.push(`M${x + 4} ${y + 4}h1v1h-1z`);
    }
  }
  const viewSize = size + 8;
  return `
  <g class="qr-panel" font-family="'Yu Gothic', Meiryo, sans-serif">
    <rect x="706" y="184" width="228" height="310" rx="13" fill="#fffdf8" stroke="#c9ad86" stroke-width="1.5"/>
    <text x="820" y="209" fill="#376b59" font-size="16" font-weight="700" text-anchor="middle">
      <tspan x="820" y="209">QRコードで</tspan><tspan x="820" y="235" font-size="19">StudyRoomへ</tspan>
    </text>
    <svg x="724" y="247" width="192" height="192" viewBox="0 0 ${viewSize} ${viewSize}" shape-rendering="crispEdges">
      <rect width="${viewSize}" height="${viewSize}" fill="#fff"/>
      <path d="${path.join("")}" fill="#000"/>
    </svg>
    <text x="820" y="457" fill="#604932" font-size="17" font-weight="700" text-anchor="middle">ひとりでも、</text>
    <text x="820" y="479" fill="#604932" font-size="17" font-weight="700" text-anchor="middle">みんなと学習。</text>
  </g>`;
}

function comparePresenceParticipants(a, b) {
  const priorityA = participationPriority(a);
  const priorityB = participationPriority(b);
  if (priorityA !== priorityB) return priorityA - priorityB;

  const lessonA = detailRank(a.detail);
  const lessonB = detailRank(b.detail);
  if (lessonA !== lessonB) return lessonB - lessonA;

  return String(a.joined_at || "").localeCompare(String(b.joined_at || ""));
}

function participationPriority(participant) {
  return (participant.participation_type || "regular") === "regular" ? 0 : 1;
}

function detailRank(detail) {
  const match = String(detail || "").match(/^第([1-8])回$/);
  if (match) return Number(match[1]);
  if (detail === "その他") return 0;
  return -1;
}

function renderClassroomRow(row, participants, radioChannels, now) {
  const seats = Array.from({ length: CLASSROOM_COLUMNS }, (_, column) => {
    const participant = participants[row * CLASSROOM_COLUMNS + column];
    const radioBadge = RADIO_BADGES.get(radioChannels?.[participant?.session_id]);
    const marker = participant ? renderPresenceMarker(participant, now, radioBadge) : renderEmptySeat();
    return `<g class="status-seat" transform="translate(${column * 196} 0)">${marker}</g>`;
  }).join("");

  return `
    <g class="status-classroom-row" transform="translate(0 ${row * CLASSROOM_ROW_HEIGHT})">
      <use href="#statusRowBackground"/>
      <g transform="translate(31 35) scale(.85)" filter="url(#statusSoftShadow)">${seats}</g>
    </g>`;
}

function renderPresenceMarker(participant, now, radioBadge) {
  const isRegular = (participant.participation_type || "regular") === "regular";
  return isRegular
    ? renderRegularSeat(participant, now, radioBadge)
    : renderUncheckedSeat(participant, now);
}

function renderRegularSeat(participant, now, radioBadge) {
  const avatar = escapeXml(String(participant.avatar || "🧑‍💻").trim() || "🧑‍💻");
  const color = sanitizeHexColor(participant.avatar_color, "#f4c76f");
  const stroke = darkenHexColor(color);
  const detail = escapeXml(participant.detail || "");
  const mood = escapeXml(participant.mood || "集中して学習中");
  const difficulty = normalizeWorkerDifficulty(participant.difficulty);
  const difficultyBadge = difficulty
    ? `<rect class="status-difficulty-tag" x="83" y="36" width="${difficulty.width}" height="18" rx="9" fill="${difficulty.fill}" stroke="${difficulty.stroke}" stroke-opacity="${difficulty.opacity}"/>
      <text x="${83 + difficulty.width / 2}" y="50" text-anchor="middle" font-family="'Yu Gothic', Meiryo, sans-serif" font-size="10" font-weight="700" fill="${difficulty.text}">${difficulty.label}</text>`
    : "";
  const elapsed = formatElapsed(participant.joined_at, now);
  return `
      <rect x="34" y="120" width="12" height="24" rx="6" fill="#a9a7a0"/>
      <rect x="138" y="120" width="12" height="24" rx="6" fill="#a9a7a0"/>
      <rect x="36" y="120" width="8" height="24" rx="4" fill="#d8d6cf" opacity=".65"/>
      <rect x="140" y="120" width="8" height="24" rx="4" fill="#d8d6cf" opacity=".65"/>
      <rect x="0" y="0" width="184" height="130" rx="8" fill="#fff8ea" stroke="#a96f3d" stroke-width="1.4"/>
      <path d="M1 62H183V122Q183 129 176 129H8Q1 129 1 122Z" fill="#c8945d"/>
      <path d="M1 62H183" stroke="#b47a45" stroke-width=".8"/>
      <circle cx="43" cy="32" r="24" fill="${color}" stroke="${stroke}" stroke-width="4"/>
      <text x="43" y="41" text-anchor="middle" font-family="'Apple Color Emoji', 'Segoe UI Emoji', 'Yu Gothic', Meiryo, sans-serif" font-size="23" font-weight="700" fill="#3f2b1a">${avatar}</text>
      ${radioBadge ? renderRadioBadge(radioBadge) : ""}
      <text x="83" y="27" font-family="'Yu Gothic', Meiryo, sans-serif" font-size="15" font-weight="700" fill="#5d4630">${detail}</text>
      ${difficultyBadge}
      <text x="16" y="88" font-family="'Apple Color Emoji', 'Segoe UI Emoji', 'Noto Color Emoji', sans-serif" font-size="12" fill="#fff8ea">📖</text>
      <text x="36" y="88" font-family="'Yu Gothic', Meiryo, sans-serif" font-size="17" font-weight="700" fill="#fff8ea">${mood}</text>
      <text x="16" y="112" font-family="'Apple Color Emoji', 'Segoe UI Emoji', 'Yu Gothic', Meiryo, sans-serif" font-size="12" fill="#fff8ea">🕒</text>
      <text x="36" y="112" font-family="'Yu Gothic', Meiryo, sans-serif" font-size="14.5" fill="#fff8ea">${elapsed}</text>`;
}

function renderRadioBadge({ icon, label }) {
  return `
      <g class="radio-channel-badge" role="img" aria-label="${label}を再生中">
        <title>${label}を再生中</title>
        <circle cx="22" cy="20" r="12" fill="#fffaf0" stroke="#b98248" stroke-width="1.4"/>
        <text x="22" y="25" text-anchor="middle" font-family="'Apple Color Emoji', 'Segoe UI Emoji', 'Noto Color Emoji', sans-serif" font-size="14" fill="#563b25">${icon}</text>
      </g>`;
}

function renderUncheckedSeat(participant, now) {
  const detail = escapeXml(participant.detail || "");
  const remaining = formatRemaining(participant.expires_at, now);
  const lessonViewing = participant.participation_type === "unchecked";
  const avatar = lessonViewing ? `
      <g class="lesson-viewer-avatar" fill="#575751" aria-hidden="true">
        <circle cx="43" cy="26" r="5.5"/>
        <path d="M31 45a12 11 0 0 1 24 0Z"/>
      </g>` : `
      <text x="43" y="40" text-anchor="middle" font-family="'Apple Color Emoji', 'Segoe UI Emoji', 'Noto Color Emoji', sans-serif" font-size="22" fill="#435154">${escapeXml(participant.avatar || LESSON_VIEWING_AVATAR)}</text>`;
  const quickLabel = lessonViewing ? "" : `
      <rect x="83" y="36" width="92" height="18" rx="9" fill="#dce4e5"/>
      <text x="129" y="50" text-anchor="middle" font-family="'Yu Gothic', Meiryo, sans-serif" font-size="10" font-weight="700" fill="#435154">簡易参加</text>`;
  const stateText = lessonViewing ? LESSON_VIEWING_LABEL : "授業動画を視聴中";
  return `
      <rect x="34" y="120" width="12" height="24" rx="6" fill="#9da8ad"/>
      <rect x="138" y="120" width="12" height="24" rx="6" fill="#9da8ad"/>
      <rect x="36" y="120" width="8" height="24" rx="4" fill="#d9e0e2" opacity=".65"/>
      <rect x="140" y="120" width="8" height="24" rx="4" fill="#d9e0e2" opacity=".65"/>
      <rect x="0" y="0" width="184" height="130" rx="8" fill="#edf2f2" stroke="#98a7aa" stroke-width="1.4"/>
      <path d="M1 62H183V122Q183 129 176 129H8Q1 129 1 122Z" fill="#9aa7ab"/>
      <path d="M1 62H183" stroke="#87979b" stroke-width=".8"/>
      <circle cx="43" cy="32" r="24" fill="#d4dcde" stroke="#7f9094" stroke-width="4"/>
      ${avatar}
      <text x="83" y="27" font-family="'Yu Gothic', Meiryo, sans-serif" font-size="15" font-weight="700" fill="#48575a">${detail}</text>
      ${quickLabel}
      <text x="16" y="88" font-family="'Apple Color Emoji', 'Segoe UI Emoji', 'Noto Color Emoji', sans-serif" font-size="12" fill="#f7fbfb">📖</text>
      <text x="36" y="88" font-family="'Yu Gothic', Meiryo, sans-serif" font-size="17" font-weight="700" fill="#f7fbfb">${stateText}</text>
      <text x="16" y="112" font-family="'Apple Color Emoji', 'Segoe UI Emoji', 'Yu Gothic', Meiryo, sans-serif" font-size="12" fill="#eef5f5">⏳</text>
      <text x="36" y="112" font-family="'Yu Gothic', Meiryo, sans-serif" font-size="14.5" fill="#eef5f5">${remaining}</text>`;
}

function renderEmptySeat() {
  return `
      <rect x="34" y="120" width="12" height="24" rx="6" fill="#c6bda9"/>
      <rect x="138" y="120" width="12" height="24" rx="6" fill="#c6bda9"/>
      <rect x="36" y="120" width="8" height="24" rx="4" fill="#e4dccb" opacity=".7"/>
      <rect x="140" y="120" width="8" height="24" rx="4" fill="#e4dccb" opacity=".7"/>
      <rect x="0" y="0" width="184" height="130" rx="8" fill="#eee6d6" stroke="#cbbfaa" stroke-width="1.1"/>
      <path d="M1 62H183V122Q183 129 176 129H8Q1 129 1 122Z" fill="#d0c4ae"/>
      <path d="M1 62H183" stroke="#c2b59e" stroke-width=".7"/>
      <text x="92" y="76" text-anchor="middle" font-family="'Yu Gothic', Meiryo, sans-serif" font-size="14" fill="#978c7a">空席</text>`;
}

function normalizeWorkerDifficulty(value) {
  const difficulty = String(value || "");
  if (difficulty === "やさしい") {
    return { label: "やさしい", width: 62, fill: "#d9f8e8", text: "#067647", stroke: "#12b76a", opacity: 0.3 };
  }
  if (difficulty === "ふつう") {
    return { label: "ふつう", width: 52, fill: "#dceaff", text: "#175cd3", stroke: "#2f71f4", opacity: 0.26 };
  }
  if (difficulty === "むずかしい") {
    return { label: "むずかしめ", width: 68, fill: "#ffe1de", text: "#b42318", stroke: "#f04438", opacity: 0.28 };
  }
  return null;
}

function formatElapsed(value, now) {
  const timestamp = Date.parse(value || "");
  if (!Number.isFinite(timestamp)) return "入室から--分";
  const minutes = Math.max(0, Math.floor((now - timestamp) / 60000));
  if (minutes < 1) return "入室から1分未満";
  if (minutes < 60) return `入室から${minutes}分`;
  const hours = Math.floor(minutes / 60);
  const remainingMinutes = minutes % 60;
  return remainingMinutes === 0
    ? `入室から${hours}時間`
    : `入室から${hours}時間${remainingMinutes}分`;
}

function formatRemaining(value, now) {
  const timestamp = Date.parse(value || "");
  if (!Number.isFinite(timestamp)) return "あと--分";
  const minutes = Math.max(0, Math.ceil((timestamp - now) / 60000));
  return `あと${minutes}分`;
}

function renderPageViewSvg({ courseLabel, lessonLabel, last24h, last7d, updatedAt }) {
  return `
<svg xmlns="http://www.w3.org/2000/svg" width="960" height="100" viewBox="0 0 960 100" role="img" aria-label="${escapeXml(courseLabel)} ${escapeXml(lessonLabel)} のページ表示状況">
  <rect width="960" height="100" rx="14" fill="#edf6fa"/>
  <rect x="1" y="1" width="958" height="98" rx="13" fill="none" stroke="#007EA8" stroke-width="2"/>
  <rect x="0" y="0" width="960" height="32" rx="14" fill="#007EA8"/>
  <rect x="0" y="22" width="960" height="12" fill="#007EA8"/>
  <text x="28" y="23" font-family="Arial, 'Yu Gothic', Meiryo, sans-serif" font-size="16" font-weight="700" fill="#f5ffff">@ROOM ページ表示</text>
  <text x="928" y="23" text-anchor="end" font-family="Arial, sans-serif" font-size="10" fill="#d9f5ff">Updated: ${escapeXml(updatedAt)}</text>
  <text x="28" y="61" font-family="'Yu Gothic', Meiryo, sans-serif" font-size="21" font-weight="700" fill="#06465c">${escapeXml(courseLabel)} ${escapeXml(lessonLabel)}</text>
  <text x="28" y="84" font-family="'Yu Gothic', Meiryo, sans-serif" font-size="13" fill="#557b87">この授業回ページが表示された回数です</text>
  <text x="642" y="76" font-family="'Yu Gothic', Meiryo, sans-serif" font-size="14" fill="#4f7784">24時間</text>
  <text x="752" y="77" text-anchor="end" font-family="Arial, 'Yu Gothic', Meiryo, sans-serif" font-size="28" font-weight="700" fill="#005f7f">${last24h}</text>
  <text x="762" y="76" font-family="'Yu Gothic', Meiryo, sans-serif" font-size="14" fill="#4f7784">回</text>
  <path d="M802 50 V88" stroke="#93cfe2" stroke-width="2"/>
  <text x="826" y="76" font-family="'Yu Gothic', Meiryo, sans-serif" font-size="14" fill="#4f7784">7日間</text>
  <text x="918" y="77" text-anchor="end" font-family="Arial, 'Yu Gothic', Meiryo, sans-serif" font-size="28" font-weight="700" fill="#005f7f">${last7d}</text>
  <text x="928" y="76" font-family="'Yu Gothic', Meiryo, sans-serif" font-size="14" fill="#4f7784">回</text>
</svg>`.trim();
}

function svgResponse(svg) {
  return new Response(svg, { status: 200, headers: SVG_HEADERS });
}

function json(obj, status = 200) {
  return new Response(JSON.stringify(obj), { status, headers: JSON_HEADERS });
}

function formatDateTime(value) {
  const date = value ? new Date(value) : new Date();
  const parts = new Intl.DateTimeFormat("ja-JP", {
    timeZone: "Asia/Tokyo",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }).formatToParts(date);
  const map = Object.fromEntries(parts.map((part) => [part.type, part.value]));
  return `${map.year}-${map.month}-${map.day} ${map.hour}:${map.minute}`;
}

function sanitizeHexColor(value, fallback) {
  const color = String(value || "").trim();
  return /^#[0-9a-fA-F]{6}$/.test(color) ? color : fallback;
}

function darkenHexColor(value) {
  const color = sanitizeHexColor(value, "#f4c76f").slice(1);
  const r = Math.max(0, Math.round(parseInt(color.slice(0, 2), 16) * 0.58));
  const g = Math.max(0, Math.round(parseInt(color.slice(2, 4), 16) * 0.58));
  const b = Math.max(0, Math.round(parseInt(color.slice(4, 6), 16) * 0.58));
  return `#${toHex(r)}${toHex(g)}${toHex(b)}`;
}

function toHex(value) {
  return value.toString(16).padStart(2, "0");
}

function escapeXml(value) {
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&apos;");
}

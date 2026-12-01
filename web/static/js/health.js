// ============================================================
// SMART CLASSROOM - Health page (head of department only)
// Asks /api/health every 5 s (cheap: numbers only) and fills the cards.
// The LAN switch is saved at once and used at the next start of the dashboard.
// ============================================================

const $ = (id) => document.getElementById(id);
const emotionName = (emotion) => T(`common.${emotion}`);
const EMOTIONS = ["angry", "disgust", "fear", "happy", "neutral", "sad", "surprise"];
const dash = "–";
const pct = (value) => (value === null || value === undefined ? dash : `${value}%`);

function duration(seconds) {
  // 3725 -> "1 h 2 min"
  const hours = Math.floor(seconds / 3600), minutes = Math.floor((seconds % 3600) / 60);
  return hours ? T("health.hours_minutes", { h: hours, m: minutes }) : T("health.minutes", { m: minutes });
}

function clockDate(timestamp) {
  // 2026-11-22 18:16 (the same in every language)
  if (!timestamp) return T("health.never");
  const d = new Date(timestamp * 1000), two = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())} ${two(d.getHours())}:${two(d.getMinutes())}`;
}

function row(label, lesson, recent) {
  return `<tr><td>${label}</td><td>${lesson}</td><td>${recent}</td></tr>`;
}

function renderSupervisor(sup) {
  const lesson = sup.lesson, recent = sup.last_10_min;
  const both = (key) => [pct(lesson[key]), pct(recent[key])];
  $("sup-rows").innerHTML = [
    row(T("health.face_reads"), lesson.reads, recent.reads),
    row(T("health.low_confidence"), ...both("low_conf_pct")),
    row(T("health.skipped"), ...both("skipped_pct")),
    row(`&nbsp;&nbsp;· ${T("health.skipped_dark")}`, ...both("dark_pct")),
    row(`&nbsp;&nbsp;· ${T("health.skipped_blurry")}`, ...both("blurry_pct")),
    row(`&nbsp;&nbsp;· ${T("health.skipped_small")}`, ...both("small_pct")),
    row(T("health.far"), ...both("far_pct")),
    row(T("health.side"), ...both("side_pct")),
    row(T("health.agree"), ...both("agree_pct")),
  ].join("");
  $("sup-emotions").innerHTML = EMOTIONS.map((e) =>
    row(emotionName(e), lesson.reads ? pct(lesson.emotions[e]) : dash,
        recent.reads ? pct(recent.emotions[e]) : dash)).join("");
  const list = $("sup-warnings");
  const warnings = recent.enough ? recent.warnings : [];
  list.innerHTML = "";
  if (!recent.enough) {
    list.innerHTML = `<li class="muted">${T("health.not_enough")}</li>`;
  } else if (!warnings.length) {
    list.innerHTML = `<li class="ok">${T("health.no_warnings")}</li>`;
  }
  for (const key of warnings) {
    const item = document.createElement("li");
    item.className = "warn";
    item.textContent = T(`health.warn_${key}`);
    list.appendChild(item);
  }
}

function renderCapture(capture) {
  $("sup-capture").innerHTML = capture.yes_rates.map((r) =>
    `<tr><td>${emotionName(r.emotion)}</td><td>${r.yes}</td><td>${r.no}</td><td>${pct(r.rate)}</td>` +
    `<td>${(capture.thresholds[r.emotion] ?? 0).toFixed(2)}</td></tr>`).join("");
}

function render(d) {
  $("status-dot").className = `health-dot ${d.status}`;
  $("status-name").textContent = T(`health.status_${d.status}`);
  $("status-reason").textContent = T(`health.${d.reason}`);
  $("h-cpu").textContent = `${d.cpu_pct}%`;
  $("h-ram").textContent = T("health.ram_line", { pct: d.ram_used_pct, mb: d.ram_app_mb, gb: d.ram_total_gb });
  $("h-uptime").textContent = duration(d.uptime_seconds);
  $("h-camera").textContent = !d.lesson_running ? T("health.no_lesson")
    : d.camera_connected ? T("health.yes") : T("health.no");
  $("h-resolution").textContent = d.resolution || dash;
  $("h-camera-fps").textContent = d.camera_fps ?? dash;
  $("h-fps").textContent = d.processing_fps ?? dash;
  $("h-ms-face").textContent = d.ms_per_face === null ? dash : `${d.ms_per_face} ms`;
  $("h-delay").textContent = d.delay_ms === null ? dash : `${d.delay_ms} ms`;
  $("h-model").textContent = d.model_set;
  $("h-db").textContent = `${d.database_mb} MB`;
  $("h-backup").textContent = clockDate(d.last_backup);
  if (d.supervisor) renderSupervisor(d.supervisor);
  renderCapture(d.capture);
}

async function refresh() {
  try {
    const response = await fetch("/api/health", { cache: "no-store" });
    if (response.status === 401) { location.href = "/login"; return; }
    if (response.ok) render(await response.json());
  } catch (error) {
    /* the server is restarting: try again next time */
  }
}

$("lan-switch").addEventListener("change", async (event) => {
  const response = await fetch("/api/lan", {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Requested-With": "fetch" },
    body: JSON.stringify({ on: event.target.checked }),
  });
  if (response.ok) {
    const answer = await response.json();
    $("lan-message").hidden = !answer.restart_needed;
  }
});

refresh();
setInterval(refresh, Number($("health-status").dataset.refresh) * 1000);

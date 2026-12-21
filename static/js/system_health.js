// ============================================================
// SMART CLASSROOM - System Health page (head of department only)
// Asks /api/health every 5 s (cheap: numbers only) and updates only the values that changed (no reload,
// no flicker, no layout jump). "Check again" asks for a fresh update at once (the same measurement).
// Old numbers are never shown as live: when the server does not answer, or the camera loop stopped sending
// results, the page says so and greys the numbers out. Messages: web/diagnostics.py (translated keys).
// The LAN switch is saved at once and used at the next start of the dashboard (as before).
// ============================================================

const $ = (id) => document.getElementById(id);
const emotionName = (emotion) => T(`common.${emotion}`);
const EMOTIONS = ["angry", "disgust", "fear", "happy", "neutral", "sad", "surprise"];
const CRITICAL = ["sad", "angry", "fear", "disgust"];
const dash = "–";
const pct = (value) => (value === null || value === undefined ? dash : `${value}%`);
const REFRESH = Number($("health-status").dataset.refresh) * 1000;
const RING = 2 * Math.PI * 26;                 // circumference of the CPU ring (r = 26)
let lastOk = 0;                                // time of the last good answer (ms)
let latest = null;
let busy = false;

function setText(id, text) {
  // only when it changed: no flicker, screen readers are not repeated
  const el = $(id);
  if (el && el.textContent !== String(text)) el.textContent = text;
}

function setWidth(id, value) {
  const el = $(id);
  if (el) el.style.width = `${Math.max(0, Math.min(100, value || 0))}%`;
}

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

function clockTime(ms) {
  const d = new Date(ms), two = (n) => String(n).padStart(2, "0");
  return `${two(d.getHours())}:${two(d.getMinutes())}:${two(d.getSeconds())}`;
}

// ---------------- level 1: overall status + diagnostics ----------------

function diagText(key, part) {
  return T(`diag.${key}_${part}`);
}

function renderStatus(d) {
  const box = $("health-status");
  const main = d.issues[0];
  const severity = Object.fromEntries(d.diagnostics.map((e) => [e.key, e.severity]));
  const problems = d.diagnostics.filter((e) => e.severity !== "green").map((e) => e.key);
  box.dataset.state = d.status;                                     // colour + icon (CSS), never colour alone
  setText("status-name", T(`health.state_${d.status}`));
  setText("status-title", diagText(main, "title"));
  const action = problems.length ? diagText(main, "action") : "";
  $("status-action").hidden = !action;
  setText("status-action", action);
  const more = problems.length - 1;
  $("status-more").hidden = more < 1;
  setText("status-more", more > 0 ? T("health.more_issues", { n: more }) : "");
  // details: every issue with cause, action and explanation; hidden when everything is fine
  $("health-diag").hidden = problems.length === 0;
  const signature = problems.join(",");
  const list = $("diag-list");
  if (list.dataset.keys !== signature) {                            // rebuilt only when the issues change
    list.dataset.keys = signature;
    list.replaceChildren(...problems.map((key) => {
      const item = document.createElement("li");
      item.className = `diag-item ${severity[key]}`;
      const parts = [["title", "b"], ["cause", "p"], ["action", "p"], ["detail", "p"]];
      for (const [part, tag] of parts) {
        const el = document.createElement(tag);
        el.className = `diag-${part}`;
        if (part === "action") el.textContent = `${T("health.recommended")}: ${diagText(key, part)}`;
        else el.textContent = diagText(key, part);
        item.appendChild(el);
      }
      return item;
    }));
  }
}

function markStale(stale, reason) {
  // the server did not answer: keep the old numbers but say clearly that they are not live
  document.body.classList.toggle("health-stale", stale);
  if (stale) {
    $("health-status").dataset.state = "offline";
    setText("status-name", T("health.state_offline"));
    setText("status-title", reason);
    $("status-action").hidden = true;
    $("status-more").hidden = true;
  }
  setText("status-updated", lastOk ? T("health.updated_at", { time: clockTime(lastOk) }) : "");
}

// ---------------- level 2: the four metric cards ----------------

function renderCards(d) {
  const s = d.states;
  setText("h-cpu", `${d.cpu_pct}%`);
  $("cpu-ring").style.strokeDasharray = `${(RING * Math.min(100, d.cpu_pct)) / 100} ${RING}`;
  setText("cpu-state", T(`health.cpu_${s.cpu}`));
  $("card-cpu").dataset.state = s.cpu;
  setText("h-ram", `${d.ram_used_pct}%`);
  setWidth("ram-bar", d.ram_used_pct);
  setText("h-ram-detail", T("health.ram_detail", { mb: d.ram_app_mb, gb: d.ram_total_gb }));
  setText("ram-state", T(`health.ram_${s.ram}`));
  $("card-ram").dataset.state = s.ram;

  const waiting = !d.lesson_running;
  const frozen = !waiting && d.live_age_s !== null && d.live_age_s > d.stale_after_s;   // the camera loop stopped
  for (const id of ["card-camera", "card-processing"]) {
    const card = $(id);
    card.classList.toggle("is-waiting", waiting);
    card.classList.toggle("is-stale", frozen);
    card.querySelector(".metric-live").hidden = waiting;
    card.querySelector(".metric-wait").hidden = !waiting;
  }
  $("card-camera").dataset.state = s.camera;
  $("card-processing").dataset.state = s.processing;
  setText("h-fps", d.processing_fps ?? dash);
  const info = [d.camera_name, d.resolution].filter(Boolean).join(" · ");
  setText("h-camera-info", info || " ");
  setText("camera-state", frozen ? T("health.not_updating", { s: Math.round(d.live_age_s) })
    : T(`health.camera_${s.camera}`));
  setText("h-processing", d.processing_ms ?? dash);
  setText("h-ms-face", d.ms_per_face === null ? " " : T("health.ms_per_face_value", { ms: d.ms_per_face }));
  setText("processing-state", frozen ? T("health.not_updating", { s: Math.round(d.live_age_s) })
    : T(`health.processing_${s.processing}`));
}

function renderLastLesson(d) {
  const box = $("last-lesson"), last = d.last_lesson;
  box.hidden = !last;
  if (!last) return;
  const notAvailable = T("health.not_available");
  setText("ll-when", `${clockDate(last.started_at)} · ${T("health.minutes", { m: Math.round(last.minutes) })}`);
  setText("ll-cpu", last.cpu_pct === null ? notAvailable : `${last.cpu_pct}%`);
  setText("ll-fps", last.fps === null ? notAvailable : last.fps);
  setText("ll-ms", last.processing_ms === null ? notAvailable
    : T("health.inference_value", { ms: last.processing_ms, face: last.ms_per_face ?? dash }));
  $("ll-link").href = `/report/${last.id}`;
}

// ---------------- level 3: AI Model Supervisor + capture calibration ----------------

function row(label, lesson, recent) {
  return `<tr><td>${label}</td><td>${lesson}</td><td>${recent}</td></tr>`;
}

function renderSupervisor(sup) {
  const lesson = sup.lesson, recent = sup.last_10_min;
  setText("sup-reads", lesson.reads);
  setText("sup-reads-recent", T("health.reads_recent", { n: recent.reads }));
  setText("sup-agree", pct(lesson.agree_pct));
  setWidth("sup-agree-bar", lesson.agree_pct);
  setText("sup-lowconf", pct(lesson.low_conf_pct));
  setWidth("sup-lowconf-bar", lesson.low_conf_pct);
  // secondary numbers: only rows that have a value now (unavailable ones are left out, not shown as dashes)
  const both = (key) => [pct(lesson[key]), pct(recent[key])];
  const rows = [["health.skipped", "skipped_pct"], ["health.skipped_dark", "dark_pct"],
    ["health.skipped_blurry", "blurry_pct"], ["health.skipped_small", "small_pct"], ["health.far", "far_pct"],
    ["health.side", "side_pct"]].filter(([, key]) => lesson[key] !== null || recent[key] !== null);
  $("sup-more").hidden = !lesson.reads && !recent.reads;
  $("sup-rows").innerHTML = rows.map(([label, key]) => row(T(label), ...both(key))).join("");
  $("sup-emotions").innerHTML = EMOTIONS.map((e) =>
    row(emotionName(e), lesson.reads ? pct(lesson.emotions[e]) : dash,
        recent.reads ? pct(recent.emotions[e]) : dash)).join("");
  // limitations stay visible: "not enough reads yet" is never hidden
  const list = $("sup-warnings");
  const warnings = recent.enough ? recent.warnings : [];
  const signature = `${recent.enough}|${warnings.join(",")}`;
  if (list.dataset.keys === signature) return;
  list.dataset.keys = signature;
  list.innerHTML = "";
  if (!recent.enough) list.innerHTML = `<li class="muted">${T("health.not_enough")}</li>`;
  else if (!warnings.length) list.innerHTML = `<li class="ok">${T("health.no_warnings")}</li>`;
  for (const key of warnings) {
    const item = document.createElement("li");
    item.className = "warn";
    item.textContent = T(`health.warn_${key}`);
    list.appendChild(item);
  }
}

function renderCapture(capture) {
  const rates = Object.fromEntries(capture.yes_rates.map((r) => [r.emotion, r]));
  const box = $("calib-row");
  if (!box.children.length) {                                       // built once, then only values change
    box.innerHTML = CRITICAL.map((e) => `<div class="calib-item" data-emotion="${e}">
      <span class="calib-name">${emotionName(e)}</span><b class="calib-limit"></b>
      <span class="calib-counts muted small"></span><span class="calib-rate muted small"></span></div>`).join("");
  }
  const put = (el, text) => { if (el.textContent !== text) el.textContent = text; };
  for (const e of CRITICAL) {
    const item = box.querySelector(`[data-emotion="${e}"]`), r = rates[e] || { yes: 0, no: 0, rate: null };
    put(item.querySelector(".calib-limit"), (capture.thresholds[e] ?? 0).toFixed(2));
    put(item.querySelector(".calib-counts"), T("health.yes_no_rate", { yes: r.yes, no: r.no }));
    put(item.querySelector(".calib-rate"), `${T("capstatus.yes_rate")}: ${r.rate === null ? dash : `${r.rate}%`}`);
  }
  const learned = (capture.learned || []).map(emotionName);
  setText("calib-learned", learned.length ? T("health.learned_for", { list: learned.join(", ") })
    : T("health.learned_none"));
}

// ---------------- level 4: technical details ----------------

function renderTechnical(d) {
  setText("h-uptime", duration(d.uptime_seconds));
  setText("h-resolution", d.resolution || dash);
  setText("h-camera-fps", d.camera_fps ?? dash);
  setText("h-delay", d.delay_ms === null ? dash : `${d.delay_ms} ms`);
  setText("h-db", `${d.database_mb} MB`);
  setText("h-backup", clockDate(d.last_backup));
  setText("h-model", d.model_set);
}

function render(d) {
  latest = d;
  lastOk = Date.now();
  document.body.classList.remove("health-stale");
  renderStatus(d);
  renderCards(d);
  renderLastLesson(d);
  if (d.supervisor) renderSupervisor(d.supervisor);
  renderCapture(d.capture);
  renderTechnical(d);
  setText("status-updated", T("health.updated_at", { time: clockTime(lastOk) }));
}

async function refresh() {
  if (busy) return;                                                 // never two requests at the same time
  busy = true;
  try {
    const response = await fetch("/api/health", { cache: "no-store" });
    if (response.status === 401) { location.href = "/login"; return; }
    if (response.ok) render(await response.json());
    else markStale(true, T("health.offline_reason"));
  } catch (error) {
    markStale(true, T("health.offline_reason"));                    // the server is restarting or unreachable
  } finally {
    busy = false;
  }
}

$("check-again").addEventListener("click", async (event) => {
  const button = event.currentTarget;
  button.disabled = true;
  await refresh();
  button.disabled = false;
});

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

// numbers older than two refresh periods are never shown as live (e.g. the laptop slept, the tab was frozen)
setInterval(() => {
  if (lastOk && Date.now() - lastOk > 2 * REFRESH) markStale(true, T("health.offline_reason"));
}, 1000);

refresh();
setInterval(refresh, REFRESH);

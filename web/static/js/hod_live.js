// Head of Department live view (/hod/live, v1.3.0): VIEW ONLY.
// Without a class: lists the running classes. With a class (?session=ID): asks the server every 2 s for the class
// numbers (/api/hod/live) and shows engagement, class mood, timeline, alerts and the lesson timer.
// This page never asks for a camera picture and never uses this laptop's camera; it has no Start / Stop buttons.
// While it is open the teacher's Live Monitor shows "Head of Department is viewing"; leaving tells the server.

const $ = (id) => document.getElementById(id);
const view = $("hod-view");
const sessionId = view.dataset.session ? Number(view.dataset.session) : null;
const emotionName = (emotion) => (emotion ? T(`common.${emotion}`) : "–");
let timerBase = null;        // { elapsed: seconds from the server, at: when it arrived }

function clockText(seconds) {
  const s = Math.max(0, Math.floor(seconds));
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), r = s % 60;
  const two = (n) => String(n).padStart(2, "0");
  return h ? `${h}:${two(m)}:${two(r)}` : `${two(m)}:${two(r)}`;
}

function cell(text) {
  const td = document.createElement("td");
  td.textContent = text;
  return td;
}

async function getJSON(url) {
  const response = await fetch(url, { cache: "no-store", headers: { "X-Requested-With": "fetch" } });
  if (response.status === 401) { location.href = "/login"; return null; }
  return response.ok ? response.json() : null;
}

// ---------------- the list of running classes ----------------
async function refreshList() {
  const data = await getJSON("/api/hod/live");
  if (!data) return;
  const rows = $("hod-list-rows");
  rows.replaceChildren();
  if (!data.classes.length) {
    const tr = document.createElement("tr");
    const td = cell(T("hodlive.none_running"));
    td.colSpan = 6; td.className = "table-empty";
    tr.append(td); rows.append(tr);
    return;
  }
  data.classes.forEach((c) => {
    const tr = document.createElement("tr");
    tr.append(cell(c.class_name), cell(c.teacher || "–"), cell(c.started), cell(clockText(c.elapsed_s)), cell(String(c.students)));
    const open = document.createElement("td");
    const link = document.createElement("a");
    link.className = "btn btn-small"; link.href = `/hod/live?session=${c.session_id}`;
    link.textContent = T("hodlive.open_view");
    open.append(link); tr.append(open); rows.append(tr);
  });
}

// ---------------- one class, view only ----------------
function renderTimeline(history) {
  const box = $("hod-timeline");
  box.replaceChildren();
  const most = Math.max(1, ...history.map((m) => m.high + m.medium + m.low));
  history.forEach((m) => {
    const column = document.createElement("div");
    column.className = "hod-bar";
    column.title = `${m.minute} · ${T("common.high")} ${m.high} · ${T("common.medium")} ${m.medium} · ${T("common.low")} ${m.low}`;
    ["low", "medium", "high"].forEach((level) => {
      const part = document.createElement("span");
      part.className = `hod-part ${level}`;
      part.style.height = `${(m[level] / most) * 100}%`;
      column.append(part);
    });
    const label = document.createElement("small");
    label.textContent = m.minute;
    column.append(label);
    box.append(column);
  });
  if (!history.length) box.textContent = T("hodlive.waiting_data");
}

function renderAlerts(alerts) {
  const body = $("hod-alerts");
  body.replaceChildren();
  if (!alerts.length) {
    const tr = document.createElement("tr");
    const td = cell(T("hodlive.no_alerts"));
    td.colSpan = 5; td.className = "table-empty";
    tr.append(td); body.append(tr);
    return;
  }
  alerts.slice().reverse().forEach((a) => {
    const tr = document.createElement("tr");
    const status = document.createElement("td");
    const pill = document.createElement("span");
    pill.className = `pill ${a.status === "active" ? "low" : "high"}`;
    pill.textContent = a.status === "active" ? T("hodlive.active") : T("hodlive.resolved");
    status.append(pill);
    tr.append(cell(a.fired || a.started), cell(`${a.peak_low_pct}%`), cell(clockText(a.duration_s)),
              cell(emotionName(a.main_emotion)), status);
    body.append(tr);
  });
}

function renderView(d) {
  if (!d.running) {
    $("hod-ended").hidden = !d.ended;
    $("hod-alert").hidden = true;
    if (d.report_url) $("hod-report").href = d.report_url;
    timerBase = null;
    return;
  }
  $("hod-ended").hidden = true;
  const s = d.stats;
  $("hod-class").textContent = d.class_name;
  $("hod-teacher").textContent = d.teacher ? ` · ${d.teacher}` : "";
  $("hod-started").textContent = d.started;
  $("hod-activity").textContent = d.activity_label || d.activity || "–";
  timerBase = { elapsed: d.elapsed_s, at: Date.now() };
  const total = s.total || 0;
  $("hod-engagement").textContent = total ? `${Math.round(s.engagement_pct)}%` : "–";
  $("hod-high").textContent = `${T("common.high")} ${s.high}`;
  $("hod-medium").textContent = `${T("common.medium")} ${s.medium}`;
  $("hod-low").textContent = `${T("common.low")} ${s.low}`;
  $("hod-participating").textContent = `${s.participating} / ${total}`;
  $("hod-participating-sub").textContent = total ? T("hodlive.pct_of_class", { pct: Math.round(s.participating_pct) }) : "–";
  $("hod-lowshare").textContent = total ? `${Math.round(s.low_share_pct)}%` : "–";
  $("hod-lowshare").classList.toggle("t-low", total > 0 && s.low_share_pct > d.threshold);
  $("hod-lowshare-sub").textContent = T("hodlive.threshold", { pct: d.threshold });
  $("hod-mood").textContent = emotionName(s.most_common_emotion);
  $("hod-mood-sub").textContent = total ? T("hodlive.mood_count", { n: s.most_common_count, total }) : "–";
  const alert = d.active_alert;
  $("hod-alert").hidden = !alert;
  if (alert) {
    $("hod-alert-text").textContent = T("hodlive.alert_text", { n: alert.not_participating, total: alert.total,
                                                                  pct: alert.peak_low_pct, threshold: d.threshold });
  }
  renderTimeline(d.history);
  renderAlerts(d.alerts);
}

async function refreshView() {
  const data = await getJSON(`/api/hod/live?session=${sessionId}`);
  if (data) renderView(data);
}

function tickTimer() {
  if (timerBase) $("hod-timer").textContent = clockText(timerBase.elapsed + (Date.now() - timerBase.at) / 1000);
}

function leave() {
  // tells the server at once that this HoD left (the teacher's notice disappears); keepalive survives the unload
  const token = document.querySelector("meta[name=csrf-token]");
  fetch("/api/hod/leave", { method: "POST", keepalive: true,
    headers: { "Content-Type": "application/json", "X-Requested-With": "fetch", ...(token ? { "X-CSRF-Token": token.content } : {}) },
    body: JSON.stringify({ session: sessionId }) }).catch(() => {});
}

if (sessionId) {
  refreshView();
  setInterval(refreshView, 2000);
  setInterval(tickTimer, 1000);
  window.addEventListener("pagehide", leave);
} else {
  refreshList();
  setInterval(refreshList, 3000);
}

// Head of Department live view (/hod/live, v1.3.0): VIEW ONLY.
// Without a class (v1.4.0 "Watch Live Class"): the running classes as buttons, or "No live class right now".
// With a class (?session=ID): asks the server EVERY SECOND (v1.3.1, like the teacher's Live Monitor) for the class
// numbers (/api/hod/live) and shows engagement, class mood, face count, expression mix, timeline, alerts and the
// lesson timer. v1.3.1: also the SAME camera picture the teacher sees (/video_feed, made once by the laptop - this
// page never makes the laptop run the AI again). This device's own camera is never used; no Start / Stop buttons.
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

// ---------------- the running classes: choose one to watch ----------------
async function refreshList() {
  const data = await getJSON("/api/hod/live");
  if (!data) return;
  $("hod-none").hidden = data.classes.length > 0;
  $("hod-list").hidden = data.classes.length === 0;
  $("hod-choices").replaceChildren(...data.classes.map((c) => {
    const link = document.createElement("a");
    link.className = "hod-choice";
    link.href = `/hod/live?session=${c.session_id}`;
    link.innerHTML = '<span class="hod-choice-live"></span><span class="hod-choice-text"><b translate="no"></b><small></small></span>'
                   + '<span class="btn btn-gold"></span>';
    link.querySelector(".hod-choice-live").textContent = T("hodlive.live_now");
    link.querySelector("b").textContent = c.class_name;
    link.querySelector("small").textContent =
      [c.teacher, clockText(c.elapsed_s), `${T("live.students_detected")}: ${c.students}`].filter(Boolean).join(" · ");
    link.querySelector(".btn").textContent = T("hodlive.watch_button");
    return link;
  }));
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
    pill.className = `pill ${a.status === "Active" ? "low" : "high"}`;
    pill.textContent = a.status === "Active" ? T("hodlive.active") : T("hodlive.resolved");
    status.append(pill);
    tr.append(cell(a.fired || a.started), cell(`${a.peak_low_pct}%`), cell(clockText(a.duration_s)),
              cell(emotionName(a.main_emotion)), status);
    body.append(tr);
  });
}

// ---------------- v1.3.1: the camera picture (the teacher's stream) ----------------
const video = $("hod-video");
let videoOn = false;

// v1.4.0: a phone that was locked or in another app comes back to the newest picture, never to an old one
document.addEventListener("visibilitychange", () => {
  if (!sessionId) return;
  if (document.hidden) showVideo(false); else refreshView();
});

function showVideo(on, text) {
  $("hod-live-badge").hidden = !on;
  $("hod-video-empty").hidden = on;
  if (text) $("hod-video-empty").textContent = text;
  if (on && !videoOn) video.src = `/video_feed?t=${Date.now()}`;       // a new stream (never cached)
  if (!on && videoOn) video.removeAttribute("src");                  // stops the stream
  videoOn = on;
}
video.addEventListener("error", () => {                               // no picture for this device: numbers stay
  videoOn = false;
  $("hod-live-badge").hidden = true;
  $("hod-video-empty").hidden = false;
  $("hod-video-empty").textContent = T("hodlive.video_unavailable");
});

function renderMix(s) {
  const list = $("hod-mix");
  const levels = JSON.parse(list.dataset.levels);
  const emotions = JSON.parse(list.dataset.emotions);
  const counts = s.emotion_counts || {};
  const total = s.total || 0;
  list.replaceChildren();
  emotions.forEach((emotion) => {
    const n = counts[emotion] || 0;
    const li = document.createElement("li");
    li.innerHTML = '<span class="bar-label"></span><span class="bar-track"><span class="bar-fill"></span></span><span class="bar-value"></span>';
    li.querySelector(".bar-label").textContent = emotionName(emotion);
    const fill = li.querySelector(".bar-fill");
    fill.classList.add((levels[emotion] || "medium").toLowerCase());
    fill.style.width = `${total ? (n / total) * 100 : 0}%`;
    li.querySelector(".bar-value").textContent = total ? `${n} (${Math.round((n / total) * 100)}%)` : "0";
    list.append(li);
  });
}

async function watchForNewLesson() {
  // after the lesson ended: a lesson that starts now is offered below ("Choose a class to watch")
  await refreshList();
}

function renderView(d) {
  if (!d.running) {
    $("hod-ended").hidden = !d.ended;
    $("hod-alert").hidden = true;
    if (d.report_url) $("hod-report").href = d.report_url;
    timerBase = null;
    showVideo(false, T("hodlive.no_live_now"));
    watchForNewLesson();
    return;
  }
  $("hod-ended").hidden = true;
  $("hod-none").hidden = $("hod-list").hidden = true;
  const s = d.stats;
  $("hod-class").textContent = d.class_name;
  $("hod-teacher").textContent = d.teacher ? ` · ${d.teacher}` : "";
  $("hod-started").textContent = d.started;
  $("hod-activity").textContent = d.activity_label || d.activity || "–";
  timerBase = { elapsed: d.elapsed_s, at: Date.now() };
  const total = s.total || 0;
  const cam = d.camera || {};
  showVideo(Boolean(cam.connected) || d.demo, T("hodlive.video_waiting"));
  $("hod-camera-info").textContent = cam.connected ? `${cam.resolution || ""} · ${cam.fps} fps` : "";
  $("hod-faces").textContent = String(total);
  $("hod-faces-sub").textContent = cam.connected ? T("hodlive.camera_on", { fps: cam.fps }) : T("live.camera_not_connected");
  renderMix(s);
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
  if (document.hidden) return;                     // a phone in the pocket: ask nothing, stream nothing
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
  setInterval(refreshView, 1000);                 // v1.3.1: every second, like the teacher's Live Monitor
  setInterval(tickTimer, 1000);
  window.addEventListener("pagehide", leave);
} else {
  refreshList();
  setInterval(refreshList, 2000);
}

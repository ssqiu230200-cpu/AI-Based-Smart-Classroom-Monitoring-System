// ============================================================
// SMART CLASSROOM - Live Monitor page
// Every second: ask the server for the latest numbers (/api/live)
// and update the cards, students list and charts.
// The camera picture comes separately from /video_feed.
// Texts: T("key") from common.js (the server already translates its messages).
// ============================================================

// Emotions + engagement levels come from models/labels.json (put on the page by base.html)
const EMOTION_LEVEL = MODEL_LABELS.levels;
const EMOTIONS = MODEL_LABELS.labels;
const DONUT_LENGTH = 2 * Math.PI * 44;    // circumference of the donut circle (r = 44)

let studentFilter = "all";      // all | yes | no
let dismissedAlert = null;      // number of the alert the teacher dismissed
let streaming = false;          // is the <img> showing the video stream?
let latest = null;              // last data from the server
let hodWasViewing = false;      // was a head of department watching at the last refresh?
let toastedLesson = null;       // the lesson the "Head of Department is viewing" pop-up was already shown for

const $ = (id) => document.getElementById(id);
const percent = (value) => `${Math.round(value)}%`;
// "sad" -> "Sad" / "خەمبار" / "Sedih";  "High" -> "High" / "بەرز" / "Tinggi"
const emotionName = (emotion) => (emotion ? T(`common.${emotion}`) : "–");
const levelName = (level) => T(`common.${level.toLowerCase()}`);
const COACH_LEVEL = { Good: "messages.good", Watch: "messages.watch", Act: "messages.act" };


// ---------------- talking to the server ----------------

async function refresh() {
  try {
    const response = await fetch("/api/live", { cache: "no-store" });
    if (response.status === 401) { location.href = "/login"; return; }
    latest = await response.json();
    render(latest);
  } catch (error) {
    setPill("low", T("common.server_not_reachable"));
  }
}

async function post(url, body) {
  // The X-Requested-With header proves the request comes from our own page (see app.py)
  const response = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Requested-With": "fetch" },
    body: JSON.stringify(body || {}),
  });
  if (response.status === 401) location.href = "/login";
  return response;
}


// ---------------- drawing the page ----------------

function render(data) {
  // v1.3.0: small notice while a head of department has this class open (view only, /hod/live)
  const viewing = document.getElementById("hod-viewing");
  if (viewing) viewing.hidden = !data.hod_viewing;
  // v1.4.0: tells the teacher ONCE when the head of department starts watching (the small notice above stays)
  if (data.hod_viewing && !hodWasViewing && data.lesson && data.lesson.may_control && !IS_ADMIN
      && toastedLesson !== data.lesson.id) {                 // once per lesson, however many viewers come and go
    toastedLesson = data.lesson.id;
    SmartClassroom.showToast({ severity: "info", title: T("hodlive.viewing_title"), text: T("hodlive.viewing_text") });
  }
  hodWasViewing = Boolean(data.hod_viewing);
  renderWatch(data);
  renderShare(data);
  renderHeader(data);
  renderCamera(data);
  renderKpis(data);
  renderAlert(data);
  renderInstant(data);
  renderF9(data);
  renderCapturePanel(data.capture_panel);
  renderAICoach(data);
  renderAssistant(data);
  renderCoachStrip(data);
  renderPresenting(data);
  if (document.activeElement !== $("activity")) $("activity").value = data.activity;
  SmartClassroom.notifyInsights(data.insights.recent, data.settings.sound);
  renderStudents(data.students);
  renderHistory(data.history);
  renderDonut(data.stats);
  renderEmotions(data.stats.emotion_counts);
}

// ---------------- v1.4.0: the head of department's two modes on this page ----------------
// "Watch Live Class": a teacher's running lesson, view only (the same picture and numbers), or "No live class right
// now". "Open My Camera" (laptop only): Start / Stop of an own lesson. Switching only changes the view.
const HEAD_MODE = document.getElementById("head-modes") ? document.getElementById("head-modes").dataset.mode : null;
let watchedLesson = null;
function renderWatch(data) {
  if (!HEAD_MODE) return;
  const w = data.watch || {};
  const teachersLesson = data.running && !w.own_lesson;
  // a phone / other computer only watches - also the head of department's own lesson (the server refuses it too)
  const watchOnly = teachersLesson || data.not_shared || !w.on_laptop || (HEAD_MODE === "watch" && !w.own_lesson);
  document.body.classList.toggle("watch-only", watchOnly);
  $("watch-chip").hidden = !teachersLesson;
  const busy = HEAD_MODE === "camera" && teachersLesson ? ` — ${T("hodlive.teacher_lesson_running")}` : "";
  $("watch-teacher").textContent = (w.teacher ? `· ${w.teacher}` : "") + busy;
  watchedLesson = teachersLesson ? data.lesson.id : null;
}
function noLessonText(data) {
  // the camera box when nothing can be shown: "No live class right now" (watch mode or a lesson that is not shared)
  if (data.not_shared || (HEAD_MODE === "watch" && !data.running)) return T("hodlive.no_live_now");
  return null;
}
window.addEventListener("pagehide", () => {               // the teacher's "viewing" notice ends at once
  if (!watchedLesson) return;
  fetch("/api/hod/leave", { method: "POST", keepalive: true,
    headers: { "Content-Type": "application/json", "X-Requested-With": "fetch" },
    body: JSON.stringify({ session: watchedLesson }) }).catch(() => {});
});

function setPill(kind, text) {
  // Small status text with a coloured dot: high = green, low = orange, neutral = grey
  const pill = $("camera-pill");
  pill.className = `status ${kind}`;
  pill.textContent = text;
}

function renderHeader(data) {
  $("session-time").textContent = data.session_start || T("live.not_started");
  $("class-name").textContent = data.class_name;
  const button = $("session-btn");
  if (!button.hasAttribute("aria-busy")) {           // "Stopping…" stays until the server has answered
    button.textContent = data.running ? T("live.stop_session") : T("live.start_session");
    button.classList.toggle("btn-stop", data.running);
  }

  if (!data.running) setPill("neutral", T("messages.session_stopped"));
  else if (data.camera.connected) setPill("high", T("live.camera_connected"));
  else setPill("low", T("live.camera_not_connected"));

  // Orange number in the sidebar + sound for a new alert (common.js)
  SmartClassroom.updateAlerts(data.active_alert, data.settings.sound);
  renderCaptureChip(data.capture);
}

function renderCaptureChip(capture) {
  // Critical emotion capture (only when switched on): "3 to review", or why nothing is captured
  const chip = $("capture-chip");
  if (!chip) return;
  if (capture && capture.not_informed) chip.textContent = T("capture.not_informed_no_capture");
  else if (capture && capture.to_review > 0 && latest && !latest.running) {
    chip.textContent = T("capture.n_captures_to_review_now", { n: capture.to_review });   // after Stop
  } else if (capture) chip.textContent = T("capture.n_to_review", { n: capture.to_review });   // also "0 to review"
  chip.hidden = !capture;                       // shown whenever the capture is switched on
  // Pause / Resume capture: only in a lesson that captures, for its lecturer or the head of department
  const pause = $("capture-pause");
  pause.hidden = !(capture && capture.can_pause);
  if (capture) pause.textContent = capture.paused ? T("capture.resume_capture") : T("capture.pause_capture");
  if (capture) SmartClassroom.setModeBadge(capture.mode, capture.badge);
}

if ($("capture-pause")) $("capture-pause").addEventListener("click", async () => {
  const paused = !(latest && latest.capture && latest.capture.paused);
  await post("/api/capture/pause", { paused });
  refresh();
});

let streamCamera = null;        // which camera/video the open stream belongs to

function renderCamera(data) {
  const image = $("camera-img");
  // Privacy: opened from the internet (tunnel) -> the camera picture is never requested (the server refuses
  // it too); only the numbers, charts and messages are shown. The camera view stays on the laptop.
  if (REMOTE_VIEWER) {
    $("camera-empty").hidden = false;
    $("camera-empty").textContent = T("live.camera_only_on_laptop");
    $("live-badge").hidden = !data.running;
    $("camera-info").textContent = "";
    $("camera-problem").hidden = true;
    return;
  }
  if (data.running && streaming && streamCamera !== data.camera.name) streaming = false;   // source changed
  streamCamera = data.camera.name;
  // Camera problem: say why, offer Retry / demo mode / video (instead of a broken page)
  const problem = data.running && !data.camera.connected && data.camera.error;
  $("camera-problem").hidden = !problem;
  if (problem) $("camera-error").textContent = data.camera.error;
  // Open the video stream only when the camera really sends pictures
  // (Presenting: no stream at all - the camera view is hidden)
  if (data.running && data.camera.connected && !streaming && !presenting && !document.hidden) {
    image.src = `/video_feed?t=${Date.now()}`;      // new address = new stream
    streaming = true;
  } else if ((!data.running || !data.camera.connected || presenting) && streaming) {
    closeStream();
  }
  $("live-badge").hidden = !data.running;
  const empty = $("camera-empty");
  empty.hidden = data.running && data.camera.connected;
  empty.innerHTML = data.running ? T("live.waiting_for_the_camera") : THtml("live.session_stopped_press_start_session_to");
  const headText = noLessonText(data);
  if (headText) { empty.textContent = headText; empty.hidden = data.running && data.camera.connected && !data.not_shared; }

  const camera = data.camera;
  $("camera-info").textContent = data.running
    ? `· ${camera.name} · ${T("model.n_fps", { n: camera.fps })}${camera.resolution ? " · " + camera.resolution : ""}`
    : "";
  $("labels-btn").textContent = data.settings.show_labels ? T("live.hide_labels") : T("live.show_labels");
}

function renderKpis(data) {
  const s = data.stats;
  $("kpi-students").textContent = s.total;
  $("kpi-students-sub").textContent = data.running
    ? (data.camera.connected ? `${T("live.camera_connected")} · ${T("model.n_fps", { n: data.camera.fps })}`
                             : T("live.camera_not_connected"))
    : T("live.no_active_session");

  $("kpi-participating").textContent = `${s.participating} / ${s.total}`;
  $("kpi-participating-sub").textContent = T("live.pct_of_the_class", { pct: Math.round(s.participating_pct) });

  $("kpi-engagement").textContent = percent(s.engagement_pct);
  $("kpi-high").textContent = `${T("common.high")} ${s.high}`;
  $("kpi-medium").textContent = `${T("common.medium")} ${s.medium}`;
  $("kpi-low").textContent = `${T("common.low")} ${s.low}`;

  const threshold = data.settings.threshold;
  const above = s.total > 0 && s.low_share_pct > threshold;
  $("kpi-lowshare").textContent = percent(s.low_share_pct);
  $("kpi-lowshare").classList.toggle("t-low", above);
  const limit = document.createElement("b");
  limit.className = above ? "t-low" : "t-high";
  limit.textContent = above ? T("live.above_limit") : T("live.below_limit");
  $("kpi-lowshare-sub").replaceChildren(`${T("live.alert_threshold", { t: threshold })} · `, limit);

  // Head direction (only when switched on in config.py): "Facing 15 · Reading/writing 6 · Looking away 3"
  const heads = $("head-counts");
  heads.hidden = !s.head_counts;
  if (s.head_counts) {
    // "emotion not readable" = turned too far; "Far" = far from the camera (20-35 px face):
    // with FAR_FACE_EMOTION on the emotion is read and counts half (s.far), else head direction only (s.too_small)
    const turned = (s.not_readable || 0) - (s.too_small || 0);
    const far = s.far || s.too_small || 0;
    heads.textContent = T("live.head_counts", s.head_counts)
      + (turned > 0 ? ` · ${T("live.emotion_not_readable_n", { n: turned })}` : "")
      + (far ? ` · ${T("live.too_small_n", { n: far })}` : "");
  }

  $("kpi-emotion").textContent = emotionName(s.most_common_emotion);
  $("kpi-emotion-sub").textContent = s.total
    ? T("live.n_of_total_students_pct", { n: s.most_common_count, total: s.total,
                                          pct: Math.round(100 * s.most_common_count / s.total) })
    : T("live.no_students_detected");

  // The same numbers on top of the full-screen camera view (only visible in full screen)
  $("fs-students").textContent = s.total;
  $("fs-participating").textContent = `${s.participating} / ${s.total}`;
  $("fs-engagement").textContent = percent(s.engagement_pct);
  $("fs-levels").textContent = `${T("common.high")} ${s.high} · ${T("common.medium")} ${s.medium} · ${T("common.low")} ${s.low}`;
  $("fs-lowshare").textContent = percent(s.low_share_pct);
  $("fs-lowshare").classList.toggle("t-low", above);
  $("fs-emotion").textContent = emotionName(s.most_common_emotion);
}

const COACH_SHOW_SECONDS = 300;       // a Watch / Act message stays in the banner for 5 minutes
const COACH_GOOD_SECONDS = 60;        // good news only for 1 minute (the class can change quickly)
let dismissedCoach = null;            // time of the Coach message the teacher dismissed
let shownCoach = null;                // the Coach message in the banner now (for the buttons)

function freshCoachMessage(data) {
  if (!COACH_ENABLED) return null;                       // AI teaching assistant switched off (config.py)
  const coach = data.coach;
  const message = coach && coach.enabled && data.running ? coach.latest : null;
  if (!message || message.time === dismissedCoach) return null;
  if (message.kind === "on_demand" && message.details) return null;   // Part 1 C: shown in the F9 panel instead
  const good = message.level === "Good" || message.level === null;
  if (good && data.active_alert) return null;            // an active alert is more important than good news
  return Date.now() / 1000 - message.time < (good ? COACH_GOOD_SECONDS : COACH_SHOW_SECONDS) ? message : null;
}

function renderAlert(data) {
  const alert = data.active_alert;
  const message = freshCoachMessage(data);
  shownCoach = message;
  const show = message !== null || (alert !== null && alert.number !== dismissedAlert);
  const banner = $("alert-banner");
  banner.hidden = !show;
  // Coach parts are only visible for a Coach message
  ["coach-action", "coach-why", "coach-another", "coach-quiet"].forEach((id) => { $(id).hidden = !message; });
  $("coach-try").hidden = !(message && message.tip_id && !message.answer);
  banner.className = `alert-banner${message ? " coach-" + (message.level || "Good").toLowerCase() : ""}`;
  // Discreet (Settings, on by default) or Presenting: only the tip - no low %, no "not participating"
  const discreet = data.settings.discreet || presenting;
  // Explainable alerts: one short reason from the numbers (not in discreet mode: it shows percentages)
  const reason = discreet || !show ? "" : SmartClassroom.reasonText(message ? message.explain : alert && alert.explain);
  $("alert-reason").textContent = reason;
  $("alert-reason").hidden = !reason;
  if (message) {
    // Level + engagement % with arrow, then ONE action (bigger) and a short why
    $("alert-title").textContent = discreet ? T("common.suggestion")
      : message.level ? T(COACH_LEVEL[message.level]) : T("common.status");
    $("alert-message").textContent = discreet ? "" : message.headline;
    $("alert-advice").textContent = alert && !discreet
      ? `· ${T("live.n_of_total_not_participating", { n: data.stats.not_participating, total: data.stats.total })}` : "";
    $("alert-line").querySelector(".dash").hidden = discreet;
    $("coach-action").textContent = message.answer === "tried"
      ? `${message.action} · ${T("live.noted_checked_again")}` : message.action;
    $("coach-why").textContent = message.why && !discreet ? T("common.why_text", { text: message.why }) : "";
    $("coach-why").hidden = discreet || !message.why;
    return;
  }
  $("alert-title").textContent = discreet ? T("common.suggestion") : T("live.low_engagement_alert");
  $("alert-line").querySelector(".dash").hidden = false;
  if (show && discreet) {
    const top = data.suggestions && alert && data.suggestions.alert_number === alert.number ? data.suggestions.items[0] : null;
    $("alert-message").textContent = top ? top.action : T("live.consider_a_quick_check_in_or");
    $("alert-advice").textContent = "";
    return;
  }
  if (show) {
    const s = data.stats;
    // Small class (fewer than 5 faces): counts only - "2 of 4 students" is fairer than "50%"
    if (data.small_class) {
      $("alert-message").textContent = T("messages.small_class_n_of_total_students", { n: s.not_participating, total: s.total });
    } else {
      // One translated sentence "Low engagement alert — 7 of 24 ..." - the part before " — " is the bold title
      const sentence = T("messages.low_engagement_alert_n_of_total", { n: s.not_participating, total: s.total,
                                                                      pct: Math.round(s.low_share_pct), t: data.settings.threshold });
      const [title, ...rest] = sentence.split(" — ");
      if (rest.length) $("alert-title").textContent = title;
      $("alert-message").textContent = rest.length ? rest.join(" — ") : sentence;
    }
    // Top "What can I do?" suggestion for this alert (AI or standard tip), else the assistant's advice
    const top = data.suggestions && data.suggestions.alert_number === alert.number ? data.suggestions.items[0] : null;
    const advice = AI_ASSISTANT && data.insights.current.find((i) => i.severity === "warning" || i.severity === "attention");
    if (top) {
      const label = data.suggestions.source === "ai" ? T("common.ai_suggestion") : T("alerts.standard_tip");
      $("alert-advice").textContent = `${label}: ${top.action} ${top.why}`;
    } else {
      $("alert-advice").textContent = advice
        ? T("common.suggested_text", { text: advice.actions[0] }) : T("live.consider_a_quick_check_in_or");
    }
  }
}

// ---------------- Job 3: the AI Coach panel (always during a lesson, refreshed every 30 s) ----------------
// Level, emotion bars, learning states (estimated) and 1 main + 2 extra tips with an icon per tip type.
// The server sends the tip texts already translated; the level and emotion names are translated here.
const AIC_LEVEL = { Good: "messages.good", Watch: "messages.watch", Act: "messages.act" };
const answeredTips = new Set();          // "clock|tip id" already answered with 👍/👎 (one answer per tip per refresh)

function aicTip(tip, panelClock, main) {
  const box = document.createElement("div");
  box.className = `aic-tip ${main ? "aic-main-tip" : ""}`;
  const icon = document.querySelector(`#aic-icons [data-kind="${tip.type}"]`);
  const iconBox = document.createElement("span");
  iconBox.className = "aic-icon";
  if (icon) iconBox.innerHTML = icon.innerHTML;
  const text = document.createElement("p");
  text.textContent = tip.text;
  const buttons = document.createElement("span");
  buttons.className = "aic-vote";
  const key = `${panelClock}|${tip.id}`;
  for (const [answer, label, title] of [["useful", "👍", T("aicoach.useful")], ["not_useful", "👎", T("aicoach.not_useful")]]) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "aic-vote-btn";
    button.dataset.edit = "";
    button.textContent = label;
    button.title = title;
    button.setAttribute("aria-label", title);
    button.disabled = answeredTips.has(key);
    button.addEventListener("click", async () => {
      buttons.querySelectorAll("button").forEach((b) => { b.disabled = true; });
      const response = await post("/api/coach/tip-feedback", { tip_id: tip.id, answer });
      if (response.ok) { answeredTips.add(key); button.classList.add("chosen"); }
    });
    buttons.append(button);
  }
  box.append(iconBox, text, buttons);
  return box;
}

function renderAICoach(data) {
  const card = $("ai-coach");
  if (!card) return;                                     // switched off (config.AI_COACH_PANEL)
  const panel = data.ai_coach;
  const empty = $("aic-empty");
  const body = $("aic-body");
  if (!data.running || !panel) {
    card.dataset.level = "none";
    body.hidden = true;
    empty.hidden = false;
    empty.textContent = data.running ? T("aicoach.first_refresh") : T("aicoach.not_running");
    $("aic-level").textContent = "";
    $("aic-time").textContent = "";
    return;
  }
  $("aic-time").textContent = T("aicoach.updated_at", { time: panel.clock });
  if (panel.too_little) {                                // never empty: say why there is no tip yet
    card.dataset.level = "none";
    body.hidden = true;
    empty.hidden = false;
    empty.textContent = panel.text;
    $("aic-level").textContent = "";
    return;
  }
  if (card.dataset.clock === panel.clock) return;        // same refresh: keep the buttons as they are
  card.dataset.clock = panel.clock;
  card.dataset.level = panel.level.toLowerCase();
  empty.hidden = true;
  body.hidden = false;
  $("aic-level").textContent = `${T(AIC_LEVEL[panel.level])} · ${percent(panel.engagement)}`;
  // emotion bars (estimated), coloured by engagement level
  const bars = $("aic-bars");
  bars.innerHTML = "";
  for (const item of panel.mix) {
    const li = document.createElement("li");
    li.innerHTML = `<span class="aic-bar-label"></span><span class="aic-track"><span class="aic-fill"></span></span><b></b>`;
    li.querySelector(".aic-bar-label").textContent = emotionName(item.emotion);
    li.querySelector(".aic-fill").style.width = `${Math.min(100, item.pct)}%`;
    li.querySelector(".aic-fill").classList.add((EMOTION_LEVEL[item.emotion] || "Medium").toLowerCase());
    li.querySelector("b").textContent = percent(item.pct);
    bars.append(li);
  }
  // learning states (estimated class %)
  const states = panel.states;
  $("aic-states").hidden = !states;
  if (states) {
    for (const s of ["distracted", "bored", "confused"]) $(`aic-${s}`).textContent = percent(states[s]);
  }
  $("aic-meaning").textContent = panel.meaning;
  const main = $("aic-main");
  main.innerHTML = "";
  main.append(aicTip(panel.main, panel.clock, true));
  const extras = $("aic-extras");
  extras.innerHTML = "";
  panel.extras.forEach((tip) => extras.append(aicTip(tip, panel.clock, false)));
}

function renderAssistant(data) {
  if (!$("assistant")) return;                           // panel switched off (config.AI_ASSISTANT)
  const body = $("assistant-body");
  const current = data.insights.current;
  const assistant = $("assistant");
  assistant.className = `card assistant ${current.length ? current[0].severity : "calm"}`;

  if (!data.running) {
    const s = data.lesson_summary;
    if (!s) {
      body.innerHTML = `<p class="assistant-calm"></p>`;
      body.querySelector("p").textContent = T("live.start_a_session_to_get_real");
      return;
    }
    // After Stop: short summary of the lesson + 1 idea for next time (from the numbers only)
    const signature = JSON.stringify(s);
    if (body.dataset.summary === signature) return;          // unchanged: do not redraw
    body.dataset.summary = signature;
    body.innerHTML = `
      <div class="assistant-main">
        <span class="ai-label ${s.source === "ai" ? "ai" : "standard"}"></span>
        <h3></h3>
        <p class="assistant-message"></p>
      </div>
      <div class="assistant-actions">
        <span class="assistant-label"></span>
        <p class="lesson-idea"></p>
      </div>`;
    body.querySelector(".ai-label").textContent = s.source === "ai" ? T("common.ai_summary") : T("alerts.lesson_summary");
    body.querySelector("h3").textContent = T("summary.how_the_lesson_went");
    body.querySelector(".assistant-label").textContent = T("summary.idea_for_the_next_lesson");
    body.querySelector(".assistant-message").textContent = s.summary;
    body.querySelector(".lesson-idea").textContent = s.idea;
    return;
  }
  delete body.dataset.summary;
  if (current.length === 0) {
    const waiting = data.stats.total === 0
      ? T("messages.waiting_for_faces_in_front_of")
      : T("messages.reading_the_class_emotions_the_first");
    body.innerHTML = `<p class="assistant-calm"><span class="pulse-dot"></span><span></span></p>`;
    body.querySelector("p span:last-child").textContent = waiting;
    return;
  }

  const main = current[0];
  const others = current.slice(1);
  body.innerHTML = `
    <div class="assistant-main">
      <span class="severity ${main.severity}"></span>
      <h3></h3>
      <p class="assistant-message"></p>
      <p class="assistant-why"></p>
    </div>
    <div class="assistant-actions">
      <span class="assistant-label"></span>
      <ol></ol>
    </div>
    ${others.length ? `<div class="assistant-also"><span class="assistant-label"></span><div></div></div>` : ""}`;
  // Text is added with textContent (safe, and easy to read)
  body.querySelector(".severity").textContent = SmartClassroom.SEVERITY_LABEL[main.severity];
  body.querySelector(".assistant-actions .assistant-label").textContent = T("live.what_you_can_do_now");
  if (others.length) body.querySelector(".assistant-also .assistant-label").textContent = T("live.also_noticed");
  body.querySelector("h3").textContent = main.title;
  body.querySelector(".assistant-message").textContent = main.message;
  body.querySelector(".assistant-why").textContent = T("common.why_text", { text: main.why });
  main.actions.forEach((action) => {
    const item = document.createElement("li");
    item.textContent = action;
    body.querySelector("ol").append(item);
  });
  others.forEach((insight) => {
    const chip = document.createElement("span");
    chip.className = `severity ${insight.severity}`;
    chip.textContent = insight.title;
    chip.title = `${insight.message} ${T("common.suggested_text", { text: insight.actions[0] })}`;
    body.querySelector(".assistant-also div").append(chip);
  });
}

function renderStudents(students) {
  const participating = students.filter((s) => s.participating).length;
  const total = students.length;
  $("students-count").textContent = T("common.n_of_total", { n: participating, total });
  $("participation-fill").style.width = total ? `${(100 * participating) / total}%` : "0";
  $("f-all").textContent = total;
  $("f-yes").textContent = participating;
  $("f-no").textContent = total - participating;

  const shown = students.filter((s) =>
    studentFilter === "all" || (studentFilter === "yes") === s.participating);

  const list = $("students-list");
  list.replaceChildren(...shown.map(studentRow));
  if (shown.length === 0) {
    const empty = document.createElement("li");
    empty.className = "students-empty";
    empty.textContent = total ? T("live.no_students_in_this_group") : T("live.no_students_detected_yet");
    list.append(empty);
  }
}

function studentRow(s) {
  const row = document.createElement("li");
  row.className = "student";
  row.innerHTML = `
    <span class="student-id ${s.level.toLowerCase()}"></span>
    <span class="student-text"><b></b><small></small></span>
    <span class="tag ${s.participating ? "yes" : "no"}"></span>`;
  row.querySelector(".student-id").textContent = s.id;
  row.querySelector("b").textContent = s.name;
  // With the head direction on: "Sad · reading/writing · medium · ..." or "emotion not readable · looking away · ..."
  // far face (Part 3): "Sad (far)" - emotion read, counts half in the class numbers
  const farTag = s.far && s.emotion ? ` (${T("live.too_small_for_emotion")})` : "";
  const emotion = s.too_small ? T("live.too_small_for_emotion")
    : s.emotion_readable === false ? T("live.emotion_not_readable")
    : emotionName(s.emotion) + (s.uncertain ? "?" : "") + farTag;     // side face: "Sad?" (uncertain)
  const head = s.head ? ` · ${T(`live.head_${s.head}`)}` : "";
  row.querySelector("small").textContent =
    `${emotion}${head} · ${levelName(s.level).toLowerCase()} · ${T("live.engaged_pct_of_session", { pct: s.engaged_pct })}`;
  row.querySelector(".tag").textContent = s.participating ? T("live.participating") : T("alerts.not_participating");
  return row;
}

function renderHistory(history) {
  // One stacked bar per minute: High (bottom), Medium, Low (top), with the count inside each part
  const chart = $("history-chart");
  const axis = $("history-axis");
  if (history.length === 0) {
    axis.innerHTML = "";
    chart.innerHTML = `<p class="chart-empty"></p>`;
    chart.querySelector("p").textContent = T("live.chart_fills_up");
    return;
  }
  // Y axis: 0 to a round maximum, in 3 equal steps (e.g. 0, 8, 16, 24)
  const biggest = Math.max(3, ...history.map((m) => m.high + m.medium + m.low));
  const axisMax = Math.ceil(biggest / 3) * 3;
  axis.innerHTML = [3, 2, 1, 0].map((i) => `<span>${(axisMax / 3) * i}</span>`).join("");

  chart.replaceChildren(...history.map((m, index) => {
    const total = m.high + m.medium + m.low;
    const minutesAgo = history.length - 1 - index;
    const label = minutesAgo === 0 ? T("common.now") : index === 0 ? T("live.n_min_ago", { n: minutesAgo }) : `${minutesAgo}`;
    const part = (level, count) => count ? `<span class="${level}" style="flex:${count}">${count}</span>` : "";
    const column = document.createElement("div");
    column.className = "history-column";
    column.title = `${m.minute}: ${T("common.high")} ${m.high}, ${T("common.medium")} ${m.medium}, ${T("common.low")} ${m.low}`;
    column.innerHTML = `
      <div class="history-space">
        <div class="history-bar" style="height:${(100 * total) / axisMax}%">
          ${part("low", m.low)}${part("medium", m.medium)}${part("high", m.high)}
        </div>
      </div>
      <span class="history-label"></span>`;
    column.querySelector(".history-label").textContent = label;
    return column;
  }));
}

function renderDonut(s) {
  // Each coloured ring piece is the same circle with a dashed outline:
  // dash length = its share, offset = where the previous pieces end.
  let start = 0;
  for (const level of ["high", "medium", "low"]) {
    const length = s.total ? (DONUT_LENGTH * s[level]) / s.total : 0;
    const part = $(`donut-${level}`);
    part.style.strokeDasharray = `${length} ${DONUT_LENGTH - length}`;
    part.style.strokeDashoffset = `${-start}`;
    start += length;
  }
  $("donut-total").textContent = s.total;
  $("donut-legend").innerHTML = ["high", "medium", "low"].map((level) => {
    const count = s[level];
    return `<li><i class="dot ${level}"></i>${T(`common.${level}`)}
            <b>${count}</b><span class="muted">${s.total ? percent((100 * count) / s.total) : "0%"}</span></li>`;
  }).join("");
}

function renderEmotions(counts) {
  // Vertical bars, most common emotion first, coloured by engagement level
  const biggest = Math.max(1, ...Object.values(counts));
  const sorted = [...EMOTIONS].sort((a, b) => counts[b] - counts[a]);
  $("emotion-chart").innerHTML = sorted.map((emotion) => `
    <div class="emotion-column">
      <div class="emotion-space">
        <b class="emotion-count">${counts[emotion]}</b>
        <span class="emotion-bar ${EMOTION_LEVEL[emotion].toLowerCase()}" style="height:${(100 * counts[emotion]) / biggest}%"></span>
      </div>
      <span class="emotion-name">${emotionName(emotion)}</span>
    </div>`).join("");
}


// ---------------- buttons ----------------

$("session-btn").addEventListener("click", async () => {
  if (latest && latest.running) {
    // "Stopping…" at once (the lesson summary is saved first, ~0.7 s)
    const stopped = await SmartClassroom.whileBusy($("session-btn"), "common.stopping",
                                                   () => post("/api/session/stop").catch(() => null));
    // Part 1 E: after Stop, the AI Teaching Assistant report of this lesson opens
    const answer = stopped && stopped.ok ? await stopped.json().catch(() => null) : null;
    if (answer && answer.report_url) { location.href = answer.report_url; return; }
    refresh();
    return;
  }
  // Start: first choose which of your classes you are teaching
  const response = await fetch("/api/classes", { cache: "no-store" });
  const classes = await response.json();
  const select = $("class-select");
  select.replaceChildren(...classes.map((c) => {
    const option = document.createElement("option");
    option.value = c.id;
    option.textContent = IS_ADMIN ? `${c.label} (${c.teacher})` : c.label;
    return option;
  }));
  $("class-none").hidden = classes.length > 0;
  $("class-start").disabled = classes.length === 0;
  $("class-error").hidden = true;
  captureAllowed = Object.fromEntries(classes.map((c) => [String(c.id), c.capture_allowed]));   // fresh every time
  showCaptureBox();
  $("class-dialog").showModal();
  // v1.4.0: is this user's own "Students were informed" still missing? Say it now, with a link to the switch
  const informed = await fetch("/api/students-informed", { cache: "no-store" }).then((r) => r.json()).catch(() => null);
  const missing = Boolean(informed && !informed.informed && !(latest && latest.demo));
  $("class-informed-hint").innerHTML = missing ? THtml("live.not_informed_yet", { link: "/settings#privacy" }) : "";
  $("class-informed-hint").hidden = !missing;
});

// Critical emotion capture: the box is active only for a class the head of department allowed
let captureAllowed = {};
function showCaptureBox() {
  if (!$("class-capture")) return;                    // main switch off: no box at all
  const allowed = Boolean(captureAllowed[$("class-select").value]);
  $("class-capture").disabled = !allowed;
  if (!allowed) $("class-capture").checked = false;
  $("class-capture-hint").hidden = allowed;           // "Capture is not allowed for this class."
}
$("class-select").addEventListener("change", showCaptureBox);

// .../live#start-lesson opens the Start window by itself (used for the report screenshots)
if (location.hash === "#start-lesson") {
  setTimeout(() => { if (!(latest && latest.running)) $("session-btn").click(); }, 1500);
}


$("class-form").addEventListener("submit", async (event) => {
  if (event.submitter && event.submitter.value === "cancel") return;     // Cancel just closes the window
  event.preventDefault();                                                 // stay open if the start is refused
  // "Starting…" at once; after the answer the camera box says "Waiting for the camera" until the first picture
  const response = await SmartClassroom.whileBusy($("class-start"), "common.starting", () =>
    post("/api/session/start", {
      class_id: Number($("class-select").value), activity: $("activity").value,
      // Critical emotion capture for THIS lesson (the box exists only while the admin switch is on)
      capture: Boolean($("class-capture") && $("class-capture").checked),
    }).catch(() => null));
  if (!response || !response.ok) {
    if (!response) {
      $("class-error").textContent = T("common.server_not_reachable");
      $("class-error").hidden = false;
      return;
    }
    // e.g. "Please inform the students first ..." (ethics check) - say why, keep the window open
    const answer = await response.json().catch(() => ({}));
    $("class-error").textContent = answer.message || T("live.lesson_could_not_be_started");
    $("class-error").hidden = false;
    return;
  }
  $("class-dialog").close();
  refresh();
});

// ---------------- activity + presenting ----------------

$("activity").addEventListener("change", () => post("/api/activity", { activity: $("activity").value }).then(refresh));

let presenting = false;           // per-laptop choice (kept in this browser only)
try { presenting = localStorage.getItem("presenting") === "1"; } catch (error) { /* storage blocked */ }

function setPresenting(on) {
  presenting = on;
  try { localStorage.setItem("presenting", on ? "1" : "0"); } catch (error) { /* storage blocked */ }
  document.body.classList.toggle("presenting", on);
  const button = $("presenting-btn");
  if (button) {
    button.setAttribute("aria-pressed", String(on));
    button.textContent = on ? T("live.presenting_on") : T("live.presenting");
  }
  $("presenting-panel").hidden = !on;
  if (latest) render(latest);
}

function renderPresenting(data) {
  if (!presenting) return;
  $("presenting-status").textContent = data.running
    ? `${T("live.monitoring_is_running")} · ${data.class_name} · ${T("common.since_time", { time: data.session_start })}`
    : T("messages.session_stopped");
  const message = freshCoachMessage(data);
  const top = data.suggestions && data.active_alert && data.suggestions.alert_number === data.active_alert.number
    ? data.suggestions.items[0] : null;
  $("presenting-tip").textContent = message ? message.action : top ? top.action : T("live.no_tip_right_now_keep_teaching");
}

if ($("presenting-btn")) $("presenting-btn").addEventListener("click", () => setPresenting(!presenting));
setPresenting(presenting && $("presenting-btn") !== null);

$("camera-retry").addEventListener("click", async () => {
  $("camera-error").textContent = T("live.trying_again");
  await post("/api/camera/source", { retry: true });
  refresh();
});

// "Use demo mode" exists only when demo is switched on in config.py (DEMO_MODE)
if ($("camera-demo")) $("camera-demo").addEventListener("click", async () => {
  $("camera-error").textContent = T("live.switching_to_demo");
  await post("/api/camera/source", { source: "demo" });
  location.reload();                     // the page shows the DEMO label
});

$("labels-btn").addEventListener("click", async () => {
  const show = !(latest && latest.settings.show_labels);
  await post("/api/labels", { show });
  refresh();
});

// Full screen camera view: the button (or Esc) opens / closes it; the live numbers stay on top (#fs-stats)
function toggleFullscreen() {
  const box = $("camera-box");
  if (document.fullscreenElement) document.exitFullscreen();
  else if (box.requestFullscreen) box.requestFullscreen();
}
$("fullscreen-btn").addEventListener("click", toggleFullscreen);
$("fs-exit").addEventListener("click", toggleFullscreen);
document.addEventListener("fullscreenchange", () => {
  $("fullscreen-btn").textContent = document.fullscreenElement ? T("live.exit_full_screen") : T("live.full_screen");
});

if ($("notify-btn")) {                                   // in the assistant panel (only when it is shown)
  $("notify-btn").addEventListener("click", async () => {
    $("notify-btn").title = await SmartClassroom.enableDesktopNotifications();
    $("notify-btn").classList.toggle("on", "Notification" in window && Notification.permission === "granted");
  });
  if ("Notification" in window && Notification.permission === "granted") $("notify-btn").classList.add("on");
}

$("alert-dismiss").addEventListener("click", () => {
  if (latest && latest.active_alert) dismissedAlert = latest.active_alert.number;
  if (shownCoach) dismissedCoach = shownCoach.time;
  $("alert-banner").hidden = true;
});

// ---------------- Part 1 B: instant feedback banner ----------------

const INSTANT_SHOW_SECONDS = 120;     // an instant banner stays for 2 minutes (= its cooldown)
let dismissedInstant = null;          // time of the instant banner the teacher closed

function renderInstant(data) {
  const instant = data.instant;
  const latestInstant = instant && instant.enabled && data.running ? instant.latest : null;
  const show = latestInstant && !instant.muted && latestInstant.time !== dismissedInstant
    && Date.now() / 1000 - latestInstant.time < INSTANT_SHOW_SECONDS;
  $("instant-banner").hidden = !show;
  $("instant-muted").hidden = !(instant && instant.muted && data.running);
  if (!show) return;
  $("instant-banner").classList.toggle("capture", latestInstant.kind === "capture");
  $("instant-time").textContent = latestInstant.clock;
  $("instant-message").textContent = latestInstant.message;
  $("instant-tip").textContent = T("instant.tip_text", { tip: latestInstant.tip });
}

$("instant-dismiss").addEventListener("click", () => {
  if (latest && latest.instant && latest.instant.latest) dismissedInstant = latest.instant.latest.time;
  $("instant-banner").hidden = true;
});
$("instant-mute").addEventListener("click", async () => { await post("/api/instant/mute", { muted: true }); refresh(); });
$("instant-unmute").addEventListener("click", async () => { await post("/api/instant/mute", { muted: false }); refresh(); });


// ---------------- Part 2: capture status panel ----------------

function renderCapturePanel(panel) {
  const box = $("capture-panel");
  if (!box) return;
  box.hidden = !panel || panel.gate_off === "demo";
  if (box.hidden) return;
  const state = $("capture-panel-state");
  state.className = `pill ${panel.on ? "high" : "low"}`;
  // 2026-11-24: "ON" only when the capture loop really runs; otherwise the reason (never a silent ON)
  state.textContent = panel.on ? T("capstatus.on")
    : panel.gate_off ? T("capstatus.off_gate", { gate: T(`capstatus.gate_${panel.gate_off}`) })
    : panel.paused ? T("capstatus.paused")
    : panel.error ? T("capstatus.error_state")
    : panel.limit_reached ? T("capstatus.limit_state")
    : panel.running ? T("capstatus.off") : T("capstatus.starts_with_lesson");
  // a small error line with the real reason (also printed in the black dashboard window)
  const error = $("capture-panel-error");
  if (error) {
    error.hidden = !panel.error;
    error.textContent = panel.error ? T("capstatus.error_line", { reason: panel.error }) : "";
  }
  $("capture-panel-count").textContent = panel.running
    ? T("capstatus.count_line", { n: panel.count }) + (panel.last_time ? ` · ${T("capstatus.last_at", { time: panel.last_time })}` : "")
    : "";
  const why = panel.why;
  $("capture-panel-why").textContent = why
    ? T("capstatus.why_line", { time: why.clock, emotion: emotionName(why.emotion),
                                reason: T(`capstatus.reason_${why.reason}`, { value: why.value === null ? "" : why.value.toFixed(2) }) })
    : (panel.on ? T("capstatus.nothing_yet") : "");
}


// ---------------- Part 1 C: the stronger F9 answer ----------------

const F9_SHOW_SECONDS = 300;          // the F9 answer stays for 5 minutes (or until closed)
let closedF9 = null;

function renderF9(data) {
  const coach = data.coach;
  const answer = coach && coach.enabled && data.running
    ? coach.recent.find((m) => m.kind === "on_demand" && m.details) : null;
  const show = answer && answer.time !== closedF9 && Date.now() / 1000 - answer.time < F9_SHOW_SECONDS;
  const panel = $("f9-panel");
  panel.hidden = !show;
  if (!show || panel.dataset.time === String(answer.time)) return;   // unchanged: do not redraw
  panel.dataset.time = answer.time;
  const d = answer.details;
  $("f9-time").textContent = answer.clock;
  const level = $("f9-level");
  level.className = `f9-level ${answer.level || ""}`;
  level.textContent = answer.level ? T(COACH_LEVEL[answer.level]) : T("common.status");
  $("f9-too-little").hidden = !d.too_little;
  $("f9-too-little").textContent = d.too_little ? d.too_little_text : "";
  $("f9-body").hidden = d.too_little;
  $("f9-reliability").textContent = d.reliability;
  // Job 6: learning states (estimated class %), when the head direction is known
  const states = d.states;
  $("f9-states").hidden = !states;
  if (states) {
    $("f9-states").textContent = T("aicoach.states_line", { d: Math.round(states.distracted),
                                                           b: Math.round(states.bored), c: Math.round(states.confused) });
  }
  if (d.too_little) return;
  // Emotion mix of the last minute (estimated), biggest first, coloured by engagement level
  $("f9-mix").replaceChildren(...d.mix.map((row) => {
    const bar = document.createElement("div");
    bar.className = "ta-bar";
    bar.innerHTML = `<span class="ta-bar-name"></span><span class="ta-bar-track"><span class="ta-bar-fill"></span></span>
                     <span class="ta-bar-value"></span>`;
    bar.querySelector(".ta-bar-name").textContent = emotionName(row.emotion);
    const fill = bar.querySelector(".ta-bar-fill");
    fill.classList.add((EMOTION_LEVEL[row.emotion] || "Medium").toLowerCase());
    fill.style.width = `${row.pct}%`;
    bar.querySelector(".ta-bar-value").textContent = `${Math.round(row.pct)}%`;
    return bar;
  }));
  $("f9-change").textContent = d.change_text;
  $("f9-meaning").textContent = d.meaning;
  $("f9-main").textContent = d.main_tip;
  $("f9-extra").replaceChildren(...d.extra_tips.map((tip) => {
    const item = document.createElement("li");
    item.textContent = tip;
    return item;
  }));
}

$("f9-close").addEventListener("click", () => {
  closedF9 = Number($("f9-panel").dataset.time);
  $("f9-panel").hidden = true;
});


// ---------------- Teaching mode: Coach buttons ----------------

async function coachAction(action, body) {
  const response = await post(`/api/coach/${action}`, body);
  const answer = await response.json().catch(() => ({}));
  // e.g. "Start a session first." - shown as a pop-up, so a click never seems to do nothing
  if (!response.ok && answer.message) {
    SmartClassroom.showToast({ severity: "info", title: T("messages.teaching_mode"), actions: [answer.message] });
  }
  refresh();
  return answer;
}

// A new Coach message (or F9, handled in common.js on every page): redraw now
document.addEventListener("coach-update", () => refresh());

$("coach-try").addEventListener("click", () => shownCoach && coachAction("tried", { tip_id: shownCoach.tip_id }));
$("coach-another").addEventListener("click", () => coachAction("another"));
$("coach-quiet").addEventListener("click", () => coachAction("quiet"));
if ($("aic-ask")) {                                      // Job 3: "Ask now" on the AI Coach panel = F9
  $("aic-ask").addEventListener("click", async () => {
    await coachAction("panel");                          // the panel is rebuilt at once ...
    coachAction("ask");                                  // ... and the full F9 answer opens
  });
}
if ($("assistant")) {                                    // F9 / Break taken live in the assistant panel
  $("coach-ask").addEventListener("click", () => coachAction("ask"));
  $("coach-break").addEventListener("click", async () => {
    const answer = await coachAction("break");
    if (answer.message) $("coach-break").title = answer.message;
  });
  $("coach-strip").addEventListener("click", (event) => {
    if (event.target.id === "coach-resume") coachAction("resume");
  });
}

function renderCoachStrip(data) {
  // One line in the assistant panel: break timer, quiet state and the last Coach message
  if (!$("assistant")) return;
  const coach = data.coach;
  const strip = $("coach-strip");
  strip.hidden = !(coach && coach.enabled && data.running);
  // F9 / Break taken stay clickable: without a lesson the server answers "Start a session first." (pop-up)
  if (strip.hidden) return;
  // (the latest tip itself is shown in the banner above - not repeated here)
  const parts = [`${T("messages.teaching_mode")} · ${T("messages.n_min_since_the_last_break", { n: coach.minutes_without_break })}`];
  const signature = parts.join(" · ") + coach.quiet_minutes_left;
  if (strip.dataset.signature === signature) return;
  strip.dataset.signature = signature;
  strip.textContent = parts.join(" · ");
  if (coach.quiet_minutes_left) {
    strip.append(` · ${T("messages.quiet_n_min_left", { n: coach.quiet_minutes_left })} `);
    const resume = document.createElement("button");
    resume.type = "button";
    resume.id = "coach-resume";
    resume.className = "btn btn-small btn-light";
    resume.textContent = T("messages.resume");
    strip.append(resume);
  }
}

function setFilter(filter) {
  studentFilter = filter;
  document.querySelectorAll(".filter").forEach((b) => b.classList.toggle("active", b.dataset.filter === filter));
  if (latest) renderStudents(latest.students);
}

document.querySelectorAll(".filter").forEach((button) => {
  button.addEventListener("click", () => setFilter(button.dataset.filter));
});
$("reset-filters").addEventListener("click", () => setFilter("all"));

// If the stream breaks (e.g. server restarted), try again on the next refresh
$("camera-img").addEventListener("error", () => { streaming = false; });

refresh();
let refreshTimer = setInterval(refresh, 1000);

// Speed (Part 3): leaving Live Monitor closes the video stream and stops the 1-second timer AT ONCE, so the
// next page gets the connection and the server thread straight away (never a blank page).
function closeStream() {
  const image = $("camera-img");
  if (image.getAttribute("src")) {
    image.removeAttribute("src");                 // the browser closes the /video_feed connection
    image.src = "data:,";                         // (some browsers only stop loading on a new address)
    image.removeAttribute("src");
  }
  streaming = false;
}
window.addEventListener("pagehide", () => {
  clearInterval(refreshTimer);
  refreshTimer = null;
  closeStream();
});
// Back button (page restored from the browser's memory): start again
window.addEventListener("pageshow", (event) => {
  if (event.persisted && !refreshTimer) { refresh(); refreshTimer = setInterval(refresh, 1000); }
});
// Tab hidden (e.g. the teacher shows slides): no video needed - the numbers, alerts and Coach keep updating.
// Back on the tab: the next refresh opens the stream again.
document.addEventListener("visibilitychange", () => {
  if (document.hidden) closeStream();
  else refresh();
});

// ---------------- "Share class with admin": the teacher decides when the head of department may watch ----------------
// The button shows only while a lesson runs. On = the head of department sees this lesson in Live class (view only).
const shareButton = document.getElementById("share-btn");
function renderShare(data) {
  if (!shareButton) return;
  const lesson = data.running && data.lesson && data.lesson.may_control;
  shareButton.hidden = !lesson;
  const on = Boolean(lesson && data.shared);
  shareButton.setAttribute("aria-pressed", String(on));
  shareButton.classList.toggle("btn-light", !on);
  document.getElementById("share-label").textContent = on ? shareButton.dataset.on : shareButton.dataset.off;
  shareButton.title = on ? shareButton.dataset.titleOn : shareButton.dataset.titleOff;
}
if (shareButton) {
  shareButton.addEventListener("click", async () => {
    const on = shareButton.getAttribute("aria-pressed") !== "true";
    await post("/api/share", { on });
    refresh();
  });
}

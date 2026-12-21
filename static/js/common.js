// ============================================================
// SMART CLASSROOM - shared by all dashboard pages
//   - orange number in the sidebar (active alerts)
//   - short warning sound when a NEW alert starts (if switched on in Settings)
//   - notifications for new advice of the AI teaching assistant:
//     a pop-up inside the dashboard + a Windows desktop notification (if allowed)
// ============================================================

// ---------------- languages (texts from web/i18n.py, in window.I18N) ----------------
// T("common.n_of_total", { n: 17, total: 24 })  -> "17 of 24" / "17 لە 24" / "17 daripada 24"
// Plain text (use with textContent). THtml() keeps {b}..{/b} as bold for innerHTML.
// A key without a text shows its English words (never an empty label).

function i18nText(key, values) {
  const texts = (window.I18N && window.I18N.texts) || {};
  let text = texts[key];
  if (text === undefined) text = values.default || key.split(".").pop().replace(/_/g, " ");
  return text;
}

function i18nFill(text, values, makeSafe) {
  return text.replace(/\{([a-z_]+)\}/g, (whole, name) => {
    if (!(name in values)) return whole;
    const value = String(values[name]);
    return makeSafe ? value.replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`) : value;
  });
}

// {b}..{/b} is bold; {b} alone is a value (e.g. "{a}% → {b}%")
const markerPattern = (text, kinds) => new RegExp(`\\{\\/?(${text.includes("{/b}") ? "b|" : ""}${kinds})\\}`, "g");

function T(key, values = {}) {
  const text = i18nText(key, values);
  return i18nFill(text.replace(markerPattern(text, "link|code"), ""), values, false);
}

function THtml(key, values = {}) {
  const text = i18nText(key, values);
  const safe = text.replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
  const tags = { "{b}": "<b>", "{/b}": "</b>", "{code}": "<code>", "{/code}": "</code>", "{/link}": "</a>" };
  let html = safe.replace(markerPattern(text, "code"), (m) => tags[m]).replace(/\{\/link\}/g, "</a>");
  html = html.replace("{link}", `<a href="${values.link || "#"}">`);
  return i18nFill(html, values, true);
}

const SmartClassroom = (() => {
  let audioContext = null;
  const SEVERITY_LABEL = { warning: T("advice.needs_attention"), attention: T("messages.watch"), info: T("advice.info"),
                           positive: T("advice.going_well") };
  const LEVEL_NAME = { Good: T("messages.good"), Watch: T("messages.watch"), Act: T("messages.act") };
  const BRAND = T("common.smart_classroom_monitor");

  // Two short tones made by the browser itself - no sound file needed
  function playAlertSound() {
    try {
      audioContext = audioContext || new (window.AudioContext || window.webkitAudioContext)();
      [0, 0.25].forEach((delay, index) => {
        const tone = audioContext.createOscillator();
        const volume = audioContext.createGain();
        tone.frequency.value = index === 0 ? 880 : 660;
        volume.gain.setValueAtTime(0.15, audioContext.currentTime + delay);
        volume.gain.exponentialRampToValueAtTime(0.001, audioContext.currentTime + delay + 0.2);
        tone.connect(volume).connect(audioContext.destination);
        tone.start(audioContext.currentTime + delay);
        tone.stop(audioContext.currentTime + delay + 0.2);
      });
    } catch (error) { /* sound is optional */ }
  }

  function remembered(key) {
    try { return JSON.parse(sessionStorage.getItem(key) || "[]"); } catch (error) { return []; }
  }

  function remember(key, values) {
    try { sessionStorage.setItem(key, JSON.stringify(values.slice(-50))); } catch (error) {}
  }

  // One soft, low tone for Teaching-mode Coach messages (quieter than the alert sound)
  function playSoftSound() {
    try {
      audioContext = audioContext || new (window.AudioContext || window.webkitAudioContext)();
      const tone = audioContext.createOscillator();
      const volume = audioContext.createGain();
      tone.type = "sine";
      tone.frequency.value = 523;
      volume.gain.setValueAtTime(0.0001, audioContext.currentTime);
      volume.gain.exponentialRampToValueAtTime(0.08, audioContext.currentTime + 0.05);
      volume.gain.exponentialRampToValueAtTime(0.0001, audioContext.currentTime + 0.6);
      tone.connect(volume).connect(audioContext.destination);
      tone.start();
      tone.stop(audioContext.currentTime + 0.6);
    } catch (error) { /* sound is optional */ }
  }

  // Call this with the active alert (or null) every time new data arrives
  function updateAlerts(activeAlert, soundOn) {
    // The sidebar badge
    document.querySelectorAll("#alert-badge").forEach((badge) => {
      badge.textContent = activeAlert ? 1 : 0;
      badge.hidden = !activeAlert;
    });
    if (!activeAlert) return;
    if (COACH_ENABLED) return;        // Teaching mode: the Coach decides about sound (max 1 every 3 min)

    // Play the sound only once per alert, even when the teacher changes page
    const key = `${activeAlert.number}-${activeAlert.started}`;
    const played = remembered("alertSoundPlayed");
    if (played.includes(key)) return;
    remember("alertSoundPlayed", [...played, key]);
    if (soundOn) playAlertSound();
  }

  // ---------------- AI teaching assistant notifications ----------------

  function toastArea() {
    let area = document.getElementById("toast-area");
    if (!area) {
      area = document.createElement("div");
      area.id = "toast-area";
      area.className = "toast-area";
      area.setAttribute("aria-live", "polite");
      document.body.append(area);
    }
    return area;
  }

  function showToast(insight) {
    const toast = document.createElement("div");
    toast.className = `toast ${insight.severity}`;
    toast.innerHTML = `
      <div class="toast-head">
        <span class="toast-tag"></span>
        <button class="toast-close" type="button">×</button>
      </div>
      <b class="toast-title"></b>
      <p class="toast-text"></p>`;
    // insight.text: a plain notice (e.g. "Head of Department is viewing"), not advice of the assistant
    toast.querySelector(".toast-tag").textContent = insight.text ? SEVERITY_LABEL[insight.severity] || ""
      : `${T("common.ai_assistant")} · ${SEVERITY_LABEL[insight.severity] || ""}`;
    toast.querySelector(".toast-close").setAttribute("aria-label", T("common.close"));
    toast.querySelector(".toast-title").textContent = insight.title;
    toast.querySelector(".toast-text").textContent = insight.text || T("common.suggested_text", { text: insight.actions[0] });
    toast.querySelector(".toast-close").addEventListener("click", () => toast.remove());
    toastArea().prepend(toast);
    setTimeout(() => toast.remove(), 15000);
  }

  function showDesktopNotification(insight) {
    if (!("Notification" in window) || Notification.permission !== "granted") return;
    try {
      new Notification(`${BRAND} · ${insight.title}`, {
        body: `${insight.message}\n${T("common.suggested_text", { text: insight.actions[0] })}`,
        tag: insight.id,
      });
    } catch (error) { /* some browsers only allow this from a service worker */ }
  }

  // Call with the newest insights (newest first). Notifies only about ones not seen before.
  function notifyInsights(recent, soundOn) {
    const seen = remembered("insightsSeen");
    const firstCall = !sessionStorage.getItem("insightsSeen");
    const now = Date.now() / 1000;
    const fresh = recent.filter((insight) => !seen.includes(insight.id));
    remember("insightsSeen", [...seen, ...fresh.map((insight) => insight.id)]);
    // Teaching mode: pop-ups and Windows notifications come only from the Coach (same rules everywhere);
    // the assistant's advice is still shown in its panel and on the Alerts page
    if (COACH_ENABLED || !AI_ASSISTANT) return;       // no assistant pop-ups when it is switched off
    fresh.reverse().forEach((insight) => {
      // When a page is opened, do not pop up advice that is already more than a minute old
      if (firstCall && now - insight.time > 60) return;
      showToast(insight);
      // Windows notification for real situations; the regular "current mood" update stays in the dashboard
      if (insight.severity !== "positive" && insight.key !== "steady") showDesktopNotification(insight);
      if (soundOn && insight.severity === "warning") playAlertSound();
    });
  }

  async function enableDesktopNotifications() {
    if (!("Notification" in window)) return T("live.notifications_not_supported");
    const answer = await Notification.requestPermission();
    return answer === "granted" ? T("live.notifications_on") : T("live.notifications_not_allowed");
  }

  // ---------------- Teaching mode: the Coach on every page ----------------

  const LEVEL_STYLE = { Act: "warning", Watch: "attention", Good: "positive" };
  let discreet = true;            // Settings "Discreet messages" (updated by pollCoach)
  const onLivePage = () => document.getElementById("alert-banner") !== null;    // the banner shows it there

  function showCoachToast(message) {
    const toast = document.createElement("div");
    toast.className = `toast coach-toast ${LEVEL_STYLE[message.level] || "info"}`;
    toast.innerHTML = `
      <div class="toast-head">
        <span class="toast-tag"></span>
        <button class="toast-close" type="button">×</button>
      </div>
      <b class="toast-title"></b>
      <p class="coach-action"></p>
      <p class="toast-text"></p>
      <a class="toast-link" href="/alerts#what-can-i-do"></a>`;
    toast.querySelector(".toast-link").textContent = T("live.details");
    toast.querySelector(".toast-close").setAttribute("aria-label", T("common.close"));
    // Discreet: only the tip (no %, no level) - the screen may be seen by students
    toast.querySelector(".toast-tag").textContent = discreet ? `${T("messages.teaching_mode")} · ${T("common.suggestion")}`
      : `${T("messages.teaching_mode")} · ${LEVEL_NAME[message.level] || T("common.status")}`;
    toast.querySelector(".toast-title").textContent = discreet ? "" : message.headline;
    toast.querySelector(".coach-action").textContent = message.action;
    toast.querySelector(".toast-text").textContent = discreet ? ""
      : [message.why ? T("common.why_text", { text: message.why }) : "", reasonText(message.explain)]
        .filter(Boolean).join(" ");
    toast.querySelector(".toast-close").addEventListener("click", () => toast.remove());
    toastArea().prepend(toast);
    setTimeout(() => toast.remove(), 30000);
  }

  function showCoachNotification(message) {
    if (!("Notification" in window) || Notification.permission !== "granted") return;
    try {
      new Notification(discreet ? `${BRAND} · ${T("common.suggestion")}`
                                : `${BRAND} · ${LEVEL_NAME[message.level] || ""} · ${message.headline}`, {
        body: T("common.try_text", { text: message.action }),
        tag: `coach-${message.time}`,
      });
    } catch (error) { /* some browsers only allow this from a service worker */ }
  }

  // New Coach messages: pop-up (when the banner is not on screen), Windows notification
  // (when the dashboard is not in front, e.g. during slides) and the soft sound - each only once
  function notifyCoach(status) {
    if (!COACH_ENABLED) return;
    const coach = status.coach;
    discreet = status.discreet !== false;
    if (!coach || !coach.enabled || !status.running) return;
    const seen = remembered("coachSeen");
    const fresh = coach.recent.filter((m) => !seen.includes(m.time));
    remember("coachSeen", [...seen, ...fresh.map((m) => m.time)]);
    const now = Date.now() / 1000;
    fresh.reverse().forEach((message) => {
      if (now - message.time > 60) return;                          // old message: do not pop up
      const asked = message.kind === "on_demand" || message.kind === "another";
      if (!onLivePage() || (document.hidden && !asked)) showCoachToast(message);
      if (!asked && message.level !== "Good" && (document.hidden || !onLivePage())) showCoachNotification(message);
      if (message.sound && status.sound) playSoftSound();            // the Coach already limits sound
    });
    if (fresh.length) document.dispatchEvent(new CustomEvent("coach-update"));
  }

  async function pollCoach() {
    try {
      const response = await fetch("/api/coach/status", { cache: "no-store" });
      if (response.ok) notifyCoach(await response.json());
    } catch (error) { /* try again next time */ }
  }

  // F9 on every page: the latest status + one suggestion
  async function askCoach() {
    try {
      const response = await fetch("/api/coach/ask", {
        method: "POST", headers: { "Content-Type": "application/json", "X-Requested-With": "fetch" }, body: "{}",
      });
      const answer = await response.json();
      if (!response.ok) {
        showToast({ severity: "info", title: T("messages.teaching_mode"), actions: [answer.message || T("common.not_available_now")] });
        return;
      }
      remember("coachSeen", [...remembered("coachSeen"), answer.message.time]);
      if (!onLivePage()) showCoachToast(answer.message);
      document.dispatchEvent(new CustomEvent("coach-update"));     // the Live Monitor redraws at once
    } catch (error) { /* server not reachable */ }
  }

  if (document.getElementById("alert-badge")) {                     // signed-in pages only
    if (COACH_ENABLED) {
      document.addEventListener("keydown", (event) => {
        if (event.key === "F9") { event.preventDefault(); askCoach(); }
      });
    }
    pollCoach();                                                    // Coach pop-ups
    let coachTimer = setInterval(pollCoach, 2000);
    // Speed (Part 3): leaving the page stops the timer at once; Back button (page from memory) starts it again
    window.addEventListener("pagehide", () => { clearInterval(coachTimer); coachTimer = null; });
    window.addEventListener("pageshow", (event) => {
      if (event.persisted && !coachTimer) { pollCoach(); coachTimer = setInterval(pollCoach, 2000); }
    });
  }

  // Critical emotion capture (Alerts page + weekly report): the lecturer's review numbers - numbers only.
  // box = the element, stats = {overall: {...}, per_emotion: {...}} from the server (null = feature off)
  function renderCaptureBox(box, stats) {
    if (!box) return;
    box.hidden = !stats;
    if (!stats) return;
    const o = stats.overall;
    box.querySelector(".capture-box-counts").textContent = T("capture.counts_line", {
      captured: o.captured, reviewed: o.reviewed, accepted: o.accepted, rejected: o.rejected, not_reviewed: o.not_reviewed,
    });
    box.querySelector(".capture-box-precision").textContent = o.precision === null
      ? `${T("capture.lecturer_confirmed_precision")}: –`                 // nothing reviewed yet (no "–%")
      : `${T("capture.precision_overall", { n: o.precision })} · ${T("capture.false_capture_rate", { n: o.false_rate })}`;
    box.querySelector(".capture-box-emotions").textContent = Object.entries(stats.per_emotion)
      .map(([emotion, n]) => `${T(`common.${emotion}`)} ${n.precision === null ? "–" : `${n.precision}%`}`)
      .join(" · ");
  }

  // The privacy mode badge (sidebar + phone top bar), e.g. after Pause / Resume or Start / Stop:
  // modeKey = the full mode text (tooltip), badgeKey = the short one-line text
  function setModeBadge(modeKey, badgeKey) {
    if (!modeKey || !badgeKey) return;
    const on = modeKey === "privacy.mode_critical_on";
    const camera = on || modeKey === "privacy.mode_available";
    document.querySelectorAll("[data-mode-badge]").forEach((badge) => {
      badge.querySelector(".mode-text").textContent = T(badgeKey);
      badge.title = T(modeKey);
      badge.querySelector(".mode-icon-standard").hidden = camera;
      badge.querySelector(".mode-icon-camera").hidden = !camera;
      badge.classList.toggle("mode-on", on);
    });
  }

  // ---------------- Explainable alerts (upgrade Step B, core/explain.py) ----------------
  // The server sends only numbers; the sentence is written here in the teacher's language:
  // "Why low: 58% looking away · 30% sad · sad rising". Same rules as core/explain.reason_parts.
  const EXPLAIN_MIN_PCT = 20;
  const feeling = (emotion) => T(`common.${emotion}`).toLowerCase();

  function reasonText(e) {
    if (!e) return "";
    const parts = [];
    if (e.head && e.head.side >= EXPLAIN_MIN_PCT) parts.push(T("explain.looking_away", { pct: Math.round(e.head.side) }));
    if (e.top_emotion) parts.push(T("explain.emotion_pct", { pct: Math.round(e.top_emotion_pct), em: feeling(e.top_emotion) }));
    if (e.rising) parts.push(T("explain.rising", { em: feeling(e.rising) }));
    if ((e.not_readable_pct || 0) >= EXPLAIN_MIN_PCT) {
      parts.push(T("explain.not_readable", { pct: Math.round(e.not_readable_pct) }));
    }
    if (!parts.length) parts.push(T("explain.low_share", { pct: Math.round(e.low_pct) }));
    return T("explain.why_low", { text: parts.slice(0, 3).join(" · ") });
  }

  // The "Why?" breakdown on the Alerts page: emotion / head direction / eyes
  function reasonBreakdown(e) {
    const emotions = Object.entries(e.emotions || {}).sort((a, b) => b[1] - a[1])
      .map(([emotion, pct]) => T("explain.emotion_pct", { pct: Math.round(pct), em: feeling(emotion) }));
    if (e.rising) emotions.push(T("explain.rising_points", { em: feeling(e.rising), points: Math.round(e.rising_points) }));
    const head = e.head ? T("explain.head_pcts", { facing: Math.round(e.head.facing), down: Math.round(e.head.down),
                                                   side: Math.round(e.head.side) }) : T("explain.not_measured");
    const rows = [
      [T("explain.emotion_row"), emotions.length ? emotions.join(" · ") : T("explain.no_low_emotion")],
      [T("explain.head_row"), head],
      [T("explain.eyes_row"), T("explain.not_measured")],
    ];
    // Two face sizes: faces under MIN_FACE_SIZE_EMOTION were counted with the head direction only
    if (e.too_small_pct) rows.push([T("explain.size_row"), T("explain.too_small_pct", { pct: Math.round(e.too_small_pct) })]);
    // Part 3: far faces (20-35 px) - emotion read, counted with half weight
    if (e.far_pct) rows.push([T("explain.size_row"), T("explain.far_pct", { pct: Math.round(e.far_pct) })]);
    // Step H: faces too dark or blurry - their emotion was skipped (the head still counted)
    if (e.low_quality_pct) rows.push([T("explain.quality_row"), T("explain.low_quality_pct", { pct: Math.round(e.low_quality_pct) })]);
    return rows;
  }

  // Speed (Part 3): a button shows at once that it is working ("Starting…") and cannot be clicked twice;
  // afterwards it is ALWAYS given back (also when the server cannot be reached) - the page never freezes.
  async function whileBusy(button, textKey, work) {
    if (!button) return work();
    const before = button.innerHTML;
    button.disabled = true;
    button.setAttribute("aria-busy", "true");
    button.textContent = T(textKey);
    try {
      return await work();
    } finally {
      button.disabled = false;
      button.removeAttribute("aria-busy");
      button.innerHTML = before;
    }
  }

  return { updateAlerts, playAlertSound, playSoftSound, showToast, showCoachToast, notifyInsights,
           enableDesktopNotifications, renderCaptureBox, setModeBadge, SEVERITY_LABEL, reasonText, reasonBreakdown,
           whileBusy };
})();

// ---------------- v1.3.1: phone "Menu" button (the sidebar folds into it below 860 px, css/phone.css) ----------------
(function () {
  const button = document.getElementById("menu-btn");
  const sidebar = button && button.closest(".sidebar");
  if (!sidebar) return;
  const set = (open) => {
    sidebar.classList.toggle("menu-open", open);
    button.setAttribute("aria-expanded", open ? "true" : "false");
  };
  button.addEventListener("click", () => set(!sidebar.classList.contains("menu-open")));
  document.addEventListener("keydown", (event) => { if (event.key === "Escape") set(false); });
})();

// ============================================================
// SMART CLASSROOM - Settings & Help page
// Save changes -> /api/settings (saved in SQLite, applied to the
// running system at once). Also: test camera, change password.
// ============================================================

const $ = (id) => document.getElementById(id);

async function post(url, body) {
  // The X-Requested-With header proves the request comes from our own page (see app.py)
  const response = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Requested-With": "fetch" },
    body: JSON.stringify(body),
  });
  if (response.status === 401) { location.href = "/login"; return null; }
  return response.json();
}

function showMessage(element, ok, text) {
  element.className = `message ${ok ? "ok" : "error"}`;
  element.textContent = text;
  element.hidden = false;
}

function markUnsaved() { $("unsaved-note").hidden = false; }


// ---------------- tabs: General · Teaching mode · Camera · Privacy & data · Help ----------------
// One tab is shown at a time. The last open tab is remembered in this browser (localStorage, only the tab name).
// A link like /settings#privacy or /settings#capture-classes opens the tab that holds that part.

const TAB_KEY = "settings_tab";
const tabButtons = [...document.querySelectorAll("[data-tab]")];

function showTab(name, remember = true) {
  tabButtons.forEach((button) => {
    const on = button.dataset.tab === name;
    button.classList.toggle("active", on);
    button.setAttribute("aria-selected", on ? "true" : "false");
    button.tabIndex = on ? 0 : -1;
  });
  document.querySelectorAll("[data-tab-panel]").forEach((panel) => { panel.hidden = panel.dataset.tabPanel !== name; });
  document.querySelectorAll("[data-tab-extra]").forEach((part) => { part.hidden = part.dataset.tabExtra !== name; });
  $("save-bar").hidden = name === "help";                  // Help has its own "Send feedback" button
  if (remember) { try { localStorage.setItem(TAB_KEY, name); } catch (error) { /* storage blocked: fine */ } }
}

function firstTab() {
  // 1. the part named in the link (#privacy, #ethics, #capture-classes, #phone, #details ...)
  const target = location.hash.length > 1 ? document.getElementById(location.hash.slice(1)) : null;
  const holder = target && target.closest("[data-tab-panel], [data-tab-extra]");
  if (holder) return holder.dataset.tabPanel || holder.dataset.tabExtra;
  if (location.hash === "#details") return "general";      // weekly report details (settings_reports.js)
  // 2. the tab that was open last time, 3. General
  let saved = null;
  try { saved = localStorage.getItem(TAB_KEY); } catch (error) { /* storage blocked */ }
  return tabButtons.some((button) => button.dataset.tab === saved) ? saved : "general";
}

tabButtons.forEach((button, index) => {
  button.addEventListener("click", () => showTab(button.dataset.tab));
  // Arrow keys move between the tabs (in Kurdish, right-to-left, the arrows are swapped)
  button.addEventListener("keydown", (event) => {
    const step = { ArrowRight: 1, ArrowLeft: -1 }[event.key];
    if (!step) return;
    const rtl = document.documentElement.dir === "rtl";
    const next = tabButtons[(index + (rtl ? -step : step) + tabButtons.length) % tabButtons.length];
    showTab(next.dataset.tab);
    next.focus();
  });
});
showTab(firstTab(), !location.hash);


// ---------------- "Privacy details": the full privacy text in a pop-up ----------------

document.querySelectorAll("[data-privacy-details]").forEach((button) => {
  button.addEventListener("click", () => $("privacy-dialog").showModal());
});
if (location.hash === "#privacy-details") $("privacy-dialog").showModal();


// ---------------- alert settings ----------------

$("threshold").addEventListener("input", () => {
  $("threshold-value").textContent = $("threshold").value;
  markUnsaved();
});
["trigger", "sound", "discreet", "students-informed", "language", "camera", "name", "email"].forEach((id) => $(id).addEventListener("change", markUnsaved));
if ($("sound-test")) $("sound-test").addEventListener("click", () => SmartClassroom.playAlertSound());

// "Before the lesson": play the Coach sound and show a sample message (nothing is saved; only with the assistant on)
if ($("coach-test")) $("coach-test").addEventListener("click", () => {
  SmartClassroom.playSoftSound();
  SmartClassroom.showCoachToast({
    level: "Watch", headline: T("messages.last_10_min_a", { a: 64, b: 52 }), action: T("tips.ask_the_class_a_quick_question"),
    why: T("settings.sample_message_why"),
  });
});


// ---------------- save / reset ----------------

$("save-button").addEventListener("click", async () => {
  // "Saving…" at once; the button always comes back, also when the server cannot be reached
  const result = await SmartClassroom.whileBusy($("save-button"), "common.saving", () => post("/api/settings", {
    threshold: Number($("threshold").value),
    trigger_seconds: Number($("trigger").value),
    sound: $("sound").checked,
    discreet: $("discreet").checked,
    students_informed: $("students-informed").checked,
    language: $("language").value,             // en / ckb / ms, saved in the account
    camera_source: $("camera").value,         // "0", "1", "test_videos/x.mp4" or "demo"
    name: $("name").value,
    email: $("email").value,
  }).catch(() => ({ ok: false, message: T("common.server_not_reachable") })));
  if (!result) return;
  if (result.ok && result.reload) { location.reload(); return; }     // new language: draw the page again
  showMessage($("save-message"), result.ok, result.message);
  if (result.ok) {
    $("unsaved-note").hidden = true;
    // Show the new name in the sidebar at once
    document.querySelector(".user-name").textContent = $("name").value;
    document.querySelector(".avatar").textContent = $("name").value.trim()[0].toUpperCase();
  }
  window.scrollTo({ top: 0, behavior: "smooth" });
});

$("reset-button").addEventListener("click", () => {
  // Only fills in the default values - nothing changes until "Save changes" is pressed
  $("threshold").value = DEFAULT_SETTINGS.threshold;
  $("threshold-value").textContent = DEFAULT_SETTINGS.threshold;
  $("trigger").value = DEFAULT_SETTINGS.trigger_seconds;
  $("sound").checked = DEFAULT_SETTINGS.sound;
  $("discreet").checked = DEFAULT_SETTINGS.discreet;
  $("camera").value = String(DEFAULT_SETTINGS.camera_source);
  markUnsaved();
});


// ---------------- camera ----------------

async function refreshCameraStatus() {
  try {
    const response = await fetch("/api/live", { cache: "no-store" });
    if (!response.ok) return;
    const data = await response.json();
    const status = $("camera-status");
    if (data.running && data.camera.connected) {
      status.className = "status high"; status.textContent = T("live.camera_connected");
    } else if (data.running) {
      status.className = "status low"; status.textContent = T("live.camera_not_connected");
    } else {
      status.className = "status neutral"; status.textContent = T("settings.no_session_running");
    }
    SmartClassroom.updateAlerts(data.active_alert, data.settings.sound);
  } catch (error) { /* try again later */ }
}

$("camera-test").addEventListener("click", async () => {
  $("camera-test-result").textContent = T("settings.testing_camera");
  const result = await SmartClassroom.whileBusy($("camera-test"), "settings.checking", () =>
    post("/api/camera/test", { camera_source: $("camera").value })
      .catch(() => ({ ok: false, message: T("common.server_not_reachable") })));
  if (!result) return;
  $("camera-test-result").textContent = result.message;
  $("camera-test-result").className = `hint ${result.ok ? "t-high" : "t-low"}`;
});


// ---------------- password ----------------

$("password-toggle").addEventListener("click", () => {
  $("password-form").hidden = !$("password-form").hidden;
  if (!$("password-form").hidden) $("pw-current").focus();
});

$("password-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const result = await post("/api/account/password", {
    current: $("pw-current").value, new: $("pw-new").value, confirm: $("pw-confirm").value,
  });
  if (!result) return;
  showMessage($("password-message"), result.ok, result.message);
  if (result.ok) $("password-form").reset();
});


// ---------------- online link (only while start_online.bat runs) ----------------

async function copyText(text) {
  // navigator.clipboard works on this laptop (127.0.0.1) and on https; the textarea is the fallback
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch (error) {
    const box = document.createElement("textarea");
    box.value = text;
    document.body.appendChild(box);
    box.select();
    const ok = document.execCommand("copy");
    box.remove();
    return ok;
  }
}

async function waitForOnlineLink() {
  // The tunnel needs a few seconds after the dashboard has started: ask every 3 s until the link is there
  const response = await fetch("/api/online/link");
  const data = response.ok ? await response.json() : {};
  if (!data.link) { setTimeout(waitForOnlineLink, 3000); return; }
  $("online-link").textContent = data.link;
  $("online-qr").innerHTML = data.qr;          // SVG made by our own server (web/phone.py), no user text in it
  $("online-link-box").hidden = false;
  $("online-waiting").hidden = true;
}

if ($("online-link-card")) {
  $("online-copy").addEventListener("click", async () => {
    const ok = await copyText($("online-link").textContent);
    showMessage($("online-copy-message"), ok, T(ok ? "settings.link_copied" : "settings.copy_failed"));
  });
  if ($("online-link-box").hidden) waitForOnlineLink();
}


// ---------------- critical emotion capture (head of department only) ----------------

// .../settings#capture-classes opens the "Classes" section (link target + report screenshots)
if (location.hash === "#capture-classes" && $("capture-classes")) $("capture-classes").open = true;

// "Classes": per-class "Capture allowed" (saved at once, logged on the server; same setting as on Manage)
document.querySelectorAll("[data-class-capture]").forEach((box) => {
  box.addEventListener("change", async () => {
    const result = await post(`/api/capture/class/${box.dataset.classCapture}`, { allowed: box.checked });
    if (!result || !result.ok) box.checked = !box.checked;           // not saved: show the old value again
  });
});

// On / off switch: saved at once, then the page is drawn again (the sidebar links and texts change)
if ($("capture-switch")) $("capture-switch").addEventListener("change", async () => {
  const result = await post("/api/capture/switch", { on: $("capture-switch").checked });
  if (!result) return;
  showMessage($("capture-switch-message"), result.ok, result.message);
  if (result.ok) setTimeout(() => location.reload(), 700);
});

if ($("capture-save")) {
  const captureInputs = document.querySelectorAll("[data-capture]");
  $("capture-save").addEventListener("click", async () => {
    const body = { once_per_emotion: $("capture-once_per_emotion").checked, priority: {} };
    // data-scale: min. confidence is shown as % (60) but saved as 0.60
    captureInputs.forEach((input) => { body[input.dataset.capture] = Number(input.value) / Number(input.dataset.scale || 1); });
    // Emotion priority: ticked = critical (happy / surprise / neutral are locked unticked)
    document.querySelectorAll("[data-priority]").forEach((box) => {
      body.priority[box.dataset.priority] = box.checked ? "critical" : "normal";
    });
    const result = await post("/api/capture/settings", body);
    if (result) showMessage($("capture-message"), result.ok, result.message);
  });
  $("capture-audit-check").addEventListener("click", async () => {
    const result = await post("/api/capture/audit/check", {});
    if (!result) return;
    $("capture-audit-result").textContent = result.message;
    $("capture-audit-result").className = `hint ${result.ok ? "t-high" : "t-low"}`;
  });
  $("capture-reset").addEventListener("click", () => {
    // Only fills in the defaults from config.py - saved when "Save capture settings" is pressed
    captureInputs.forEach((input) => {
      input.value = Math.round(DEFAULT_CAPTURE[input.dataset.capture] * Number(input.dataset.scale || 1) * 100) / 100;
    });
    $("capture-once_per_emotion").checked = DEFAULT_CAPTURE.once_per_emotion;
    document.querySelectorAll("[data-priority]").forEach((box) => {
      box.checked = DEFAULT_PRIORITY[box.dataset.priority] === "critical";
    });
  });
}

// Learns from the lecturer (upgrade Step C): Reset needs a second click, so it is never pressed by accident
if ($("calibration-reset")) {
  let armed = false;
  $("calibration-reset").addEventListener("click", async () => {
    if (!armed) {
      armed = true;
      $("calibration-reset").textContent = T("calibration.reset_confirm");
      return;
    }
    const result = await post("/api/capture/calibration/reset", {});
    if (!result) return;
    showMessage($("calibration-message"), result.ok, result.message);
    if (result.ok) setTimeout(() => location.reload(), 800);
  });
}


refreshCameraStatus();
setInterval(refreshCameraStatus, 3000);

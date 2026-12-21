// ============================================================
// SMART CLASSROOM - Settings & Help page, lower part:
//   - "Report a problem" form + "My reports"
//   - weekly report (teacher: own classes, head of department: all)
//   - head of department: all feedback with status
// Uses $ and post() from settings.js.
// ============================================================

const emotionText = (emotion) => (emotion ? T(`common.${emotion}`) : "–");   // "sad" -> "Sad" / "خەمبار"
const LEVEL_OF = MODEL_LABELS.levels;          // emotion -> High / Medium / Low (from labels.json)
const STATUS_KEY = { New: "settings.new", Seen: "settings.seen", Fixed: "settings.fixed" };
const severityText = (level) => T(`common.${String(level).toLowerCase()}`);     // Low / Medium / High


// ---------------- report a problem ----------------

function checkedProblems() {
  return [...document.querySelectorAll('input[name="problem"]:checked')].map((box) => box.value);
}

document.querySelectorAll('input[name="problem"]').forEach((box) => box.addEventListener("change", () => {
  $("other-box").hidden = !checkedProblems().includes("other");     // "Other" shows a text box
}));

$("feedback-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const result = await post("/api/feedback", {
    problems: checkedProblems(),
    other_text: $("other-text").value,
    details: $("details").value,
    severity: document.querySelector('input[name="severity"]:checked').value,
  });
  if (!result) return;
  showMessage($("feedback-message"), result.ok, result.message);
  const tips = $("fix-tips");
  tips.hidden = !result.ok;
  if (result.ok) {
    // Show the quick fix for each problem that was ticked
    tips.replaceChildren(...result.tips.map((t) => {
      const item = document.createElement("li");
      item.innerHTML = "<b></b><span></span>";
      item.querySelector("b").textContent = t.problem;
      item.querySelector("span").textContent = t.tip;
      return item;
    }));
    $("feedback-form").reset();
    $("other-box").hidden = true;
    loadFeedback();
  }
});

function statusPill(status) {
  const kind = { New: "low", Seen: "medium", Fixed: "high" }[status] || "medium";
  return `<span class="pill ${kind}">${STATUS_KEY[status] ? T(STATUS_KEY[status]) : status}</span>`;
}

async function loadFeedback() {
  const response = await fetch("/api/feedback", { cache: "no-store" });
  if (!response.ok) return;
  const data = await response.json();

  const mine = $("my-reports");
  mine.replaceChildren(...data.mine.map((f) => {
    const item = document.createElement("li");
    item.innerHTML = `<span class="report-text"><b></b><small></small><em class="report-reply" hidden></em></span>${statusPill(f.status)}`;
    item.querySelector("b").textContent = f.problems.join(", ");
    item.querySelector("small").textContent = `${f.date} · ${severityText(f.severity)}`;
    // The head of department's answer, e.g. "Head of department: New camera ordered"
    const reply = item.querySelector(".report-reply");
    reply.hidden = !f.reply;
    if (f.reply) reply.textContent = T("settings.reply_from_head", { text: f.reply });
    return item;
  }));
  if (data.mine.length === 0) mine.innerHTML = `<li class="hint">${T("settings.no_reports_yet")}</li>`;

  // Head of department: every teacher's feedback, status can be changed, short reply to the teacher
  const all = $("all-feedback");
  if (!all || !data.all) return;
  allFeedback = data.all;
  feedbackStatuses = data.statuses;
  showCounts(data.counts);
  renderAllFeedback();
}

let allFeedback = [];                 // head of department: every report (newest first)
let feedbackStatuses = [];
let feedbackFilter = "all";           // all / New / Seen / Fixed (the count cards above the table)

function showCounts(counts) {
  // The 4 cards (All / New / Seen / Fixed) and the orange badges in the sidebar and the phone tab bar
  Object.entries(counts).forEach(([status, n]) => { $(`count-${status}`).textContent = n; });
  $("count-all").textContent = Object.values(counts).reduce((a, b) => a + b, 0);
  document.querySelectorAll("#feedback-badge").forEach((badge) => {
    badge.textContent = counts.New;
    badge.hidden = counts.New === 0;
  });
}

document.querySelectorAll(".feedback-count").forEach((button) => button.addEventListener("click", () => {
  feedbackFilter = button.dataset.status;
  document.querySelectorAll(".feedback-count").forEach((b) => b.classList.toggle("active", b === button));
  renderAllFeedback();
}));

function renderAllFeedback() {
  const all = $("all-feedback");
  const shown = allFeedback.filter((f) => feedbackFilter === "all" || f.status === feedbackFilter);
  all.replaceChildren(...shown.map((f) => {
    const row = document.createElement("tr");
    row.innerHTML = "<td></td><td></td><td></td><td></td><td></td><td><select class='input status-select'></select></td>"
      + "<td><div class='reply-box'><input class='input reply-input' maxlength='300'>"
      + "<button class='btn btn-small btn-light' type='button'></button></div></td>";
    const cells = row.querySelectorAll("td");
    cells[0].textContent = f.date;
    cells[1].textContent = f.teacher;
    cells[2].textContent = f.class;
    cells[1].translate = cells[2].translate = false;        // names typed by people: shown as written
    cells[3].textContent = f.problems.join(", ") + (f.other_text ? ` – “${f.other_text}”` : "")
      + (f.details ? ` (${f.details})` : "");
    cells[4].textContent = severityText(f.severity);
    const select = row.querySelector("select");
    feedbackStatuses.forEach((status) => select.add(new Option(STATUS_KEY[status] ? T(STATUS_KEY[status]) : status,
                                                               status, false, status === f.status)));
    select.addEventListener("change", async () => {
      const result = await post(`/api/feedback/${f.id}/status`, { status: select.value });
      if (!result || !result.ok) return;
      f.status = select.value;
      showCounts(result.counts);
      if (feedbackFilter !== "all") renderAllFeedback();     // e.g. "New" list: a report marked Fixed leaves it
    });
    // Reply: a short answer the teacher sees under the report in "My reports"
    const input = row.querySelector(".reply-input");
    const save = row.querySelector(".reply-box button");
    input.value = f.reply;
    input.placeholder = T("settings.reply_placeholder");
    input.setAttribute("aria-label", T("settings.reply_to_the_teacher"));
    save.textContent = T("settings.save_reply");
    save.addEventListener("click", async () => {
      const result = await post(`/api/feedback/${f.id}/reply`, { reply: input.value });
      if (!result) return;
      if (result.ok) f.reply = input.value.trim();
      save.textContent = result.ok ? `✓ ${result.message}` : result.message;
      setTimeout(() => { save.textContent = T("settings.save_reply"); }, 2500);
    });
    return row;
  }));
  if (shown.length === 0) all.innerHTML = `<tr><td colspan="7" class="table-empty">${T("settings.no_feedback_yet")}</td></tr>`;
}


// ---------------- weekly report ----------------

let weeklyRows = [];

function thisWeek() {
  // ISO week of today, e.g. "2026-W43" (weeks run Monday-Sunday; week 1 contains the first Thursday)
  const now = new Date();
  const day = new Date(Date.UTC(now.getFullYear(), now.getMonth(), now.getDate()));
  day.setUTCDate(day.getUTCDate() + 4 - (day.getUTCDay() || 7));          // Thursday of this week
  const yearStart = new Date(Date.UTC(day.getUTCFullYear(), 0, 1));
  const week = Math.ceil(((day - yearStart) / 86400000 + 1) / 7);
  return `${day.getUTCFullYear()}-W${String(week).padStart(2, "0")}`;
}

async function loadWeekly() {
  const week = $("week").value || thisWeek();
  $("export-csv").href = `/reports/weekly.csv?week=${week}`;
  $("export-pdf").href = `/reports/weekly/print?week=${week}`;
  const response = await fetch(`/api/reports/weekly?week=${week}`, { cache: "no-store" });
  if (!response.ok) return;
  const report = await response.json();
  $("week-label").textContent = report.label;
  weeklyRows = report.rows;
  $("weekly-details").hidden = true;
  // Critical emotion capture (only when switched on): "Accepted cases" column + the review numbers
  const capture = report.capture !== undefined;
  if ($("weekly-accepted-th")) $("weekly-accepted-th").hidden = !capture;
  SmartClassroom.renderCaptureBox($("weekly-capture-box"), report.capture || null);

  const body = $("weekly-body");
  if (report.rows.length === 0) {
    body.innerHTML = `<tr><td colspan="8" class="table-empty">${T("settings.no_lessons_recorded_this_week")}</td></tr>`;
    return;
  }
  body.replaceChildren(...report.rows.map((r, index) => {
    const row = document.createElement("tr");
    row.className = "clickable";
    row.tabIndex = 0;
    const change = r.change === null ? "–"
      : `<span class="${r.change >= 0 ? "t-high" : "t-low"}">${r.change >= 0 ? "▲" : "▼"} ${Math.abs(r.change)}</span>`;
    row.innerHTML = `<td></td><td></td><td>${r.lessons}</td><td>${r.minutes}</td>
      <td><b>${Math.round(r.avg_engagement)}%</b></td><td>${change}</td><td>${r.alerts}</td><td></td>`;
    const cells = row.querySelectorAll("td");
    cells[0].textContent = r.teacher;
    cells[1].textContent = r.class;
    cells[0].translate = cells[1].translate = false;        // names typed by people: shown as written
    cells[7].textContent = emotionText(r.most_common_emotion);
    if (capture) {
      const accepted = document.createElement("td");
      // a number only; "not allowed" = the head of department did not allow capture for this class
      accepted.textContent = r.capture_allowed === false ? T("capture.not_allowed_short") : r.accepted_cases;
      row.append(accepted);
    }
    const open = () => showDetails(index);
    row.addEventListener("click", open);
    row.addEventListener("keydown", (e) => { if (e.key === "Enter") open(); });
    return row;
  }));
  if (location.hash === "#details") showDetails(0);      // .../settings#details opens the first row
}

function bars(items, max, unit) {
  // Small vertical bar chart: items = [{label, value, level}]
  return `<div class="mini-bars">${items.map((i) => `
    <div class="mini-bar">
      <span class="mini-value">${i.value === null ? "–" : Math.round(i.value) + unit}</span>
      <span class="mini-fill ${i.level || "medium"}" style="height:${i.value ? (100 * i.value) / max : 0}%"></span>
      <span class="mini-label">${i.label}</span>
    </div>`).join("")}</div>`;
}

function showDetails(index) {
  const r = weeklyRows[index];
  const details = $("weekly-details");
  const emotions = MODEL_LABELS.labels.map((e) => ({ label: emotionText(e), value: r.emotions[e] || 0,
                                                     level: LEVEL_OF[e].toLowerCase() }));
  const days = r.by_day.map((d) => ({ label: d.day, value: d.engagement, level: "medium" }));
  details.innerHTML = `
    <div class="details-head"><b></b><p class="sentence"></p></div>
    <div class="details-grid">
      <div><span class="field-label">${T("settings.emotions_this_week")}</span>${bars(emotions, Math.max(1, ...emotions.map((e) => e.value)), "%")}</div>
      <div><span class="field-label">${T("settings.engagement_level")}</span>
        <ul class="level-list">
          <li><i class="dot high"></i>${T("common.high")} <b>${r.levels.high}%</b></li>
          <li><i class="dot medium"></i>${T("common.medium")} <b>${r.levels.medium}%</b></li>
          <li><i class="dot low"></i>${T("common.low")} <b>${r.levels.low}%</b></li>
        </ul></div>
      <div><span class="field-label">${T("settings.engagement_by_day")}</span>${bars(days, 100, "%")}</div>
      <div><span class="field-label">${T("settings.engagement_by_activity")}</span>${r.by_activity.length
        ? bars(r.by_activity.map((a) => ({ label: a.activity, value: a.engagement, level: "high" })), 100, "%")
        : `<p class="hint">${T("settings.no_minutes_recorded")}</p>`}</div>
      <div><span class="field-label">${T("settings.feedback_this_week")}</span><ul class="report-list small-list"></ul></div>
    </div>`;
  details.querySelector(".details-head b").textContent = `${r.teacher} · ${r.class}`;
  details.querySelector(".details-head b").translate = false;
  details.querySelector(".sentence").textContent = r.sentence;
  const list = details.querySelector(".small-list");
  if (r.feedback.length === 0) list.innerHTML = `<li class="hint">${T("common.none")}</li>`;
  r.feedback.forEach((f) => {
    const item = document.createElement("li");
    item.innerHTML = `<span class="report-text"><small></small></span>${statusPill(f.status)}`;
    item.querySelector("small").textContent = `${f.date}: ${f.problems.join(", ")}`;
    list.append(item);
  });
  details.hidden = false;
}

loadFeedback();
if ($("week")) {                 // the weekly card moved to Records (2026-11-23); kept working if it is shown again
  $("week").value = thisWeek();
  $("week").addEventListener("change", loadWeekly);
  loadWeekly();
}

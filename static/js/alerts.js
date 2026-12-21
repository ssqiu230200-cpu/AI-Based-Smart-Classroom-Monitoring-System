// ============================================================
// SMART CLASSROOM - Alerts History page
// Loads /api/alerts (numbers saved in the database) and draws the
// KPI cards, the line chart and the table. Refreshes every 5 seconds.
// ============================================================

let selectedSession = null;     // null = newest session

const $ = (id) => document.getElementById(id);
// "sad" -> "Sad" / "خەمبار" / "Sedih" (common.js T)
const emotionName = (emotion) => (emotion ? T(`common.${emotion}`) : "–");

function duration(seconds) {
  // 130 -> "2 min 10 s"
  const minutes = Math.floor(seconds / 60);
  const rest = seconds % 60;
  return minutes ? T("common.m_min_n_s", { m: minutes, n: rest }) : T("common.n_s", { n: rest });
}

async function refresh() {
  const url = selectedSession ? `/api/alerts?session=${selectedSession}` : "/api/alerts";
  try {
    const response = await fetch(url, { cache: "no-store" });
    if (response.status === 401) { location.href = "/login"; return; }
    const data = await response.json();
    render(data);
    SmartClassroom.updateAlerts(data.live.active_alert, data.live.sound);
    SmartClassroom.notifyInsights(data.live.insights, data.live.sound);
  } catch (error) { /* try again on the next refresh */ }
}

function render(data) {
  renderSessions(data);
  renderKpis(data.kpis);
  renderChart(data.points, data.periods, data.emotions);
  renderTable(data.alerts);
  renderInsights(data.insights);
  renderSuggestions(data.suggestions);
  renderSummary(data.lesson_summary);
  SmartClassroom.renderCaptureBox($("capture-box"), data.capture);     // only when the capture is on
}

function renderSummary(s) {
  // 2-3 sentences about the finished lesson + 1 idea (AI or made in code from the numbers)
  $("lesson-summary").hidden = !s;
  if (!s) return;
  $("summary-label").textContent = s.source === "ai" ? T("common.ai_summary") : T("alerts.lesson_summary");
  $("summary-label").className = `ai-label ${s.source === "ai" ? "ai" : "standard"}`;
  $("summary-text").textContent = s.summary;
  $("summary-idea").textContent = s.idea;
}

let shownSuggestions = null;     // redraw only when something changed (keeps the buttons steady)

function renderSuggestions(s) {
  // The 3 "What can I do?" suggestions for the current / last alert, with "I tried this" / "Not useful"
  const box = $("suggestions");
  box.hidden = !s;
  if (!s) { shownSuggestions = null; return; }
  const signature = JSON.stringify([s.alert_number, s.source, s.items, s.feedback, s.live, s.pending]);
  if (signature === shownSuggestions) return;
  shownSuggestions = signature;

  $("suggestion-label").textContent = s.source === "ai" ? T("common.ai_suggestion") : T("alerts.standard_tip");
  $("suggestion-label").className = `ai-label ${s.source}`;
  $("suggestion-for").textContent = T("alerts.for_alert_n", { n: s.alert_number })
    + (s.pending ? ` · ${T("alerts.asking_the_ai")}` : "");
  $("suggestion-list").replaceChildren(...s.items.map((item) => {
    const row = document.createElement("li");
    row.className = "suggestion";
    row.innerHTML = `<b></b><small></small><div class="suggestion-buttons"></div>`;
    row.querySelector("b").textContent = item.action;
    row.querySelector("small").textContent = item.why;
    const buttons = row.querySelector(".suggestion-buttons");
    const answer = s.feedback[item.tip_id];
    if (answer) {
      buttons.innerHTML = `<span class="pill ${answer === "tried" ? "high" : "medium"}">${
        answer === "tried" ? T("alerts.tried_result_3_min") : T("alerts.marked_not_useful")}</span>`;
    } else if (s.live && !IS_VIEWER) {                   // a viewer (read-only) gets no buttons
      [["tried", T("alerts.i_tried_this")], ["not_useful", T("alerts.not_useful")]].forEach(([verdict, text]) => {
        const button = document.createElement("button");
        button.type = "button";
        button.className = "btn btn-small btn-light";
        button.textContent = text;
        button.addEventListener("click", () => sendTipFeedback(item.tip_id, verdict));
        buttons.append(button);
      });
    }
    return row;
  }));
}

async function sendTipFeedback(tipId, verdict) {
  await fetch("/api/suggestions/feedback", {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Requested-With": "fetch" },
    body: JSON.stringify({ tip_id: tipId, verdict }),
  });
  refresh();
}

let shownInsights = null;        // so the list is only redrawn when there is new advice

function renderInsights(insights) {
  // The AI assistant's advice in this lesson (newest first); general tips if there is none yet
  const list = $("insight-list");
  if (!list) return;                                     // assistant switched off (config.AI_ASSISTANT)
  const signature = insights.map((i) => i.time + i.key).join("|");
  if (signature === shownInsights) return;
  shownInsights = signature;
  $("no-insights").hidden = insights.length > 0;
  $("tips-source").textContent = insights.length === 1 ? T("alerts.one_piece_advice")
    : insights.length ? T("alerts.n_pieces_advice", { n: insights.length }) : T("live.ai_teaching_assistant");
  list.replaceChildren(...insights.slice(0, 6).map((insight) => {
    const item = document.createElement("details");
    item.className = `insight ${insight.severity}`;
    item.innerHTML = `<summary><span class="insight-time"></span><b></b></summary><p></p><ol></ol>`;
    item.querySelector(".insight-time").textContent = insight.time;
    item.querySelector("b").textContent = insight.title;
    item.querySelector("p").textContent = insight.message;
    insight.actions.forEach((action) => {
      const li = document.createElement("li");
      li.textContent = action;
      item.querySelector("ol").append(li);
    });
    return item;
  }));
  const first = list.querySelector("details");
  if (first) first.open = true;
}

function renderSessions(data) {
  const select = $("session-select");
  if (document.activeElement === select) return;        // don't change it while the teacher is choosing
  const sessions = data.sessions.length ? data.sessions : [{ id: "", label: T("alerts.no_sessions_yet") }];
  // "· lecturer review" = the lecturer chose critical emotion capture in that lesson (only when switched on)
  select.replaceChildren(...sessions.map((s) => new Option(s.label + (s.capture ? ` · ${T("capture.lesson_used_review")}` : ""), s.id)));
  if (data.session) select.value = data.session.id;
}

function renderKpis(k) {
  $("kpi-alerts").textContent = k.alerts;
  $("kpi-alerts-sub").textContent = k.alerts
    ? T("alerts.n_active_n_resolved", { a: k.active, b: k.resolved }) : T("alerts.no_alerts_yet");
  // Critical emotion capture: alerts the lecturer rejected are not counted (only when switched on)
  if (k.rejected_by_lecturer) {
    $("kpi-alerts-sub").textContent += ` · ${T("capture.n_rejected_by_lecturer", { n: k.rejected_by_lecturer })}`;
  }

  if (k.highest) {
    $("kpi-highest").textContent = `${Math.round(k.highest.pct)}%`;
    $("kpi-highest-sub").textContent = T("alerts.at_time_not_participating",
      { time: k.highest.at, n: k.highest.not_participating, total: k.highest.total });
  } else {
    $("kpi-highest").textContent = "–";
    $("kpi-highest-sub").textContent = T("alerts.no_data_yet");
  }

  if (k.longest) {
    $("kpi-longest").textContent = duration(k.longest.seconds);
    $("kpi-longest-sub").textContent = k.longest.main_emotion
      ? T("alerts.main_emotion_was", { emotion: emotionName(k.longest.main_emotion) }) : "–";
  } else {
    $("kpi-longest").textContent = "–";
    $("kpi-longest-sub").textContent = T("alerts.no_low_periods");
  }
}

// One colour per emotion: teal tones = High, blue = Medium, warm tones = Low engagement
const EMOTION_COLORS = {
  happy: "#2FD4A3", surprise: "#9FF0D6", neutral: "#6FA4FF",
  sad: "#FF8A57", fear: "#FFC857", angry: "#FF5C7A", disgust: "#C68BFF",
};
const FALLBACK_COLORS = { High: "#2FD4A3", Medium: "#6FA4FF", Low: "#FF8A57" };
const emotionColor = (e) => EMOTION_COLORS[e] || FALLBACK_COLORS[MODEL_LABELS.levels[e]];
let hiddenEmotions = new Set();          // emotions switched off by clicking the legend
let lastChart = null;

function renderLegend(emotions) {
  const legend = $("emotion-legend");
  if (legend.childElementCount) return;
  emotions.forEach((emotion) => {
    const item = document.createElement("button");
    item.type = "button";
    item.className = "legend-item";
    item.innerHTML = `<i class="dot round" style="background:${emotionColor(emotion)}"></i>${emotionName(emotion)}`;
    item.title = T("alerts.click_show_hide");
    item.addEventListener("click", () => {
      if (hiddenEmotions.has(emotion)) hiddenEmotions.delete(emotion);
      else hiddenEmotions.add(emotion);
      item.classList.toggle("off", hiddenEmotions.has(emotion));
      if (lastChart) renderChart(...lastChart);
    });
    legend.append(item);
  });
}

function renderChart(points, periods, emotions) {
  // SVG line chart: x = time, y = % of faces with each emotion; orange areas = low-engagement alerts
  lastChart = [points, periods, emotions];
  renderLegend(emotions);
  const chart = $("line-chart");
  if (points.length === 0) {
    chart.innerHTML = `<p class="chart-empty"></p>`;
    chart.querySelector("p").textContent = T("alerts.chart_appears");
    return;
  }
  const W = 640, H = 240, left = 34, right = 10, top = 12, bottom = 26;
  const shown = emotions.filter((e) => !hiddenEmotions.has(e));
  const highest = Math.max(10, ...points.flatMap((p) => shown.map((e) => p.shares[e] || 0)));
  const yMax = Math.min(100, Math.ceil(highest / 20) * 20);       // round axis: e.g. 0, 15, 30, 45, 60%
  const x = (i) => left + (points.length === 1 ? (W - left - right) / 2 : (i * (W - left - right)) / (points.length - 1));
  const y = (pct) => top + (1 - pct / yMax) * (H - top - bottom);
  // Position of a time (seconds) on the x axis, for the alert areas
  const first = points[0].t, lastT = points[points.length - 1].t;
  const xTime = (t) => left + (lastT === first ? 0 : ((Math.min(Math.max(t, first), lastT) - first) / (lastT - first)) * (W - left - right));

  const grid = [0, 0.25, 0.5, 0.75, 1].map((f) => {
    const value = Math.round(yMax * f);
    return `<line class="grid" x1="${left}" x2="${W - right}" y1="${y(value)}" y2="${y(value)}"/>
            <text class="axis" x="${left - 6}" y="${y(value) + 3}" text-anchor="end">${value}%</text>`;
  }).join("");

  // About 6 time labels; the last point gets one too unless it would touch the label before it
  const step = Math.max(1, Math.ceil(points.length / 6));
  const last = points.length - 1;
  const showLabel = (i) => i % step === 0 || (i === last && last % step >= step / 2);
  const labels = points.map((p, i) => showLabel(i)
    ? `<text class="axis" x="${x(i)}" y="${H - 8}" text-anchor="middle">${p.time}</text>` : "").join("");

  const alertAreas = periods.map((p) => {
    const x1 = xTime(p.start), x2 = Math.max(xTime(p.end), x1 + 2);
    return `<rect class="alert-area" x="${x1}" y="${top}" width="${x2 - x1}" height="${H - top - bottom}"/>`;
  }).join("");

  const lines = shown.map((emotion) => {
    const color = emotionColor(emotion);
    const coords = points.map((p, i) => `${x(i)},${y(p.shares[emotion] || 0)}`).join(" ");
    const dots = points.length <= 30 ? points.map((p, i) =>
      `<circle cx="${x(i)}" cy="${y(p.shares[emotion] || 0)}" r="2.5" fill="${color}">
         <title>${p.time} · ${emotionName(emotion)}: ${p.shares[emotion] || 0}%</title></circle>`).join("") : "";
    return `<polyline class="emotion-line" points="${coords}" stroke="${color}" style="color:${color}"/>${dots}`;
  }).join("");

  chart.innerHTML = `
    <svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${T("alerts.chart_aria")}">
      ${alertAreas}${grid}${labels}${lines}
    </svg>`;
}

function renderTable(alerts) {
  const body = $("alerts-body");
  if (alerts.length === 0) {
    body.innerHTML = `<tr><td colspan="6" class="table-empty"></td></tr>`;
    body.querySelector("td").textContent = T("alerts.no_alerts_in_session");
    return;
  }
  // Newest alert first
  body.innerHTML = [...alerts].reverse().map((a) => `
    <tr>
      <td>${a.time}</td>
      <td class="t-low"><b>${Math.round(a.peak_low_pct)}%</b></td>
      <td>${T("common.n_of_total", { n: a.not_participating, total: a.total })}</td>
      <td>${a.ongoing ? T("alerts.ongoing") : duration(a.duration_s)}</td>
      <td>${emotionName(a.main_emotion)}${a.explain
        ? ` <button class="link-button why-button" type="button" data-why="${a.number}"
              aria-expanded="${openWhy.has(a.number)}">${T("explain.why_button")}</button>` : ""}</td>
      <td>${a.lecturer === "rejected"
        ? `<span class="pill">${T("capture.rejected_by_lecturer")}</span>`
        : `<span class="pill ${a.ongoing ? "low" : "high"}">${a.ongoing ? T("alerts.active") : T("alerts.resolved")}</span>`}</td>
    </tr>${a.explain && openWhy.has(a.number) ? whyRow(a.explain) : ""}`).join("");
}

// Explainable alerts (upgrade Step B): "Why?" opens a small breakdown under the alert.
// The open ones stay open when the table refreshes every 5 seconds.
const openWhy = new Set();
const linkedWhy = /^#why-(\d+)$/.exec(location.hash);      // a link like /alerts#why-2 opens alert 2's "Why?"
if (linkedWhy) openWhy.add(Number(linkedWhy[1]));

function whyRow(explain) {
  const lines = SmartClassroom.reasonBreakdown(explain).map(([name, text]) =>
    `<li><b>${escapeHtml(name)}:</b> ${escapeHtml(text)}</li>`).join("");
  return `<tr class="why-row"><td colspan="6">
      <p class="why-reason">${escapeHtml(SmartClassroom.reasonText(explain))}</p>
      <ul class="why-list">${lines}</ul>
      <p class="muted why-note">${escapeHtml(T("explain.share_of_faces"))}</p></td></tr>`;
}

function escapeHtml(text) {
  const box = document.createElement("span");
  box.textContent = text;
  return box.innerHTML;
}

$("alerts-body").addEventListener("click", (event) => {
  const button = event.target.closest("[data-why]");
  if (!button) return;
  const number = Number(button.dataset.why);
  if (openWhy.has(number)) openWhy.delete(number); else openWhy.add(number);
  refresh();
});

$("session-select").addEventListener("change", (event) => {
  selectedSession = event.target.value;
  refresh();
});

refresh();
setInterval(refresh, 5000);

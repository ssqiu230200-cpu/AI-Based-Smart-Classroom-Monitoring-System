// ============================================================
// SMART CLASSROOM - Evaluation page
// Real-class check (observer minutes vs alerts) and the SUS questionnaire.
// Everything is saved as numbers through /api/evaluation/...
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

function showMessage(ok, text) {
  const box = $("eval-message");
  box.className = `message ${ok ? "ok" : "error"}`;
  box.textContent = text;
  box.hidden = false;
}

function cell(row, text) {
  const td = document.createElement("td");
  td.textContent = text;
  row.append(td);
}

async function load() {
  const response = await fetch("/api/evaluation", { cache: "no-store" });
  if (response.status === 401) { location.href = "/login"; return; }
  const data = await response.json();

  // Lessons that can be checked
  const select = $("check-session");
  const chosen = select.value;
  select.replaceChildren(...(data.sessions.length ? data.sessions : [{ id: "", label: T("eval.no_finished_lessons") }])
    .map((s) => new Option(s.minutes !== undefined ? `${s.label} · ${T("common.n_min", { n: s.minutes })}` : s.label, s.id)));
  if (chosen) select.value = chosen;

  // Saved checks
  const body = $("checks-body");
  body.replaceChildren();
  if (!data.checks.length) body.innerHTML = `<tr><td colspan="6" class="hint">${T("eval.no_checks_yet")}</td></tr>`;
  data.checks.forEach((c) => {
    const row = document.createElement("tr");
    [`#${c.session_id}`, c.observed || "–", c.alerts, c.matches, c.missed, c.false_alerts].forEach((t) => cell(row, t));
    body.append(row);
  });

  // SUS results
  $("sus-average").textContent = data.sus_average === null ? ""
    : data.sus.length === 1 ? T("eval.average_from_one", { avg: data.sus_average })
    : T("eval.average_from_n", { avg: data.sus_average, n: data.sus.length });
  const list = $("sus-results");
  list.replaceChildren();
  if (!data.sus.length) list.innerHTML = `<li class="hint">${T("eval.no_answers_yet")}</li>`;
  data.sus.forEach((a) => {
    const item = document.createElement("li");
    item.textContent = `${a.participant} (${a.role}): ${a.score} / 100 · ${a.grade}`;
    list.append(item);
  });
}

// ---------------- real-class check ----------------

async function check(save) {
  const sessionId = Number($("check-session").value);
  if (!sessionId) { showMessage(false, T("eval.no_lesson_to_check")); return; }
  const result = await post("/api/evaluation/real-check", { session_id: sessionId, observed: $("check-minutes").value, save });
  if (!result) return;
  if (!result.ok) { showMessage(false, result.message); return; }
  const r = result.result;
  $("check-result").hidden = false;
  $("r-matches").textContent = r.matches;
  $("r-missed").textContent = r.missed;
  $("r-false").textContent = r.false_alerts;
  const observed = r.observed_episodes === 1 ? T("eval.one_period_observed")
    : T("eval.n_periods_observed", { n: r.observed_episodes });
  const alerts = r.alerts === 1 ? T("eval.one_alert_system") : T("eval.n_alerts_system", { n: r.alerts });
  $("r-text").textContent = `${observed}${T("common.comma")}${alerts} ` +
    (r.caught_pct !== null ? `${T("eval.caught_text", { pct: r.caught_pct })} ` : "") +
    (r.correct_alerts_pct !== null ? T("eval.matched_text", { pct: r.correct_alerts_pct }) : "");
  if (save) { showMessage(true, T("eval.result_saved")); load(); }
}

$("check-compare").addEventListener("click", () => check(false));
$("check-save").addEventListener("click", () => check(true));

// ---------------- SUS ----------------

$("sus-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const answers = Array.from({ length: 10 }, (_, i) => {
    const picked = document.querySelector(`input[name="q${i}"]:checked`);
    return picked ? Number(picked.value) : null;
  });
  if (answers.includes(null)) { showMessage(false, T("eval.answer_all_statements")); return; }
  const result = await post("/api/evaluation/sus", {
    participant: $("sus-participant").value, role: $("sus-role").value, answers,
  });
  if (!result) return;
  showMessage(result.ok, result.message);
  if (result.ok) { $("sus-form").reset(); load(); }
  window.scrollTo({ top: 0, behavior: "smooth" });
});

load();

// ---------------- Observer study (upgrade Step D, only when the card is on the page) ----------------
// Observers vs the system: accuracy · macro-F1 · Cohen's kappa for emotion_only and multi_cue
async function loadObserverStudy() {
  if (!$("observer-study")) return;
  const response = await fetch("/api/evaluation/agreement", { cache: "no-store" });
  if (!response.ok) return;
  const data = await response.json();
  if (!data.ratings) return;
  const truth = data.truth && data.truth.startsWith("consensus") ? T("obs.truth_consensus")
    : T("obs.truth_one", { o: data.observers[0] || "–" });
  $("obs-summary").textContent = T("obs.summary", { n: data.ratings, l: data.lessons, o: data.observers.join(", "),
                                                   text: truth });
  const a = data.agreement;
  $("obs-agreement").hidden = !a;
  if (a) $("obs-agreement").textContent = T("obs.agreement", { n: a.n, kappa_three: a.kappa_three, kappa_two: a.kappa_two, pct: a.same_level_pct });
  const show = (m) => (m ? `${m.accuracy ?? "–"}% · ${m.macro_f1 ?? "–"}% · κ ${m.kappa ?? "–"}` : "–");
  const rows = [["emotion_only", T("obs.emotion_only")], ["multi_cue", T("obs.multi_cue")]].map(([key, name]) => {
    const row = document.createElement("tr");
    const result = data.models[key];
    [`${name}${result ? ` (n = ${result.n})` : ""}`, show(result && result.three), show(result && result.two)]
      .forEach((text) => cell(row, text));
    return row;
  });
  $("obs-body").replaceChildren(...rows);
  $("obs-table").hidden = false;
}
loadObserverStudy();

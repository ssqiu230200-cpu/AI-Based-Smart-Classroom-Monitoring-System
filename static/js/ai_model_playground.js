// ============================================================
// SMART CLASSROOM - AI Model page: Model Playground (Stage B)
// Seven real FER2013 test faces, classified by the REAL deployed model (v3 + v6b) only when the user asks.
// Labels = FER+ human annotations (10 annotators). Click a face for details and a stress test.
// One request at a time; nothing runs when the page opens; pictures stay in memory (never saved).
// ============================================================

(() => {
  const $ = (id) => document.getElementById(id);
  const root = $("playground");
  if (!root) return;
  const E = (emotion) => T(`common.${emotion}`);
  const state = { mode: "seven", focus: "", busy: false, cards: [], open: null, loaded: false };
  const FETCH = { "Content-Type": "application/json", "X-Requested-With": "fetch" };

  function status(text, kind) {
    const box = $("pg-status");
    box.textContent = text || "";
    box.className = `hint pg-status${kind ? " " + kind : ""}`;
  }

  function setBusy(on) {
    state.busy = on;
    root.querySelectorAll("button, select").forEach((b) => { b.disabled = on || root.dataset.paused === "1"; });
    root.setAttribute("aria-busy", on ? "true" : "false");
  }

  async function call(url, body) {
    const response = await fetch(url, { method: "POST", headers: FETCH, body: JSON.stringify(body || {}) });
    if (response.status === 401) { location.href = "/login"; return null; }
    let data = {};
    try { data = await response.json(); } catch (e) { /* not JSON */ }
    return { status: response.status, data };
  }

  function problem(answer) {
    const d = answer.data || {};
    if (d.paused) { root.dataset.paused = "1"; return T("model.pg_paused"); }
    if (d.missing_data) return T("model.pg_missing");
    if (answer.status === 429) return T("model.pg_busy");
    return T("model.pg_error", { message: d.message || answer.status });
  }

  async function newSamples() {
    if (state.busy) return;                                   // one request at a time
    setBusy(true);
    status(state.loaded ? T("model.pg_loading") : T("model.pg_loading_first"), "loading");
    try {
      const answer = await call("/api/model/playground/sample", { mode: state.mode, focus: state.focus || null });
      if (!answer) return;
      if (answer.status !== 200 || !answer.data.ok) { status(problem(answer), "error"); return; }
      state.loaded = true;
      state.cards = answer.data.cards;
      state.open = null;
      renderCards();
      $("pg-detail").hidden = true;
      status("");
    } catch (error) {
      status(T("model.server_did_not_answer"), "error");
    } finally {
      setBusy(false);
    }
  }

  function renderCards() {
    const grid = $("pg-grid");
    grid.replaceChildren(...state.cards.map((card, i) => {
      const el = document.createElement("button");
      el.type = "button";
      el.className = `try-face pg-face ${card.correct ? "right" : "wrong"}`;
      el.setAttribute("aria-expanded", "false");
      const agree = T("model.pg_agreement", { n: card.agreement.votes, total: card.agreement.total, label: E(card.label) });
      el.innerHTML = `<img alt=""><b></b><small class="pg-agree"></small><small class="pg-extra"></small><span class="try-mark"></span>`;
      el.querySelector("img").src = card.image;
      el.querySelector("img").alt = T("model.face_alt", { emotion: E(card.label) });
      el.querySelector("b").textContent = `${E(card.predicted)} · ${card.confidence}%`;
      el.querySelector(".pg-agree").textContent = `FER+ ${agree}`;
      const extra = [];
      if (card.fer2013 !== card.label) extra.push(T("model.pg_fer2013", { label: E(card.fer2013) }));
      if (card.exact_copy) extra.push(T("model.pg_exact_copy"));
      el.querySelector(".pg-extra").textContent = extra.join(" · ");
      el.querySelector(".try-mark").textContent = card.correct ? T("model.correct") : T("model.wrong");
      el.title = T("model.pg_open_details");
      el.addEventListener("click", () => openDetail(i, el));
      return el;
    }));
  }

  function sentence(s) {
    const v = { ...s };
    for (const k of ["main", "partner", "a", "b", "label"]) if (v[k]) v[k] = E(v[k]);
    return T(`model.${s.key}`, v);
  }

  function openDetail(i, button) {
    const card = state.cards[i];
    const panel = $("pg-detail");
    root.querySelectorAll(".pg-face").forEach((b) => b.setAttribute("aria-expanded", "false"));
    if (state.open === i && !panel.hidden) { panel.hidden = true; state.open = null; return; }
    state.open = i;
    button.setAttribute("aria-expanded", "true");
    const bars = Object.entries(card.probabilities).map(([emotion, pct]) => {
      const top = card.top_two.includes(emotion);
      return `<li class="${top ? "pg-top" : ""}"><span class="bar-label">${E(emotion)}</span>`
        + `<span class="bar-track"><span class="bar-fill ${top ? "high" : "medium"}" style="width:${pct}%"></span></span>`
        + `<span class="bar-value">${pct}%</span></li>`;
    }).join("");
    const parts = card.v3
      ? `<span class="chip">${T("model.pg_v3_says", { emotion: E(card.v3.top), pct: card.v3.confidence })}</span>`
        + `<span class="chip">${T("model.pg_v6b_says", { emotion: E(card.v6b.top), pct: card.v6b.confidence })}</span>`
      : "";
    const stressButtons = ["original", "low_light", "bright_light", "low_contrast", "blur", "low_resolution"]
      .map((k) => `<button type="button" class="filter" data-stress="${k}">${T(`model.st_${k}`)}</button>`).join("");
    panel.innerHTML = `
      <div class="pg-detail-head">
        <img class="pg-detail-img" alt="" src="${card.image}">
        <div>
          <div class="kpi-label">${T("model.pg_final")}</div>
          <div class="pg-final"><b>${E(card.predicted)}</b> · ${card.confidence}%
            <span class="pill ${card.correct ? "high" : "low"}">${card.correct ? T("model.correct") : T("model.wrong")}</span></div>
          <div class="chips">${parts}</div>
          <ul class="pg-sentences">${card.sentences.map((s) => `<li>${sentence(s)}</li>`).join("")}</ul>
          <p class="hint">${T("model.pg_agree_note")}</p>
        </div>
        <button type="button" class="btn btn-small btn-light pg-close">${T("model.pg_close_details")}</button>
      </div>
      <div class="kpi-label">${T("model.pg_probs")}</div>
      <ul class="bar-list pg-bars">${bars}</ul>
      <details class="pg-stress">
        <summary>${T("model.st_title")}</summary>
        <p class="hint">${T("model.st_hint")}</p>
        <div class="filters" role="group">${stressButtons}</div>
        <div class="pg-stress-result" aria-live="polite"></div>
        <p class="hint">${root.dataset.pose || ""}</p>
      </details>`;
    panel.hidden = false;
    panel.querySelector(".pg-close").addEventListener("click", () => { panel.hidden = true; state.open = null; button.focus(); });
    panel.querySelectorAll("[data-stress]").forEach((b) => b.addEventListener("click", () => stress(card, b.dataset.stress, panel)));
    panel.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }

  async function stress(card, kind, panel) {
    if (state.busy) return;
    const box = panel.querySelector(".pg-stress-result");
    panel.querySelectorAll("[data-stress]").forEach((b) => b.classList.toggle("active", b.dataset.stress === kind));
    setBusy(true);
    box.textContent = T("model.pg_loading_one");
    try {
      const answer = await call("/api/model/playground/stress", { id: card.id, kind });
      if (!answer) return;
      if (answer.status !== 200 || !answer.data.ok) { box.textContent = problem(answer); return; }
      const r = answer.data.result;
      const side = (title, x) => `<div class="pg-side"><div class="kpi-label">${title}</div><img alt="" src="${x.image}">`
        + `<b>${E(x.predicted)} · ${x.confidence}%</b></div>`;
      const s = { ...r.sentence };
      for (const k of ["a", "b"]) if (s[k]) s[k] = E(s[k]);
      box.innerHTML = `<div class="pg-compare">${side(T("model.st_before"), r.original)}${side(T(`model.st_${r.kind}`), r.changed)}</div>`
        + `<p><b>${T(`model.${r.sentence.key}`, s)}</b></p>`
        + `<p class="hint">${T("model.st_change", { a: E(r.original.predicted), d: (r.confidence_change > 0 ? "+" : "") + r.confidence_change })}</p>`;
    } catch (error) {
      box.textContent = T("model.server_did_not_answer");
    } finally {
      setBusy(false);
    }
  }

  root.querySelectorAll("[data-mode]").forEach((b) => b.addEventListener("click", () => {
    state.mode = b.dataset.mode;
    root.querySelectorAll("[data-mode]").forEach((x) => x.classList.toggle("active", x === b));
  }));
  $("pg-focus").addEventListener("change", (e) => { state.focus = e.target.value; });
  $("pg-new").addEventListener("click", newSamples);
  if (root.dataset.paused === "1") setBusy(false);
})();

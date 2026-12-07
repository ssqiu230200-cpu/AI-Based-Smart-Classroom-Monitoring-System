// ============================================================
// SMART CLASSROOM - AI Model page (Stage C): Model Intelligence tabs, emotion performance, improvement steps,
// clickable "How the AI works" steps. Only shows numbers the server already sent (no request, no model run).
// ============================================================

(() => {
  const $ = (id) => document.getElementById(id);
  const E = (emotion) => T(`common.${emotion}`);
  const pct = (x) => Number(x).toFixed(1);                     // 51.0 stays "51.0", as in the results file

  // ---------- tabs: one panel at a time (click, or arrow keys like normal tabs) ----------
  const tabs = [...document.querySelectorAll('#model-intelligence [role="tab"]')];
  function select(tab) {
    tabs.forEach((t) => {
      const on = t === tab;
      t.classList.toggle("active", on);
      t.setAttribute("aria-selected", on ? "true" : "false");
      t.tabIndex = on ? 0 : -1;
      $(t.getAttribute("aria-controls")).hidden = !on;
    });
  }
  tabs.forEach((tab, i) => {
    tab.addEventListener("click", () => select(tab));
    tab.addEventListener("keydown", (e) => {
      const step = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
      if (!step) return;
      const rtl = document.documentElement.dir === "rtl" ? -1 : 1;     // Kurdish: right-to-left
      const next = tabs[(i + step * rtl + tabs.length) % tabs.length];
      select(next);
      next.focus();
      e.preventDefault();
    });
  });

  // ---------- tab 1: emotion performance (deployed model, verified per-emotion numbers) ----------
  const dataBox = $("perf-data");
  if (dataBox) {
    const perf = JSON.parse(dataBox.textContent);
    const levels = JSON.parse($("perf-bars").dataset.levels || "{}");
    const state = { set: Object.keys(perf.sets)[0], split: "original", emotion: null };

    const current = () => perf.sets[state.set][state.split] || perf.sets[state.set].original;

    function limitation(lim) {
      const v = { ...lim };
      if (v.label) v.label = E(v.label);
      return T(`model.${lim.key}`, v);
    }

    function renderDetail() {
      const box = $("perf-detail");
      const row = current().emotions.find((r) => r.emotion === state.emotion);
      if (!row) { box.innerHTML = `<p class="hint">${T("model.perf_pick")}</p>`; return; }
      const mixups = row.confusions.length
        ? row.confusions.map((c) => T("model.perf_confusion_item", { emotion: E(c.emotion), n: c.count, pct: c.pct }))
          .join(T("common.comma"))
        : T("model.perf_no_confusion");
      box.innerHTML = `
        <div class="perf-detail-head"><b>${E(row.emotion)}</b>
          <span class="pill ${(levels[row.emotion] || "").toLowerCase()}">F1 ${pct(row.f1)}%</span></div>
        <div class="perf-metrics">
          <span><small>${T("model.precision")}</small><b>${pct(row.precision)}%</b></span>
          <span><small>${T("model.recall")}</small><b>${pct(row.recall)}%</b></span>
          <span><small>${T("model.test_faces")}</small><b>${row.count.toLocaleString()}</b></span>
        </div>
        <p><b>${T("model.perf_confusions")}</b> ${mixups}</p>
        <p class="perf-limit"><b>${T("model.perf_limit")}</b> ${limitation(row.limitation)}</p>`;
    }

    function render() {
      const set = current();
      const list = $("perf-bars");
      list.replaceChildren(...set.emotions.map((row) => {
        const li = document.createElement("li");
        const b = document.createElement("button");
        b.type = "button";
        b.className = "perf-row";
        b.setAttribute("aria-pressed", row.emotion === state.emotion ? "true" : "false");
        b.innerHTML = `<span class="bar-label"></span><span class="bar-track"><span class="bar-fill"></span></span>`
          + `<span class="bar-value"></span>`;
        b.querySelector(".bar-label").textContent = E(row.emotion);
        const fill = b.querySelector(".bar-fill");
        fill.classList.add((levels[row.emotion] || "medium").toLowerCase());
        fill.style.width = `${row.f1}%`;
        b.querySelector(".bar-value").textContent = `F1 ${pct(row.f1)}%`;
        b.addEventListener("click", () => { state.emotion = row.emotion; render(); });
        li.append(b);
        return li;
      }));
      $("perf-source").textContent = T("model.perf_source", {
        model: perf.model, dataset: state.set === "ferplus" ? "FER+" : "RAF-DB",
        split: state.split === "removed" && perf.sets[state.set].removed ? T("model.perf_removed") : T("model.card_original"),
        n: set.count.toLocaleString(), acc: set.accuracy, f: set.macro_f1, source: perf.source, date: perf.date || "",
      });
      renderDetail();
    }

    document.querySelectorAll("[data-perf-set]").forEach((b) => b.addEventListener("click", () => {
      state.set = b.dataset.perfSet;
      document.querySelectorAll("[data-perf-set]").forEach((x) => x.classList.toggle("active", x === b));
      render();
    }));
    document.querySelectorAll("[data-perf-split]").forEach((b) => b.addEventListener("click", () => {
      state.split = b.dataset.perfSplit;
      document.querySelectorAll("[data-perf-split]").forEach((x) => x.classList.toggle("active", x === b));
      render();
    }));
    render();
  }

  // ---------- tab 2: previous vs current, one step at a time ----------
  document.querySelectorAll("[data-step]").forEach((b) => b.addEventListener("click", () => {
    document.querySelectorAll("[data-step]").forEach((x) => x.classList.toggle("active", x === b));
    document.querySelectorAll("[data-step-panel]").forEach((p) => { p.hidden = p.dataset.stepPanel !== b.dataset.step; });
  }));

  // ---------- How the AI works: click a step to see what it does ----------
  document.querySelectorAll(".pipe-step").forEach((b) => b.addEventListener("click", () => {
    const open = b.getAttribute("aria-expanded") !== "true";
    b.setAttribute("aria-expanded", open ? "true" : "false");
    b.parentElement.querySelector(".pipe-detail").hidden = !open;
  }));
})();

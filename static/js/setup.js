// ============================================================
// SMART CLASSROOM - "Setup" tab (2026-11-24): the AI Model / Camera sub-tabs and the LAN switch.
// The sub-tab is kept in the address (#model / #camera), so old links to the Camera setup page open "Camera".
// ============================================================

(function () {
  const buttons = document.querySelectorAll("[data-subtab]");
  const panels = document.querySelectorAll("[data-subtab-panel]");

  function show(name) {
    if (![...buttons].some((b) => b.dataset.subtab === name)) name = "model";
    buttons.forEach((b) => {
      const on = b.dataset.subtab === name;
      b.classList.toggle("active", on);
      b.setAttribute("aria-selected", on ? "true" : "false");
    });
    panels.forEach((p) => { p.hidden = p.dataset.subtabPanel !== name; });
  }

  buttons.forEach((b) => b.addEventListener("click", () => {
    history.replaceState(null, "", `#${b.dataset.subtab}`);
    show(b.dataset.subtab);
  }));
  show(location.hash.slice(1) || "model");

  // LAN mode (head of department only): saved now, used at the next start
  const lan = document.getElementById("lan-switch");
  if (lan) lan.addEventListener("change", async (event) => {
    const response = await fetch("/api/lan", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Requested-With": "fetch" },
      body: JSON.stringify({ on: event.target.checked }),
    });
    if (response.ok) {
      const answer = await response.json();
      document.getElementById("lan-message").hidden = !answer.restart_needed;
    }
  });
})();

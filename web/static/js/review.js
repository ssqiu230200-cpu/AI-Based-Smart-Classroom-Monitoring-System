// ============================================================
// SMART CLASSROOM - Review captures + Accepted cases (critical emotion capture)
//   Show            loads the sharp photo (the server logs it and adds a watermark)
//   Yes / No        keyboard Y / N answer the first card that still waits for a review
//   Delete now      in the small ... menu
//   Feedback given  (Accepted cases, head of department)
// Photos: no right-click, no dragging, never saved by the browser (server: no-store).
// After CAPTURE_IDLE_MINUTES without activity the page locks itself (password again).
// ============================================================

const $ = (id) => document.getElementById(id);

async function post(url, body) {
  const response = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Requested-With": "fetch" },
    body: JSON.stringify(body || {}),
  });
  if (response.status === 401) { location.href = "/login"; return null; }
  const data = await response.json().catch(() => ({ ok: false, message: T("common.server_not_reachable") }));
  if (data.locked) { location.reload(); return null; }            // password needed again
  return data;
}

function say(ok, text) {
  const box = $("review-message");
  box.className = `message ${ok ? "ok" : "error"}`;
  box.textContent = text;
  box.hidden = false;
}

// ---------------- protect the photos ----------------

document.querySelectorAll(".protected").forEach((box) => {
  box.addEventListener("contextmenu", (event) => event.preventDefault());     // no "Save image as..."
  box.addEventListener("dragstart", (event) => event.preventDefault());
});

document.querySelectorAll(".show-btn").forEach((button) => {
  button.addEventListener("click", () => {
    const card = button.closest("[data-id]");          // a capture card, or a row of the head's status table
    const image = card.querySelector("img");
    image.src = `/captures/${card.dataset.id}/photo?show=1&t=${Date.now()}`;   // logged by the server
    image.classList.add("shown");
    button.remove();
    resetIdle();
  });
});

// ---------------- Yes / No / Delete now ----------------

function setStatus(card, status) {
  card.dataset.status = status;
  card.classList.remove("is-pending");
  const pill = card.querySelector(".capture-status");
  if (pill) {
    pill.textContent = T(`capture.status_${status}`);
    pill.className = `pill capture-status ${status === "accepted" ? "high" : ""}`;
  }
  card.querySelectorAll("[data-answer]").forEach((button) => button.remove());
  if (status !== "accepted") {                                   // the photo is gone
    const photo = card.querySelector(".capture-photo");
    photo.innerHTML = `<span class="capture-no-photo"></span>`;
    photo.querySelector("span").textContent = T("capture.photo_deleted");
    const menu = card.querySelector(".capture-menu");
    if (menu) menu.remove();
    const days = card.querySelector(".capture-info .hint");
    if (days) days.remove();
  }
}

async function answer(card, value) {
  const result = await post(`/api/captures/${card.dataset.id}/review`, { answer: value });
  if (!result) return;
  if (result.ok) setStatus(card, result.status);
  say(result.ok, result.message);
  updateBadge(-1);
  const next = document.querySelector(".capture-card.is-pending");
  if (next) next.focus();
}

function updateBadge(change) {
  const badge = $("capture-badge");
  if (!badge) return;
  const value = Math.max(0, Number(badge.textContent) + change);
  badge.textContent = value;
  badge.hidden = value === 0;
}

document.querySelectorAll("[data-answer]").forEach((button) => {
  button.addEventListener("click", () => answer(button.closest(".capture-card"), button.dataset.answer));
});

document.querySelectorAll(".delete-now").forEach((button) => {
  button.addEventListener("click", async () => {
    const card = button.closest(".capture-card");
    const wasPending = card.dataset.status === "pending";
    const result = await post(`/api/captures/${card.dataset.id}/delete`);
    if (!result) return;
    if (result.ok) {
      setStatus(card, result.status);
      if (wasPending) updateBadge(-1);
    }
    say(result.ok, result.message);
  });
});

// Keyboard: Y = Yes, correct · N = No, wrong (the focused card, else the first one still pending)
document.addEventListener("keydown", (event) => {
  if (event.target.closest("input, select, textarea") || event.ctrlKey || event.metaKey || event.altKey) return;
  const key = event.key.toLowerCase();
  if (key !== "y" && key !== "n") return;
  const focused = document.activeElement && document.activeElement.closest(".capture-card.is-pending");
  const card = focused || document.querySelector(".capture-card.is-pending");
  if (card) answer(card, key === "y" ? "yes" : "no");
});

// ---------------- Accepted cases: Feedback given ----------------

document.querySelectorAll(".feedback-given").forEach((box) => {
  box.addEventListener("change", async () => {
    const card = box.closest("[data-id]");             // a row of the head of department's status table
    const result = await post(`/api/captures/${card.dataset.id}/feedback`, { given: box.checked });
    if (result && !result.ok) { box.checked = !box.checked; say(false, result.message); }
  });
});

// ---------------- lock after a few minutes without activity ----------------

let idleTimer = null;
function resetIdle() {
  clearTimeout(idleTimer);
  idleTimer = setTimeout(() => location.reload(), CAPTURE_IDLE_MINUTES * 60 * 1000);   // -> password page
}
["click", "keydown", "scroll"].forEach((name) => document.addEventListener(name, resetIdle, { passive: true }));
resetIdle();

const first = document.querySelector(".capture-card.is-pending");
if (first) first.focus();

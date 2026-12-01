// ============================================================
// SMART CLASSROOM - Observer page (upgrade Step D)
// Every round (2 minutes) the observer rates each visible student High / Medium / Low.
// Only the anonymous ID, the observer code and the level are sent - the system's own answer
// is saved by the server and never shown here (so the observer is not influenced).
// ============================================================

const $ = (id) => document.getElementById(id);
const LEVELS = ["High", "Medium", "Low"];
let observer = "O1";
try { observer = localStorage.getItem("observer_code") || "O1"; } catch (error) { /* private window */ }
$("observer-code").value = observer;

async function post(url, body) {
  const response = await fetch(url, {
    method: "POST", headers: { "Content-Type": "application/json", "X-Requested-With": "fetch" },
    body: JSON.stringify(body),
  });
  if (response.status === 401) { location.href = "/login"; return null; }
  return response.json();
}

function showMessage(text) {
  $("observer-message").className = "message error";
  $("observer-message").textContent = text;
  $("observer-message").hidden = !text;
}

function row(id, rated) {
  const item = document.createElement("li");
  item.className = "student observer-row";
  item.innerHTML = `<span class="student-id"></span><span class="filters"></span>`;
  item.querySelector(".student-id").textContent = id;
  LEVELS.forEach((level) => {
    const button = document.createElement("button");
    button.type = "button";
    button.className = `filter${rated === level ? " active" : ""}`;
    button.textContent = T(`common.${level.toLowerCase()}`);
    button.addEventListener("click", async () => {
      const result = await post("/api/evaluation/observe", { observer, anon_id: id, rating: level });
      if (!result) return;
      showMessage(result.ok ? "" : result.message);
      refresh();
    });
    item.querySelector(".filters").append(button);
  });
  return item;
}

async function refresh() {
  try {
    const response = await fetch(`/api/evaluation/observe/status?observer=${observer}`, { cache: "no-store" });
    if (response.status === 401) { location.href = "/login"; return; }
    const data = await response.json();
    $("observer-no-lesson").hidden = data.running;
    $("observer-main").hidden = !data.running;
    if (!data.running) return;
    const camera = $("observer-camera");
    if (camera && !camera.getAttribute("src")) camera.src = "/video_feed";
    $("observer-round").textContent = `· ${T("obs.round_n_left", { n: data.round, s: data.seconds_left })}`;
    $("observer-neutral").checked = data.neutral;
    const rated = Object.keys(data.rated).filter((id) => data.students.includes(id)).length;
    $("observer-count").textContent = T("obs.rated_n_of_total", { n: rated, total: data.students.length });
    $("observer-list").replaceChildren(...data.students.map((id) => row(id, data.rated[id])));
  } catch (error) { /* try again next time */ }
}

$("observer-code").addEventListener("change", (event) => {
  observer = event.target.value;
  try { localStorage.setItem("observer_code", observer); } catch (error) { /* private window */ }
  refresh();
});
$("observer-neutral").addEventListener("change", async (event) => {
  await post("/api/evaluation/neutral-view", { on: event.target.checked });
});

refresh();
const refreshTimer = setInterval(refresh, 2000);
// Speed (Part 3): leaving the page closes the video stream at once (the next page is never kept waiting)
window.addEventListener("pagehide", () => {
  clearInterval(refreshTimer);
  const camera = $("observer-camera");
  if (camera) camera.removeAttribute("src");
});

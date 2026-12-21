// ============================================================
// SMART CLASSROOM - AI Model page: "Try the model"
// Asks the server to classify random FER2013 test faces with the real CNN
// and shows each face with the true and the predicted emotion.
// ============================================================

const $ = (id) => document.getElementById(id);
const emotionName = (emotion) => T(`common.${emotion}`);      // "sad" -> "Sad" / "خەمبار" / "Sedih"
let tried = 0;
let right = 0;

async function tryModel() {
  const button = $("try-btn");
  if (!button) return;                        // no results yet: no button
  button.disabled = true;
  button.textContent = tried ? T("model.classifying") : T("model.loading_my_model_first_time_up");
  try {
    const response = await fetch("/api/model/try", {
      method: "POST", headers: { "Content-Type": "application/json", "X-Requested-With": "fetch" }, body: "{}",
    });
    if (response.status === 401) { location.href = "/login"; return; }
    const data = await response.json();
    if (!data.ok) { $("try-score").textContent = data.message; return; }
    tried += data.faces.length;
    right += data.correct;
    // data.model = which model answered ("v3 + v4b" = the live mix, the same as on the Live Monitor)
    $("try-score").textContent = `${data.model ? data.model + " · " : ""}`
      + `${T("model.this_round_n_of_total_correct", { n: data.correct, total: data.faces.length })} · `
      + T("model.all_rounds", { n: right, total: tried, pct: Math.round(100 * right / tried) });
    $("try-grid").replaceChildren(...data.faces.map(faceCard));
  } catch (error) {
    $("try-score").textContent = T("model.server_did_not_answer");
  } finally {
    button.disabled = false;
    button.textContent = T("model.classify_new_faces");
  }
}

function faceCard(face) {
  const card = document.createElement("div");
  card.className = `try-face ${face.correct ? "right" : "wrong"}`;
  card.innerHTML = `<img alt=""><b></b><small></small><span class="try-mark"></span>`;
  card.querySelector("img").src = face.image;
  card.querySelector("img").alt = T("model.face_alt", { emotion: emotionName(face.true) });
  card.querySelector("b").textContent = `${emotionName(face.predicted)} · ${face.confidence}%`;
  card.querySelector("small").textContent = `${T("model.true_emotion", { emotion: emotionName(face.true) })} · `
    + face.top3.slice(1).map((t) => `${emotionName(t.emotion)} ${t.pct}%`).join(T("common.comma"));
  card.querySelector(".try-mark").textContent = face.correct ? T("model.correct") : T("model.wrong");
  return card;
}

if ($("try-btn")) $("try-btn").addEventListener("click", tryModel);

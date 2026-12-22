// Manage teachers page (/manage, head of department only): add a teacher, add a class, and the per-class
// "Capture allowed" switch. Moved out of templates/manage_teachers.html in v1.3.0 (same behaviour).
// v1.4.3 (the iPad problem):
//   - EVERY answer is shown: also "your sign-in has ended", a lost Wi-Fi connection or an error page
//     (before, those showed an empty box, so the button looked as if it did nothing)
//   - a button is disabled while its request runs (no double accounts from a double tap)
//   - after a change the lists are read again from the server WITHOUT reloading the page, so the message stays
//     and the new teacher is at once in the table, the Add class list and the Edit window
//   - Edit (name, email, classes: assign an existing one, create and assign a new one, edit, remove) and Delete
const $id = (id) => document.getElementById(id);
const value = (id) => $id(id).value;

function showMessage(box, ok, text) {
  box.className = `message ${ok ? "ok" : "error"}`;
  box.textContent = text;
  box.hidden = false;
  if (box.id === "manage-message") box.scrollIntoView({ block: "nearest", behavior: "smooth" });
}

// One request; returns the answer as {ok, message, ...} - never throws
async function post(url, body) {
  let response;
  try {
    response = await fetch(url, {
      method: "POST", credentials: "same-origin", cache: "no-store",
      headers: { "Content-Type": "application/json", "X-Requested-With": "fetch" },
      body: JSON.stringify(body),
    });
  } catch (error) {
    return { ok: false, message: T("manage.could_not_reach_the_dashboard") };
  }
  let result = null;
  try { result = await response.json(); } catch (error) { result = null; }
  if (response.status === 401 || (result && result.signed_out)) {
    return { ok: false, signed_out: true, message: (result && result.message) || T("manage.sign_in_again") };
  }
  if (!result || typeof result.message !== "string") {
    return { ok: false, message: T("manage.the_dashboard_answered_error", { code: response.status }) };
  }
  return result;
}

// Sends, shows the answer, reads the lists again when it worked
async function send(url, body, { box = $id("manage-message"), button = null, after = null } = {}) {
  if (button) button.disabled = true;
  const result = await post(url, body);
  showMessage(box, result.ok, result.message);
  if (result.signed_out) setTimeout(() => { location.href = "/login?next=/manage"; }, 2500);
  if (result.ok) {
    await refreshLists();
    if (after) after(result);
  }
  if (button) button.disabled = false;
  return result;
}

// ---------------- the lists, always from the server (SQLite) ----------------
let DATA = JSON.parse($id("manage-data").textContent);

async function refreshLists() {
  try {
    const response = await fetch(location.pathname, { credentials: "same-origin", cache: "no-store" });
    if (!response.ok) return;
    const page = new DOMParser().parseFromString(await response.text(), "text/html");
    for (const id of ["c-teacher", "people-card"]) {
      const fresh = page.getElementById(id);
      if (fresh && $id(id)) $id(id).innerHTML = fresh.innerHTML;
    }
    const data = page.getElementById("manage-data");
    if (data) DATA = JSON.parse(data.textContent);
    if (editing !== null) fillEdit();
  } catch (error) { /* the message already says what happened; the next visit shows the lists */ }
}

// ---------------- Add a teacher / Add a class ----------------
$id("user-form").addEventListener("submit", (e) => {
  e.preventDefault();
  const email = window.normalEmail ? window.normalEmail(value("u-email")) : value("u-email");
  send("/api/users", { name: value("u-name"), email, password: value("u-password"), role: value("u-role") },
       { button: $id("user-submit"), after: () => $id("user-form").reset() });
});
$id("class-form").addEventListener("submit", (e) => {
  e.preventDefault();
  send("/api/classes", { teacher_id: Number(value("c-teacher")), course_code: value("c-code"),
                         course_name: value("c-name"), room: value("c-room") },
       { button: $id("class-submit"), after: () => { ["c-code", "c-name", "c-room"].forEach((id) => { $id(id).value = ""; }); } });
});

// ---------------- Capture allowed (per class; the same class can appear for several teachers) ----------------
document.addEventListener("change", async (event) => {
  const box = event.target.closest("[data-class-capture]");
  if (!box) return;
  const result = await post(`/api/capture/class/${box.dataset.classCapture}`, { allowed: box.checked });
  if (result.ok === false) {
    box.checked = !box.checked;
    showMessage($id("manage-message"), false, result.message);
  }
  document.querySelectorAll(`[data-class-capture="${box.dataset.classCapture}"]`).forEach((other) => { other.checked = box.checked; });
});

// ---------------- Delete ----------------
document.addEventListener("click", (event) => {
  const button = event.target.closest("[data-delete-user]");
  if (!button) return;
  const user = DATA.users.find((u) => u.id === Number(button.dataset.deleteUser));
  if (!user) return;
  if (!window.confirm(T("manage.confirm_delete_account", { name: user.name }))) return;
  send(`/api/users/${user.id}/delete`, {}, { button });
});

// ---------------- Edit window ----------------
const dialog = $id("edit-dialog");
let editing = null;                 // id of the account in the Edit window
let editingClass = null;            // id of the class whose code / name / room is being changed

function openDialog() {
  if (typeof dialog.showModal === "function") dialog.showModal();
  else dialog.setAttribute("open", "");            // older iPad Safari: no showModal, still usable
}
function closeDialog() {
  if (typeof dialog.close === "function") dialog.close(); else dialog.removeAttribute("open");
  editing = null;
  editingClass = null;
}

function classText(c) {
  return `${c.course_code} · ${c.course_name}${c.room ? ` · ${c.room}` : ""}`;
}

function fillEdit() {
  const user = DATA.users.find((u) => u.id === editing);
  if (!user) { closeDialog(); return; }
  $id("edit-title").textContent = `${T("manage.edit_account")}: ${user.name}`;
  if (document.activeElement !== $id("e-name")) $id("e-name").value = user.name;
  if (document.activeElement !== $id("e-email")) $id("e-email").value = user.email;
  $id("edit-classes").hidden = user.role !== "Teacher";          // a Viewer does not teach
  const mine = new Set(DATA.links.filter(([, t]) => t === user.id).map(([c]) => c));
  const list = $id("e-class-list");
  list.replaceChildren();
  DATA.classes.filter((c) => mine.has(c.id)).forEach((c) => {
    const item = document.createElement("li");
    const label = document.createElement("span");
    label.textContent = classText(c);
    const edit = document.createElement("button");
    edit.type = "button"; edit.className = "btn btn-small btn-ghost"; edit.dataset.editClass = c.id;
    edit.textContent = T("manage.edit");
    const remove = document.createElement("button");
    remove.type = "button"; remove.className = "btn btn-small btn-stop"; remove.dataset.removeClass = c.id;
    remove.textContent = T("manage.remove");
    item.append(label, edit, remove);
    list.append(item);
  });
  $id("e-no-class").hidden = mine.size > 0;
  const choose = $id("e-assign");
  choose.replaceChildren();
  const others = DATA.classes.filter((c) => !mine.has(c.id));
  others.forEach((c) => choose.append(new Option(classText(c), c.id)));
  if (!others.length) choose.append(new Option(T("manage.every_class_is_assigned"), ""));
  choose.disabled = $id("assign-btn").disabled = !others.length;
}

document.addEventListener("click", (event) => {
  const button = event.target.closest("[data-edit-user]");
  if (!button) return;
  editing = Number(button.dataset.editUser);
  editingClass = null;
  $id("class-edit-form").hidden = true;
  $id("edit-message").hidden = true;
  fillEdit();
  openDialog();
});
$id("edit-close").addEventListener("click", closeDialog);

const inEdit = { box: $id("edit-message") };
$id("edit-form").addEventListener("submit", (e) => {
  e.preventDefault();
  send(`/api/users/${editing}`, { name: value("e-name"), email: window.normalEmail(value("e-email")) },
       { ...inEdit, button: $id("edit-save") });
});
$id("assign-form").addEventListener("submit", (e) => {
  e.preventDefault();
  if (!value("e-assign")) return;
  send(`/api/classes/${value("e-assign")}/teachers`, { teacher_id: editing, assigned: true },
       { ...inEdit, button: $id("assign-btn") });
});
$id("new-class-form").addEventListener("submit", (e) => {
  e.preventDefault();
  send("/api/classes", { teacher_id: editing, course_code: value("n-code"), course_name: value("n-name"), room: value("n-room") },
       { ...inEdit, button: e.submitter || null, after: () => $id("new-class-form").reset() });
});
$id("e-class-list").addEventListener("click", (event) => {
  const remove = event.target.closest("[data-remove-class]");
  const edit = event.target.closest("[data-edit-class]");
  if (remove) {
    const c = DATA.classes.find((x) => x.id === Number(remove.dataset.removeClass));
    if (!c || !window.confirm(T("manage.confirm_remove_class", { code: c.course_code }))) return;
    send(`/api/classes/${c.id}/teachers`, { teacher_id: editing, assigned: false }, { ...inEdit, button: remove });
  } else if (edit) {
    const c = DATA.classes.find((x) => x.id === Number(edit.dataset.editClass));
    if (!c) return;
    editingClass = c.id;
    $id("ce-code").value = c.course_code; $id("ce-name").value = c.course_name; $id("ce-room").value = c.room || "";
    $id("class-edit-form").hidden = false;
    $id("ce-code").focus();
  }
});
$id("ce-cancel").addEventListener("click", () => { $id("class-edit-form").hidden = true; editingClass = null; });
$id("class-edit-form").addEventListener("submit", (e) => {
  e.preventDefault();
  send(`/api/classes/${editingClass}`, { course_code: value("ce-code"), course_name: value("ce-name"), room: value("ce-room") },
       { ...inEdit, button: e.submitter || null, after: () => { $id("class-edit-form").hidden = true; } });
});

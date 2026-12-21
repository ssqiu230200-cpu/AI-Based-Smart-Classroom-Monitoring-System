// Manage teachers page (/manage, head of department only): add a teacher, add a class, and the per-class
// "Capture allowed" switch. Moved out of templates/manage_teachers.html in v1.3.0 (same behaviour).
async function send(url, body) {
  const response = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Requested-With": "fetch" },
    body: JSON.stringify(body),
  });
  const result = await response.json();
  const message = document.getElementById("manage-message");
  message.className = `message ${result.ok ? "ok" : "error"}`;
  message.textContent = result.message;
  message.hidden = false;
  if (result.ok) setTimeout(() => location.reload(), 900);       // show the new row in the table
}
const value = (id) => document.getElementById(id).value;
document.getElementById("user-form").addEventListener("submit", (e) => {
  e.preventDefault();
  send("/api/users", { name: value("u-name"), email: value("u-email"), password: value("u-password"), role: value("u-role") });
});
// Critical emotion capture: per-class "Capture allowed" (saved at once, logged; same setting as Settings & Help)
document.querySelectorAll("[data-class-capture]").forEach((box) => {
  box.addEventListener("change", async () => {
    const response = await fetch(`/api/capture/class/${box.dataset.classCapture}`, {
      method: "POST", headers: { "Content-Type": "application/json", "X-Requested-With": "fetch" },
      body: JSON.stringify({ allowed: box.checked }),
    });
    if (!response.ok) box.checked = !box.checked;
  });
});
document.getElementById("class-form").addEventListener("submit", (e) => {
  e.preventDefault();
  send("/api/classes", { teacher_id: Number(value("c-teacher")), course_code: value("c-code"),
                         course_name: value("c-name"), room: value("c-room") });
});

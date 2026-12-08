// System health page, PORTABLE presentation edition only: "Delete demo data" removes every lesson of the
// presentation database (accounts and settings stay) after a confirmation. v1.3.0.
(() => {
  const card = document.getElementById("demo-data");
  const button = document.getElementById("demo-delete");
  if (!card || !button) return;
  button.addEventListener("click", async () => {
    const count = Number(card.dataset.count || 0);
    if (!window.confirm(T("health.demo_confirm", { n: count }))) return;          // the confirmation step
    const response = await fetch("/api/presentation/clear", {
      method: "POST", headers: { "Content-Type": "application/json", "X-Requested-With": "fetch" },
      body: JSON.stringify({ confirm: "DELETE" }),
    });
    const result = await response.json().catch(() => ({}));
    const message = document.getElementById("demo-message");
    message.textContent = result.message || "";
    message.hidden = false;
    if (result.ok) {
      card.dataset.count = "0";
      document.getElementById("demo-count").textContent = T("health.demo_count", { n: 0 });
      button.disabled = true;
    }
  });
})();

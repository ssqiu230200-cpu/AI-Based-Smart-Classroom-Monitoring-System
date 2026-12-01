// ============================================================
// SMART CLASSROOM - Lesson report (Part 1 E)
// Quick question buttons: the answers were made by the server from this lesson's numbers
// (offline, no AI) - a click only shows the answer. "Export as PDF" opens the print window
// (choose "Save as PDF"); the print layout hides the sidebar and the buttons.
// ============================================================

(function () {
  const answer = document.getElementById("quick-answer");
  document.querySelectorAll(".ta-questions button").forEach((button) => {
    button.addEventListener("click", () => {
      document.querySelectorAll(".ta-questions button").forEach((b) => b.classList.remove("active"));
      button.classList.add("active");
      answer.textContent = button.dataset.answer;
      answer.hidden = false;
    });
  });
  const pdf = document.getElementById("export-pdf");
  if (pdf) pdf.addEventListener("click", () => window.print());
})();

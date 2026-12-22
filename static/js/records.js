// ============================================================
// SMART CLASSROOM - Records page (Part 1 D)
// Click a column title = sort by it (again = the other way). Click a row = open its lesson report.
// The table itself comes from the server (numbers only); nothing is loaded here.
// ============================================================

(function () {
  const table = document.getElementById("records-table");
  if (!table) return;
  const body = table.tBodies[0];
  let sortedBy = null, ascending = true;

  function cellValue(row, index, kind) {
    const cell = row.cells[index];
    const value = cell.dataset.value !== undefined ? cell.dataset.value : cell.textContent.trim();
    return kind === "number" || kind === "date" ? parseFloat(value) || 0 : value.toLowerCase();
  }

  table.querySelectorAll("th[data-sort]").forEach((th, index) => {
    th.classList.add("ta-sortable");
    th.addEventListener("click", () => {
      ascending = sortedBy === index ? !ascending : true;
      sortedBy = index;
      const kind = th.dataset.sort;
      const rows = [...body.querySelectorAll("tr.ta-row")];
      rows.sort((a, b) => {
        const x = cellValue(a, index, kind), y = cellValue(b, index, kind);
        return (x < y ? -1 : x > y ? 1 : 0) * (ascending ? 1 : -1);
      });
      rows.forEach((row) => body.appendChild(row));
      table.querySelectorAll("th").forEach((h) => h.removeAttribute("aria-sort"));
      th.setAttribute("aria-sort", ascending ? "ascending" : "descending");
    });
  });

  body.addEventListener("click", (event) => {
    const row = event.target.closest("tr.ta-row");
    if (row && !event.target.closest("a")) location.href = row.dataset.href;
  });
  body.addEventListener("keydown", (event) => {
    const row = event.target.closest("tr.ta-row");
    if (row && event.key === "Enter") location.href = row.dataset.href;
  });
})();

// v1.4.4: when the table is wider than the screen (iPad, phone) it scrolls sideways - then a hint says so
(function () {
  const table = document.getElementById("records-table");
  const wrap = table && table.closest(".table-wrap");
  const hint = document.querySelector(".table-hint");
  if (!wrap || !hint) return;
  const show = () => { hint.style.display = wrap.scrollWidth > wrap.clientWidth + 1 ? "block" : "none"; };
  show();
  window.addEventListener("resize", show);
})();

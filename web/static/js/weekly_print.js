// Weekly report print page (/reports/weekly/print): opens the print window shortly after the page has loaded,
// and the "Print / Save as PDF" button opens it again. Moved out of weekly_print.html in v1.3.0 (same behaviour).
window.addEventListener("load", () => setTimeout(() => window.print(), 400));
document.getElementById("print-again").addEventListener("click", () => window.print());

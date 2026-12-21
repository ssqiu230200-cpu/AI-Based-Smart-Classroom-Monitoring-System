// Cookie notice (every page): "OK" remembers for one year that the notice was seen and removes it.
// Moved out of templates/_cookie_notice.html in v1.3.0 (same behaviour).
document.getElementById("cookie-ok").addEventListener("click", () => {
  document.cookie = "cookie_notice=ok; max-age=31536000; path=/; SameSite=Lax";
  document.getElementById("cookie-notice").remove();
});

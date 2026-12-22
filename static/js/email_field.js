// ============================================================
// SMART CLASSROOM - email fields on iPad / iPhone (v1.4.3)
// A Kurdish or Arabic keyboard can type characters that LOOK like the email but are different (٧ instead of 7,
// a full-width ＠, an Arabic full stop, invisible direction marks, a space from autofill). Safari then says
// "Enter an email address" and the form is never sent. This file cleans every <input data-email-field> the
// same way as the server (database/db.py normal_email) BEFORE the browser checks it. The browser's own email
// check (type="email", required) stays on.
// ============================================================
(function () {
  const DOTS = { "\u06d4": ".", "\u066b": ".", "\u3002": ".", "\uff0e": ".", "\u2024": "." };
  const INVISIBLE = /[\s\u00ad\u061c\u180e\u200b-\u200f\u202a-\u202e\u2060-\u2064\u2066-\u206f\ufeff]/gu;

  function normalEmail(text) {
    let value = String(text || "").normalize("NFKC");                  // full-width ＠ ａ -> @ a
    value = value.replace(/[\u06d4\u066b\u3002\uff0e\u2024]/g, (ch) => DOTS[ch]);
    value = value.replace(/\p{Nd}/gu, (ch) => {                        // any digit (٧ ۷ ७ ...) -> 7
      for (const zero of [0x30, 0x660, 0x6f0, 0x966, 0x9e6, 0xff10]) {
        const n = ch.codePointAt(0) - zero;
        if (n >= 0 && n <= 9) return String(n);
      }
      return ch;
    });
    return value.replace(INVISIBLE, "").toLowerCase();
  }

  // The email rule of the browser (type="email"); a character outside it is named in the message, so the
  // teacher knows WHAT to change (Safari only says "Enter an email address")
  const ALLOWED = /[A-Za-z0-9.!#$%&'*+/=?^_`{|}~@-]/;

  function clean(field) {
    const value = normalEmail(field.value);
    if (value !== field.value) field.value = value;
    field.setCustomValidity("");
    if (field.value && field.validity.typeMismatch) {
      const odd = [...new Set([...field.value].filter((ch) => !ALLOWED.test(ch)))];
      const text = odd.length ? (field.dataset.msgKeyboard || "This email contains a character that is not allowed: {text}. "
                                 + "Switch the keyboard to English and type it again.").replace("{text}", odd.join(" "))
                              : (field.dataset.msgFormat || "Check the email: it needs one @ and a domain, for example "
                                 + "name@university.edu.");
      field.setCustomValidity(text);
    }
  }

  document.querySelectorAll("input[data-email-field]").forEach((field) => {
    // typing, autofill (Safari fills without an "input" event on some versions) and paste
    ["input", "change", "blur"].forEach((name) => field.addEventListener(name, () => clean(field)));
    const form = field.form;
    if (!form) return;
    // the button press comes BEFORE the browser's own check -> the check sees the clean text
    form.querySelectorAll("button[type=submit], input[type=submit]").forEach((button) => {
      button.addEventListener("click", () => clean(field));
      button.addEventListener("touchend", () => clean(field), { passive: true });
    });
    form.addEventListener("submit", () => clean(field));
  });
  window.normalEmail = normalEmail;                                    // used by manage_teachers.js
})();

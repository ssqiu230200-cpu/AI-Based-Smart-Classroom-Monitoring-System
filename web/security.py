# ============================================================
# SMART CLASSROOM - Security for a university dashboard
#   secret_key()        random key that signs the login cookie (kept in instance/, not in the code)
#   csrf_token()        hidden token in every form, so other websites cannot send forms as the teacher
#   LoginLimiter        locks an account for a few minutes after too many wrong passwords
#   SECURITY_HEADERS    browser rules: no framing, no other scripts, no sniffing, no camera/mic access
# ============================================================

import hmac
import os
import secrets
import threading
import time

from flask import abort, request, session

import config


def secret_key():
    """The key that signs the login cookie: from the environment, or a random one saved once in a file."""
    if config.SECRET_KEY:
        return config.SECRET_KEY
    if os.path.exists(config.SECRET_KEY_FILE):
        with open(config.SECRET_KEY_FILE) as f:
            return f.read().strip()
    os.makedirs(os.path.dirname(config.SECRET_KEY_FILE), exist_ok=True)
    key = secrets.token_hex(32)                  # 256 random bits - impossible to guess
    with open(config.SECRET_KEY_FILE, "w") as f:
        f.write(key)
    return key


# ---------------- CSRF protection for normal forms ----------------
# (API buttons are protected by the X-Requested-With header in app.py)

def csrf_token():
    """A random token stored in the (signed) session and put in every form as a hidden field."""
    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_urlsafe(32)
    return session["csrf_token"]


FORM_EXPIRED = "The form expired or did not come from this dashboard. Please reload the page."


def check_csrf():
    """Stops a form that does not carry the right token (it came from another website)."""
    sent = request.form.get("csrf_token", "")
    expected = session.get("csrf_token", "")
    if not sent or not expected or not hmac.compare_digest(sent, expected):
        abort(400, description=FORM_EXPIRED)


# ---------------- password rules ----------------

def password_problem(password, email=""):
    """None if the password is strong enough, otherwise what is wrong (shown to the user)."""
    if len(password) < config.MIN_PASSWORD_LENGTH:
        return f"The password must have at least {config.MIN_PASSWORD_LENGTH} characters."
    if not any(c.isalpha() for c in password) or not any(c.isdigit() for c in password):
        return "The password must contain letters and at least one number."
    if email and password.lower() == email.strip().lower():
        return "The password must not be the same as the email."
    return None


# ---------------- too many wrong passwords ----------------

class LoginLimiter:
    """After MAX_LOGIN_ATTEMPTS wrong passwords for the same email (or from the same computer)
    within LOCKOUT_MINUTES, further attempts are refused until the time is over."""

    def __init__(self):
        self.lock = threading.Lock()
        self.failures = {}          # key -> list of times of wrong passwords

    def reset(self):
        with self.lock:
            self.failures.clear()

    def _recent(self, key, now):
        window = config.LOCKOUT_MINUTES * 60
        times = [t for t in self.failures.get(key, []) if now - t < window]
        self.failures[key] = times
        return times

    def seconds_locked(self, email, address):
        """0 if the login may be tried, otherwise how many seconds the lock still lasts.
        One email: MAX_LOGIN_ATTEMPTS tries. One computer (trying many emails): 4 times as many."""
        now = time.time()
        with self.lock:
            longest = 0
            for key, limit in ((f"email:{email.strip().lower()}", config.MAX_LOGIN_ATTEMPTS),
                               (f"ip:{address}", config.MAX_LOGIN_ATTEMPTS * 4)):
                times = self._recent(key, now)
                if len(times) >= limit:
                    longest = max(longest, config.LOCKOUT_MINUTES * 60 - (now - times[0]))
            return int(longest) + (1 if longest else 0)

    def failed(self, email, address):
        now = time.time()
        with self.lock:
            for key in (f"email:{email.strip().lower()}", f"ip:{address}"):
                self._recent(key, now).append(now)

    def succeeded(self, email):
        with self.lock:
            self.failures.pop(f"email:{email.strip().lower()}", None)


login_limiter = LoginLimiter()


# ---------------- browser security headers ----------------

SECURITY_HEADERS = {
    # Only our own scripts/styles + Google Fonts; no other websites can run code in the dashboard
    "Content-Security-Policy": (
        "default-src 'self'; script-src 'self' 'unsafe-inline'; "
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src 'self' https://fonts.gstatic.com; "
        "img-src 'self' data: blob:; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
    ),
    "X-Frame-Options": "DENY",                       # cannot be hidden inside another website
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "same-origin",
    # The dashboard page itself never uses the browser's camera, microphone or location
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    "Cross-Origin-Opener-Policy": "same-origin",
}

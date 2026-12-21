# ============================================================
# SMART CLASSROOM - online viewing through a secure tunnel (config.ONLINE_MODE)
#
#   people on the internet -> https://xxxx.trycloudflare.com -> Cloudflare -> cloudflared (on this laptop)
#                          -> http://127.0.0.1:5000 (the dashboard)
#
# - The dashboard, the camera and the CNN stay on the laptop. The tunnel only carries web pages.
# - A visitor through the tunnel arrives from 127.0.0.1 (cloudflared runs on the laptop), so the
#   dashboard recognises them by the headers Cloudflare adds (Cf-Connecting-Ip, Cf-Ray, X-Forwarded-For).
#   Such a "remote viewer" never gets the camera video. Faking these headers can only make a visitor
#   MORE restricted, never less.
# - Online mode refuses to start while an account still has its default password.
# ============================================================

import os
import re

import config
from database import db

# The current online link: written by start_online.bat, deleted when it stops (a dead link is never shown)
LINK_FILE = os.path.join(config.BASE_DIR, "online_link.txt")
LINK = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com")
# start_online.bat starts the dashboard with this set, so a link file left over from a crash is never shown
TUNNEL_FLAG = "SMART_CLASSROOM_TUNNEL"

# Headers a tunnel / proxy adds (Cloudflare, ngrok and other proxies)
REMOTE_HEADERS = ("Cf-Connecting-Ip", "Cf-Ray", "X-Forwarded-For", "X-Forwarded-Host", "Forwarded")


def is_remote(request):
    """True when the page is opened through the tunnel (from the internet), not on this laptop / local network."""
    return any(request.headers.get(name) for name in REMOTE_HEADERS)


def visitor_address(request):
    """The visitor's real internet address (for the sign-in log), e.g. '62.201.244.63 (online)'."""
    if not is_remote(request):
        return request.remote_addr
    real = request.headers.get("Cf-Connecting-Ip") or request.headers.get("X-Forwarded-For", "").split(",")[0]
    return f"{real.strip() or '?'} (online)"


def started_online():
    """True when this dashboard was started by start_online.bat (online mode on)."""
    return config.ONLINE_MODE and os.environ.get(TUNNEL_FLAG) == "1"


def current_link():
    """The https link of the running tunnel, or None (not online, or the tunnel is still starting)."""
    if not started_online() or not os.path.exists(LINK_FILE):
        return None
    with open(LINK_FILE, encoding="utf-8") as f:
        match = LINK.fullmatch(f.read().strip())
    return match.group(0) if match else None


def accounts_with_default_password():
    """Emails of accounts that still use their first password (made at the first start)."""
    users = [db.get_user(u["id"]) for u in db.list_users()]
    return [u["email"] for u in users if u is not None and db.uses_default_password(u)]

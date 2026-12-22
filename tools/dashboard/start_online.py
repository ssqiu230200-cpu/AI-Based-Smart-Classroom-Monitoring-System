# ============================================================
# SMART CLASSROOM - start the dashboard ONLINE (used by start_online.bat)
#
#   1. checks: ONLINE_MODE = True in config.py, no account with a default password, cloudflared installed
#   2. starts the dashboard (python app.py) on this laptop
#   3. starts a free Cloudflare quick tunnel -> an https link like https://xxxx.trycloudflare.com
#   4. shows the link big + a QR code, copies it to the clipboard and saves it in online_link.txt;
#      Settings & Help shows it too (Copy button + QR code). Send it to the person who should watch.
#
# The link is new every time. Close this window (or press Ctrl+C) to stop BOTH - then nothing is online
# and online_link.txt is deleted (the old link no longer works).
# The camera and the CNN stay on the laptop; people on the internet never get the camera video.
# ============================================================

import os
import subprocess
import sys
import threading
import time
import urllib.request

PROJECT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, PROJECT)

import config                                                           # noqa: E402
from web import online                                             # noqa: E402
from database import db

LINK = online.LINK                      # https://xxxx.trycloudflare.com
LINK_FILE = online.LINK_FILE            # online_link.txt in the project folder (deleted at the end)


def problems():
    """What must be fixed before going online (empty list = OK)."""
    found = []
    if not config.ONLINE_MODE:
        found.append("Online mode is off. In config.py set ONLINE_MODE = True, then start this again.")
    if not os.path.exists(config.CLOUDFLARED):
        found.append("cloudflared is not installed. Open PowerShell and run:  winget install Cloudflare.cloudflared")
    try:
        urllib.request.urlopen(f"http://127.0.0.1:{config.PORT}/login", timeout=2)
        found.append("The dashboard is already running (e.g. start_camera.bat). Close that window first - "
                     "start_online.bat starts the dashboard itself.")
    except OSError:
        pass                                             # good: nothing is running on the port
    db.init_db()
    weak = online.accounts_with_default_password()
    if weak:
        found.append("These accounts still use their default password: " + ", ".join(weak)
                     + ". Sign in on this laptop and change it in Settings & Help -> Account.")
    return found


def wait_for_dashboard(process, seconds=120):
    """True when http://127.0.0.1:5000 answers (the AI model takes 30-40 s to load)."""
    for _ in range(seconds):
        if process.poll() is not None:
            return False
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{config.PORT}/login", timeout=2)
            return True
        except OSError:
            time.sleep(1)
    return False


def save_link(link):
    """online_link.txt in the project folder (Settings & Help reads it too)."""
    with open(LINK_FILE, "w", encoding="utf-8") as f:
        f.write(link)


def copy_to_clipboard(link):
    """Windows clipboard (clip.exe), so the link can be pasted straight into WhatsApp / Telegram / email."""
    try:
        subprocess.run(["clip"], input=link.encode("ascii"), check=True, timeout=5)
        return True
    except (OSError, subprocess.SubprocessError):
        return False


def big_box(link, copied):
    """The link in a large, coloured box (green on Windows 10/11 terminals)."""
    green, bold, reset = "\033[92m", "\033[1m", "\033[0m"
    width = len(link) + 12
    line = "#" * width
    empty = "#" + " " * (width - 2) + "#"
    return "\n".join([
        green + bold, line, empty,
        "#     " + "THE DASHBOARD IS ONLINE - SEND THIS LINK:".ljust(width - 7) + "#", empty,
        "#     " + link + "     #", empty,
        "#     " + ("(copied - just press Ctrl+V)" if copied else "(copy it from online_link.txt)").ljust(width - 7) + "#",
        empty, line, reset])


def show_link(link):
    import qrcode
    save_link(link)
    copied = copy_to_clipboard(link)
    os.system("")                                        # switches on colours in the Windows console
    os.system(f"title ONLINE: {link}")                   # the link is also in the window title
    print(big_box(link, copied))
    code = qrcode.QRCode(border=1)
    code.add_data(link)
    code.print_ascii(invert=True)
    print("  Saved in online_link.txt and shown in Settings & Help (Copy button + QR code).")
    print("  The link is NEW every time - send the new one after each start.")
    print("  Sign in with a teacher / head of department / viewer account.")
    print("  The camera video is never sent over the internet - only numbers and charts.")
    print("  Close this window (or press Ctrl+C) to go offline.\n")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    found = problems()
    if found:
        print("NOT going online:")
        for text in found:
            print("  -", text)
        return 1

    if os.path.exists(LINK_FILE):
        os.remove(LINK_FILE)                             # an old link from last time no longer works
    print("Starting the dashboard (loading the AI model takes about 30-40 seconds) ...")
    # the flag tells the dashboard it was started from here (Settings & Help then shows the online link)
    dashboard = subprocess.Popen([sys.executable, "app.py"], cwd=PROJECT,
                                 env={**os.environ, online.TUNNEL_FLAG: "1"})
    tunnel = None
    try:
        if not wait_for_dashboard(dashboard):
            print("The dashboard did not start - read the messages above.")
            return 1
        print(f"Dashboard is running on this laptop: http://127.0.0.1:{config.PORT}")
        print("Starting the secure tunnel (Cloudflare) ...")
        tunnel = subprocess.Popen([config.CLOUDFLARED, "tunnel", "--no-autoupdate", "--url",
                                   f"http://127.0.0.1:{config.PORT}"],
                                  stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, errors="replace")

        def read_tunnel_messages():
            shown = False
            for line in tunnel.stderr:
                match = LINK.search(line)
                if match and not shown:
                    shown = True
                    show_link(match.group(0))
        threading.Thread(target=read_tunnel_messages, daemon=True).start()

        while dashboard.poll() is None and tunnel.poll() is None:
            time.sleep(1)
        print("The dashboard or the tunnel stopped.")
        return 0
    except KeyboardInterrupt:
        return 0
    finally:
        for process in (tunnel, dashboard):
            if process is not None and process.poll() is None:
                process.terminate()
        if os.path.exists(LINK_FILE):
            os.remove(LINK_FILE)
        print("Offline: the tunnel and the dashboard are stopped.")


if __name__ == "__main__":
    sys.exit(main())

# ============================================================
# SMART CLASSROOM - open the dashboard on a phone (config.ALLOW_PHONE_ACCESS)
#   - the laptop's address on the local network (same Wi-Fi or the iPhone's hotspot)
#   - a QR code of that address (made on the laptop as SVG text, no picture file is saved)
#   - only local addresses may open the dashboard, never the internet
# ============================================================

import io
import ipaddress
import socket

import config


def laptop_address():
    """The laptop's IP address on the local network, e.g. '192.168.1.23' or '172.20.10.2' (iPhone hotspot).
    The UDP 'connect' below sends nothing - it only asks Windows which network card would be used."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("10.255.255.255", 1))
            address = probe.getsockname()[0]
    except OSError:
        address = socket.gethostbyname(socket.gethostname())
    return address if is_local(address) and not address.startswith("127.") else None


def dashboard_url():
    """http://<laptop address>:5000 for the phone, or None when the laptop is on no local network."""
    address = laptop_address()
    return f"http://{address}:{config.PORT}" if address else None


def is_local(address):
    """True for this computer and local networks (192.168.x.x, 10.x.x.x, 172.16-31.x.x, iPhone hotspot
    172.20.10.x, IPv6 local). False for internet addresses - those are refused."""
    try:
        ip = ipaddress.ip_address((address or "").split("%")[0])
    except ValueError:
        return False
    return ip.is_loopback or ip.is_private or ip.is_link_local


def qr_svg(text):
    """A QR code of the text as an SVG picture (string) for the page. Nothing is written to disk."""
    import qrcode
    import qrcode.image.svg
    image = qrcode.make(text, image_factory=qrcode.image.svg.SvgPathImage, box_size=8, border=2)
    out = io.BytesIO()
    image.save(out)
    svg = out.getvalue().decode("utf-8")
    return svg[svg.index("<svg"):]                      # without the <?xml ...?> line

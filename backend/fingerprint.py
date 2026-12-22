"""DHCP fingerprint rules: guess the device type from the hostname and the DHCP vendor class.

These are simple, readable rules ("probable" guesses). The order matters: more specific rules
come first, e.g. an Android TV box also sends "android-dhcp", so the TV rule is checked before
the Android phone rule. Devices that send no useful name stay "Unknown device".
"""
import re


def _token(pattern, text):
    """Match a whole word inside a hostname like 'Kakul-s-Tab-S6-Lite' (words split by - _ . or space)."""
    return re.search(rf"(^|[-_. ']){pattern}($|[-_. '0-9])", text) is not None


PRINTER_HOST = ("laserjet", "deskjet", "officejet", "envy", "epson", "canon", "brother", "xerox",
                "kyocera", "ricoh", "lexmark", "printer")
PRINTER_VENDOR = ("hp ", "hewlett", "epson", "canon", "brother", "xerox", "kyocera", "ricoh", "lexmark")


def fingerprint(hostname, vendor_class):
    host = (hostname or "").strip().lower()
    vendor = (vendor_class or "").strip().lower()

    # tablets (before the Android rule: Android tablets also send "android-dhcp")
    if "ipad" in host:
        return "Tablet (probable)", "iPad (hostname)"
    if "tablet" in host or _token("tab", host) or "galaxy-tab" in host:
        return "Tablet (probable)", "Tablet (hostname)"

    # printers: HP uses names like HP3C2AF4 or NPI1A2B3C, Brother BRN/BRW + MAC
    if (any(word in host for word in PRINTER_HOST) or re.match(r"^(hp|npi)[0-9a-f]{6}", host)
            or re.match(r"^br[nw][0-9a-f]{6}", host) or vendor.startswith(PRINTER_VENDOR)):
        return "Printer (probable)", "Printer (hostname/vendor)"

    # smart TVs and streaming boxes (before Android: Android TV also sends "android-dhcp")
    if (any(word in host for word in ("webos", "lgwebostv", "bravia", "smarttv", "smart-tv", "androidtv",
                                      "android-tv", "chromecast", "mibox", "firetv", "fire-tv", "roku"))
            or _token("tv", host)):
        return "Smart TV / streaming (probable)", "TV (hostname)"

    # smart speakers / smart home
    if host.startswith("amazon-") or "echo" in host or any(
            word in host for word in ("google-home", "google-nest", "nest-", "homepod", "sonos")):
        return "Smart speaker / IoT (probable)", "Smart home device (hostname)"

    # game consoles
    if any(word in host for word in ("playstation", "xbox", "nintendo")) or _token("ps[45]", host):
        return "Game console (probable)", "Console (hostname)"

    if vendor.startswith("android-dhcp"):
        return "Smartphone (probable)", "Android device (vendor class)"
    if vendor.startswith("msft 5.0") or host.startswith(("desktop-", "laptop-")):
        return "Laptop/PC (probable)", "Windows"
    if "iphone" in host:
        return "Smartphone (probable)", "iPhone (hostname)"
    if any(word in host for word in ("macbook", "imac", "mac-mini", "macmini")) or _token("mbp", host):
        return "Laptop/PC (probable)", "Mac (hostname)"

    # many small IoT devices and Linux boards use these DHCP clients
    if vendor.startswith("udhcp"):
        return "IoT / embedded device (probable)", "udhcp client (vendor class)"
    if vendor.startswith("dhcpcd"):
        return "Linux / IoT device (probable)", "dhcpcd client (vendor class)"

    return "Unknown device", "No clue in DHCP"
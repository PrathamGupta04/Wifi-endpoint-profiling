import re


def fingerprint(hostname, vendor_class):
    host = (hostname or "").lower()
    vendor = (vendor_class or "").lower()

    if "ipad" in host or "tablet" in host or re.search(r"(^|[-_ ])tab([-_ 0-9]|$)", host):
        return "Tablet (probable)", "Tablet (hostname)"
    if vendor.startswith("android-dhcp"):
        return "Smartphone (probable)", "Android device (vendor class)"
    if vendor.startswith("msft 5.0") or host.startswith(("desktop-", "laptop-")):
        return "Laptop/PC (probable)", "Windows"
    if "iphone" in host:
        return "Smartphone (probable)", "iPhone (hostname)"
    if "macbook" in host:
        return "Laptop/PC (probable)", "Mac (hostname)"
    return "Unknown device", "No clue in DHCP"
"""Small helpers shared by capture_device.py and ml_watcher.py (Windows Mobile Hotspot)."""
import json
import os
import re
import subprocess

HOTSPOT_IP = "192.168.137.1"
HERE = os.path.dirname(os.path.abspath(__file__))


def find_hotspot_interface():
    """tshark interface number of the Windows Mobile Hotspot adapter (None if the hotspot is off)."""
    alias = subprocess.run(
        ["powershell", "-NoProfile", "-Command",
         f"(Get-NetIPAddress -IPAddress {HOTSPOT_IP} -ErrorAction SilentlyContinue).InterfaceAlias"],
        capture_output=True, text=True,
    ).stdout.strip()
    if not alias:
        return None
    listing = subprocess.run(["tshark", "-D"], capture_output=True, text=True).stdout
    for line in listing.splitlines():
        if f"({alias})" in line:
            return line.split(".")[0]
    return None


def is_device_mac(mac):
    """False for broadcast (ff:ff:...) and multicast (first byte odd, e.g. 01:00:5e:...) addresses."""
    try:
        return mac != "ff:ff:ff:ff:ff:ff" and int(mac.split(":")[0], 16) % 2 == 0
    except (ValueError, IndexError):
        return False


def ip_to_mac():
    """Read the Windows ARP table of the hotspot: {ip: mac}."""
    output = subprocess.run(["arp", "-a", "-N", HOTSPOT_IP], capture_output=True, text=True).stdout
    table = {}
    for line in output.splitlines():
        match = re.match(r"\s*(192\.168\.137\.\d+)\s+([0-9a-f-]{17})", line, re.IGNORECASE)
        if match:
            ip, mac = match.group(1), match.group(2).replace("-", ":").lower()
            if ip == HOTSPOT_IP or ip.endswith((".255", ".0")) or not is_device_mac(mac):
                continue
            table[ip] = mac
    return table


def load_api_key():
    key = os.environ.get("WATCHER_API_KEY")
    if key:
        return key
    try:
        with open(os.path.join(HERE, "backend", "secrets.json")) as file:
            return json.load(file)["watcher_api_key"]
    except (OSError, KeyError, ValueError):
        raise SystemExit("API key not found in backend/secrets.json. Start backend/app.py once first.")
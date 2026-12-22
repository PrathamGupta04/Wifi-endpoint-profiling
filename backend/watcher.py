import json
import os
import re
import subprocess
import threading
import time

import requests

from fingerprint import fingerprint

HOTSPOT_IP = "192.168.137.1"
API_URL = "http://127.0.0.1:5000/api/live-devices"
GRACE_SECONDS = 15
HERE = os.path.dirname(os.path.abspath(__file__))

dhcp_info = {}
last_alive = {}


def load_api_key():
    """The watcher proves who it is with an API key (stored in secrets.json)."""
    key = os.environ.get("WATCHER_API_KEY")
    if key:
        return key
    try:
        with open(os.path.join(HERE, "secrets.json")) as file:
            return json.load(file)["watcher_api_key"]
    except (OSError, KeyError, ValueError):
        raise SystemExit("API key not found. Start app.py once (it creates secrets.json), then run the watcher again.")


HEADERS = {"X-API-Key": load_api_key()}


def find_hotspot_interface():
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


def listen_for_dhcp(interface):
    command = [
        "tshark", "-i", interface,
        "-f", "udp port 67 or udp port 68",
        "-l", "-Y", "dhcp", "-T", "fields",
        "-e", "dhcp.hw.mac_addr",
        "-e", "dhcp.option.hostname",
        "-e", "dhcp.option.vendor_class_id",
        "-E", "separator=|", "-E", "occurrence=f",
    ]
    process = subprocess.Popen(command, stdout=subprocess.PIPE, text=True)

    for line in process.stdout:
        parts = line.rstrip("\n").split("|")
        if len(parts) < 3 or not parts[0]:
            continue
        mac = parts[0].split(",")[0].lower()
        hostname, vendor = parts[1], parts[2]
        known = dhcp_info.get(mac, {"hostname": "", "vendor_class": ""})
        dhcp_info[mac] = {
            "hostname": hostname or known["hostname"],
            "vendor_class": vendor or known["vendor_class"],
        }
        print("DHCP seen:", mac, hostname or "-", vendor or "-")

    print("DHCP listener stopped (check that you are running as Administrator)")


def read_connected_devices():
    output = subprocess.run(
        ["arp", "-a", "-N", HOTSPOT_IP], capture_output=True, text=True
    ).stdout

    devices = []
    for line in output.splitlines():
        match = re.match(r"\s*(192\.168\.137\.\d+)\s+([0-9a-f-]{17})", line, re.IGNORECASE)
        if not match:
            continue
        ip = match.group(1)
        mac = match.group(2).replace("-", ":").lower()
        if ip == HOTSPOT_IP or ip.endswith(".255") or mac == "ff:ff:ff:ff:ff:ff":
            continue
        devices.append((ip, mac))
    return devices


def arp_reachable(ip):
    """Windows laptops block ping but always answer ARP. Remove the old ARP entry, send one ping
    (which forces a fresh ARP question) and check whether the device answered: the entry is then
    'Reachable'. Without the removal Windows may reuse an old ('Stale') entry and never ask."""
    script = (
        f"Remove-NetNeighbor -IPAddress {ip} -Confirm:$false -ErrorAction SilentlyContinue; "
        f"ping -n 1 -w 700 {ip} | Out-Null; "
        f"(Get-NetNeighbor -IPAddress {ip} -ErrorAction SilentlyContinue | Select-Object -First 1).State"
    )
    result = subprocess.run(["powershell", "-NoProfile", "-Command", script], capture_output=True, text=True)
    return result.stdout.strip() == "Reachable"


def is_alive(ip):
    result = subprocess.run(
        ["ping", "-n", "2", "-w", "1000", ip],
        capture_output=True, text=True,
    )
    if "TTL=" in result.stdout:
        return True
    return arp_reachable(ip)   # device blocks ping (for example a Windows laptop)


def load_known_devices():
    try:
        response = requests.get(f"{API_URL}?seconds=86400", headers=HEADERS, timeout=3)
        rows = response.json() if response.status_code == 200 else []
    except (requests.RequestException, ValueError):
        return
    for row in rows:
        mac = row.get("mac")
        if mac and (row.get("hostname") or row.get("vendor_class")):
            dhcp_info[mac] = {
                "hostname": row.get("hostname", ""),
                "vendor_class": row.get("vendor_class", ""),
            }
    print("Loaded", len(dhcp_info), "known device(s) from the database")


def send_to_api(payload):
    try:
        response = requests.post(API_URL, json={"devices": payload}, headers=HEADERS, timeout=3)
        if response.status_code == 401:
            print("The API rejected the API key. Use the key from backend/secrets.json.")
        elif response.status_code != 200:
            print("Flask replied with status", response.status_code)
    except requests.RequestException:
        print("Cannot reach Flask. Is app.py running?")


def main():
    print("Watcher starting...")
    interface = find_hotspot_interface()
    if not interface:
        print("Hotspot not found. Turn on Mobile hotspot and connect a phone first.")
        return

    load_known_devices()
    print("Listening on tshark interface", interface)
    threading.Thread(target=listen_for_dhcp, args=(interface,), daemon=True).start()

    while True:
        print("-" * 70)
        now = time.time()
        payload = []
        for ip, mac in read_connected_devices():
            if is_alive(ip):
                last_alive[mac] = now
            if now - last_alive.get(mac, 0) > GRACE_SECONDS:
                print(ip, mac, "no reply, treated as disconnected")
                continue

            info = dhcp_info.get(mac, {"hostname": "", "vendor_class": ""})
            device_type, reason = fingerprint(info["hostname"], info["vendor_class"])
            print(ip, mac, info["hostname"] or "-", info["vendor_class"] or "-",
                  device_type, "|", reason)
            payload.append({
                "ip": ip,
                "mac": mac,
                "hostname": info["hostname"],
                "vendor_class": info["vendor_class"],
                "device_type": device_type,
                "reason": reason,
            })

        if payload:
            send_to_api(payload)
        time.sleep(5)


if __name__ == "__main__":
    main()
"""Record the traffic of ONE device on the hotspot, to use as training data.

Run as Administrator, from the project root, while the device is connected to the hotspot:

    python capture_device.py --ip 192.168.137.74 --type smartphone --name redmi_note --minutes 15

  --ip       the device's IP (see the Live Devices page)
  --type     smartphone, laptop or tablet (the label the model will learn)
  --name     a short name for THIS physical device (same name every time you record it)
  --minutes  how long to record (10-15 is good)

While it records, USE the device normally: browse, YouTube, Instagram/WhatsApp, a few minutes idle.
The file is saved in data/own_captures/<type>__<name>__<date>.pcapng

Recording THIS laptop (the one running the hotspot) as a "laptop" example:
turn the hotspot OFF, find your Wi-Fi interface number with  tshark -D  and run

    python capture_device.py --self --interface 5 --type laptop --name my_laptop --minutes 15
"""
import argparse
import datetime
import os
import re
import subprocess

from live_common import find_hotspot_interface

parser = argparse.ArgumentParser()
parser.add_argument("--ip")
parser.add_argument("--self", action="store_true", help="record this computer's own traffic")
parser.add_argument("--interface", help="tshark interface number (needed with --self)")
parser.add_argument("--type", required=True)
parser.add_argument("--name", required=True)
parser.add_argument("--minutes", type=int, default=15)
args = parser.parse_args()

if args.self:
    if not args.interface:
        raise SystemExit("With --self also give --interface (your Wi-Fi number from: tshark -D)")
elif not args.ip or not re.fullmatch(r"192\.168\.137\.\d{1,3}", args.ip) or args.ip == "192.168.137.1":
    raise SystemExit("Give the device's hotspot IP, for example --ip 192.168.137.74 (or use --self)")
label = args.type.strip().lower()
name = re.sub(r"[^a-z0-9_-]", "_", args.name.strip().lower()).replace("__", "_")
if not re.fullmatch(r"[a-z]+", label):
    raise SystemExit("--type must be one word, for example smartphone, laptop or tablet")

if args.self:
    interface = args.interface
    print("Recording this computer. Keep the Mobile hotspot OFF, or phones' traffic gets mixed in.")
else:
    interface = find_hotspot_interface()
    if not interface:
        raise SystemExit("Hotspot not found. Turn on Mobile hotspot first.")

os.makedirs("data/own_captures", exist_ok=True)
stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M")
out = f"data/own_captures/{label}__{name}__{stamp}.pcapng"

who = "this computer" if args.self else args.ip
print(f"Recording {who} as '{label}' ({name}) for {args.minutes} minutes -> {out}")
print("Use the device normally now. Press Ctrl+C to stop early.")
command = ["tshark", "-i", interface, "-a", f"duration:{args.minutes * 60}", "-w", out, "-q"]
if not args.self:
    command[3:3] = ["-f", f"host {args.ip}"]
try:
    subprocess.run(command)
except KeyboardInterrupt:
    print("Stopped early.")
if os.path.exists(out):
    print(f"Saved {out} ({os.path.getsize(out) / 1e6:.1f} MB)")
else:
    print("Nothing was saved. Run PowerShell as Administrator and check the IP.")

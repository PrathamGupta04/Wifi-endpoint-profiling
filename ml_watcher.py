"""Live ML: classify hotspot devices from their traffic, and collect training data automatically.

Run as Administrator from the project root (app.py and watcher.py must be running):

    python ml_watcher.py

Every minute:
  1. tshark records the hotspot into 1-minute files (a ring of 4 files, older ones are deleted).
  2. The finished minute becomes flows (numbers only: sizes, timings, counts - no content, no websites).
     DHCP packets are left out, because DHCP is what gives the labels.
  3. The flows are SAVED per device in data/auto_flows/ (training data, collected automatically).
  4. If a model exists, it predicts each device from its last 5 minutes and sends it to the API.
The watcher reloads the model by itself when a retrain from the dashboard replaces it.
In DEPLOYMENT mode it also asks the API for a retrain every few hours (setting in the dashboard).
The MAC address is only used to know which flows belong to which device. It is never a model input.
"""
import collections
import glob
import os
import subprocess
import time

import joblib
import numpy as np
import requests

import flow_extractor as fe
import ml_common
from live_common import find_hotspot_interface, ip_to_mac, is_device_mac, load_api_key

API = "http://127.0.0.1:5000"
LIVE_DIR = "data/_live"
HISTORY_SECONDS = 300
MIN_FLOWS = 20
THRESHOLD = 0.5
SETTINGS_EVERY = 60


class Model:
    """Holds the current model and reloads it when the file changes."""

    def __init__(self):
        self.model = self.features = None
        self.mtime = None

    def refresh(self):
        try:
            mtime = os.path.getmtime(ml_common.MODEL_PATH)
        except OSError:
            return
        if mtime != self.mtime:
            try:
                bundle = joblib.load(ml_common.MODEL_PATH)
            except Exception as error:      # file may be half-copied; try again next round
                print("could not load the model yet:", error)
                return
            self.model, self.features, self.mtime = bundle["model"], bundle["features"], mtime
            info = ml_common.read_info()
            print(f"model loaded: version {info.get('active_version', '?')}, classes {list(self.model.classes_)}")


def save_flows(flows, macs, features, index):
    """Append each device's flows to data/auto_flows/<device_id>.csv (at most MAX_ROWS_PER_DEVICE)."""
    os.makedirs(ml_common.AUTO_DIR, exist_ok=True)
    changed = False
    for ip, part in flows.groupby("device_ip"):
        mac = macs.get(ip)
        if not mac or not is_device_mac(mac):
            continue
        dev = ml_common.device_id(mac)
        entry = index.setdefault(dev, {"mac": mac, "rows": 0, "first_seen": time.time()})
        room = ml_common.MAX_ROWS_PER_DEVICE - entry["rows"]
        if room <= 0:
            continue
        part = part.head(room)
        path = os.path.join(ml_common.AUTO_DIR, f"{dev}.csv")
        part[features + ["_start"]].to_csv(path, mode="a", header=not os.path.exists(path), index=False)
        entry.update(rows=entry["rows"] + len(part), last_ip=ip, last_seen=time.time())
        changed = True
    return changed


def flows_to_predictions(flows, model, features, now, history):
    """Add the flow probabilities of one minute to the per-device history."""
    if flows is None or flows.empty or model is None:
        return
    proba = model.predict_proba(flows[features])
    for ip, idx in flows.groupby("device_ip").indices.items():
        history[ip].append((now, proba[idx]))


def build_payload(history, classes, macs, now):
    payload = []
    for ip, entries in list(history.items()):
        while entries and now - entries[0][0] > HISTORY_SECONDS:
            entries.popleft()
        if not entries or ip not in macs:
            continue
        proba = np.vstack([p for _, p in entries])
        n = len(proba)
        if n < MIN_FLOWS:
            payload.append({"mac": macs[ip], "ip": ip, "ml_type": "Collecting", "ml_confidence": None,
                            "ml_flows": int(n), "ml_top": []})
            continue
        mean = proba.mean(axis=0)
        order = np.argsort(mean)[::-1][:3]
        best, conf = str(classes[order[0]]), float(mean[order[0]])
        payload.append({"mac": macs[ip], "ip": ip,
                        "ml_type": best if conf >= THRESHOLD else "Uncertain",
                        "ml_confidence": round(conf, 3), "ml_flows": int(n),
                        "ml_top": [[str(classes[i]), round(float(mean[i]), 3)] for i in order]})
    return payload


def prepare_minute(path, features):
    """One finished capture file -> clean flows with a device_ip column (DHCP removed)."""
    pk = fe.prepare_packets(fe.read_packets(path, path + ".csv"))
    if pk.empty:
        return None
    flows = ml_common.drop_dhcp(fe.packets_to_flows(pk))
    if flows is None or flows.empty:
        return None
    flows = flows.copy()
    flows["device_ip"] = [fe.device_ip_of(s, d) for s, d in zip(flows["_src_ip"], flows["_dst_ip"])]
    flows = flows.dropna(subset=["device_ip"])
    X = flows[features].replace([np.inf, -np.inf], np.nan)
    return flows[X.notna().all(axis=1)]


def main():
    headers = {"X-API-Key": load_api_key()}
    interface = find_hotspot_interface()
    if not interface:
        raise SystemExit("Hotspot not found. Turn on Mobile hotspot first.")
    import pandas as pd
    features = [c for c in pd.read_csv("data/processed/feature_matrix_v2.csv", nrows=0).columns if c != "Type"]

    os.makedirs(LIVE_DIR, exist_ok=True)
    for old in glob.glob(os.path.join(LIVE_DIR, "ring_*")):
        try:
            os.remove(old)
        except OSError:
            pass
    ring = os.path.join(LIVE_DIR, "ring.pcapng")
    capture = subprocess.Popen(["tshark", "-i", interface, "-b", "duration:60", "-b", "files:4", "-w", ring, "-q"],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    model = Model()
    model.refresh()
    if model.model is None:
        print("No model yet: only COLLECTING data. Label devices in the dashboard, then press Retrain.")
    print("ML watcher started. First results about 1-2 minutes after a device sends traffic.")

    history = collections.defaultdict(collections.deque)
    index = ml_common.read_auto_index()
    for dev, entry in list(index.items()):          # clean up entries that were never real devices
        if not is_device_mac(entry.get("mac", "")):
            try:
                os.remove(os.path.join(ml_common.AUTO_DIR, f"{dev}.csv"))
            except OSError:
                pass
            del index[dev]
            print("removed a non-device entry:", entry.get("mac"))
    ml_common.write_auto_index(index)
    done = set()
    settings = {"mode": "learning", "auto_retrain_hours": 6}
    settings_at = 0
    last_retrain_request = time.time()
    try:
        while True:
            if capture.poll() is not None:
                raise SystemExit("tshark stopped. Run PowerShell as Administrator.")
            model.refresh()
            now = time.time()

            if now - settings_at > SETTINGS_EVERY:
                try:
                    settings = requests.get(f"{API}/api/ml/settings", headers=headers, timeout=5).json()
                except (requests.RequestException, ValueError):
                    pass
                settings_at = now
            hours = settings.get("auto_retrain_hours", 0)
            if settings.get("mode") == "deployment" and hours and now - last_retrain_request > hours * 3600:
                try:
                    r = requests.post(f"{API}/api/ml/retrain", headers=headers, timeout=5)
                    print("auto retrain requested:", r.status_code)
                except requests.RequestException:
                    pass
                last_retrain_request = now

            files = sorted(glob.glob(os.path.join(LIVE_DIR, "ring_*.pcapng")), key=os.path.getmtime)
            macs = ip_to_mac()
            for path in files[:-1]:                 # the newest file is still being written
                if path in done:
                    continue
                done.add(path)
                try:
                    flows = prepare_minute(path, features)
                    if flows is not None and not flows.empty:
                        if save_flows(flows, macs, features, index):
                            ml_common.write_auto_index(index)
                        flows_to_predictions(flows, model.model, model.features, now, history)
                    print(f"{os.path.basename(path)}: {0 if flows is None else len(flows)} flows")
                except Exception as error:      # one bad minute must not stop the watcher
                    print("could not read", path, error)
                finally:
                    try:
                        os.remove(path + ".csv")
                    except OSError:
                        pass

            if model.model is not None:
                payload = build_payload(history, model.model.classes_, macs, now)
                for row in payload:
                    print(f"  {row['ip']:<16} {row['ml_type']:<12} conf={row['ml_confidence']} flows={row['ml_flows']}")
                if payload:
                    try:
                        r = requests.post(f"{API}/api/live-ml", json={"devices": payload}, headers=headers, timeout=5)
                        if r.status_code != 200:
                            print("API replied", r.status_code, r.text[:200])
                    except requests.RequestException:
                        print("Cannot reach Flask. Is app.py running?")
            time.sleep(10)
    finally:
        capture.terminate()


if __name__ == "__main__":
    main()  
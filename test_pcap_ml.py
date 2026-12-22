"""EXPERIMENT: run the ML model on flows built from our own phone captures.

    python test_pcap_ml.py data/Phone_captures/phone1_capture.pcapng

Steps: tshark dumps the packets -> flow_extractor builds 79 features per flow -> Random Forest
gives a probability per flow -> flows of one device are averaged into one device label.

Run from the project root. The first run on a 300 MB capture takes a few minutes (tshark);
the packet table is cached in data/processed/ so later runs are fast.
"""
import os
import sys

import joblib
import numpy as np
import pandas as pd

import flow_extractor as fe

if len(sys.argv) < 2:
    raise SystemExit("Usage: python test_pcap_ml.py <capture.pcapng> [max_flows_per_device]")
pcap = sys.argv[1]
max_flows = int(sys.argv[2]) if len(sys.argv) > 2 else 5000
name = os.path.splitext(os.path.basename(pcap))[0]

features = [c for c in pd.read_csv("data/processed/feature_matrix_v2.csv", nrows=0).columns if c != "Type"]
model = joblib.load("models/random_forest.joblib")
encoder = joblib.load("models/label_encoder.joblib")

print("1/4 reading packets with tshark (can take a few minutes)...")
cache = f"data/processed/_packets_{name}.csv"
raw = fe.read_packets(pcap, cache)
pk = fe.prepare_packets(raw)
print(f"    {len(pk):,} TCP/UDP packets")

print("2/4 building flows...")
flows = fe.packets_to_flows(pk)
missing = set(features) - set(flows.columns)
if missing:
    raise SystemExit(f"Feature names do not match the model: {sorted(missing)}")
print(f"    {len(flows):,} flows with duration > 0")

# which device does a flow belong to? the private hotspot address of either end
def device_ip(row):
    for ip in (row["_src_ip"], row["_dst_ip"]):
        if ip.startswith("192.168.137.") and not ip.endswith(".1"):
            return ip
    for ip in (row["_src_ip"], row["_dst_ip"]):
        if ip.startswith(("192.168.", "10.", "172.")):
            return ip
    return "unknown"

flows["device"] = flows.apply(device_ip, axis=1)

print("3/4 comparing our features with the training data (medians)...")
train = pd.read_csv("data/processed/feature_matrix_v2.csv")
phone = train[train["Type"] == "smartphone"]
check = ["FlowDuration", "TotFwdPkts", "TotBwdPkts", "TotLenFwdPkts", "TotLenBwdPkts", "FwdPktLenMean",
         "FlowIATMean", "PktLenMean", "InitFwdWinByts", "InitBwdWinByts", "FwdHeaderLen", "Protocol"]
comp = pd.DataFrame({"our flows": flows[check].median(), "training: all": train[check].median(),
                     "training: smartphone": phone[check].median()})
print(comp.round(1).to_string())

print("4/4 classifying...")
rows = []
for dev, g in flows.groupby("device"):
    if len(g) < 20:
        continue
    g = g.sample(min(len(g), max_flows), random_state=1)
    X = g[features].replace([np.inf, -np.inf], np.nan).dropna()
    if len(X) == 0:
        continue
    proba = model.predict_proba(X)
    mean = proba.mean(axis=0)
    order = np.argsort(mean)[::-1][:3]
    flow_votes = pd.Series(encoder.classes_[proba.argmax(axis=1)]).value_counts(normalize=True)
    row = {"capture": name, "device_ip": dev, "flows": len(X)}
    for rank, idx in enumerate(order, 1):
        row[f"top{rank}"] = encoder.classes_[idx]
        row[f"top{rank}_prob"] = round(float(mean[idx]), 3)
    row["share_of_flows_voting_smartphone"] = round(float(flow_votes.get("smartphone", 0)), 3)
    rows.append(row)
result = pd.DataFrame(rows).sort_values("flows", ascending=False)
print("\n==== device-level result (average of flow probabilities) ====")
print(result.to_string(index=False))
os.makedirs("docs", exist_ok=True)
out = f"docs/live_ml_pcap_{name}.csv"
result.to_csv(out, index=False)
comp.to_csv(f"docs/live_ml_pcap_{name}_feature_compare.csv")
print("\nSaved", out, "and the feature comparison table")
print("Reminder: this is an experiment. The phones in these captures were NOT in the training data.")
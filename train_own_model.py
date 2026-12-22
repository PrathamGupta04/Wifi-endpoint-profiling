"""Train the live ML model on traffic from OUR OWN hotspot.

    python train_own_model.py           recordings in data/own_captures only (capture_device.py)
    python train_own_model.py --auto    + flows that ml_watcher.py saved automatically (data/auto_flows)
    add --force to use the new model even if its test is worse than the current one

Labels:
  * data/own_captures/<type>__<device>__<date>.pcapng   -> label from the file name (a person chose it)
  * automatic flows -> the admin's label from the dashboard; in DEPLOYMENT mode also the DHCP class
    when DHCP recognised the device (learning mode uses admin labels only)

Honest test: every device is tested by a model trained WITHOUT that device (leave-one-device-out).
The new model replaces the current one only if its test result is not worse ("safe deploy").
Every trained model is kept in models/own_versions/ so the dashboard can go back to an older one.
"""
import argparse
import datetime
import glob
import os
import shutil
import warnings

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.ensemble import RandomForestClassifier

import flow_extractor as fe
import ml_common

warnings.filterwarnings("ignore")
parser = argparse.ArgumentParser()
parser.add_argument("--auto", action="store_true")
parser.add_argument("--force", action="store_true")
parser.add_argument("--drop", default="")  # comma-separated feature names to leave out, e.g. SrcPort
parser.add_argument("--test-only", action="store_true")  # run the honest test only; save and deploy nothing
args = parser.parse_args()

CAPTURE_DIR = "data/own_captures"
CACHE_DIR = os.path.join(CAPTURE_DIR, "_cache")
MAX_FLOWS_PER_DEVICE = 4000
WINDOW = 20
SEED = 42
features = [c for c in pd.read_csv("data/processed/feature_matrix_v2.csv", nrows=0).columns if c != "Type"]
# Leave out the features named in --drop (used for the source-port experiment)
features = [c for c in features if c not in args.drop.split(",")]
print("Features used:", len(features), "| dropped:", args.drop or "none")


def new_model():
    return RandomForestClassifier(n_estimators=300, n_jobs=-1, random_state=SEED, min_samples_leaf=2)


def fit(frame):
    """Train with balanced weights: every CLASS has the same total weight, and inside a class every
    DEVICE has the same weight. So a phone with 4,000 flows cannot drown a laptop with 500 flows."""
    rows_per_device = frame.groupby("device")["device"].transform("size")
    devices_per_class = frame.groupby("target")["device"].transform("nunique")
    weight = 1.0 / (rows_per_device * devices_per_class)
    weight = weight * (len(frame) / weight.sum())
    return new_model().fit(frame[features], frame["target"], sample_weight=weight.values)


parts = []


def recording_mac(flows):
    """MAC of the hotspot device in a recording (most common source MAC of hotspot IPs), or None."""
    if "_src_mac" not in flows:
        return None
    hot = flows[flows["_src_ip"].astype(str).str.startswith("192.168.137.") & (flows["_src_ip"] != "192.168.137.1")]
    macs = hot["_src_mac"].dropna().astype(str).str.lower()
    return macs.value_counts().index[0] if len(macs) else None


# ---------- 1a. hand-made recordings ----------
os.makedirs(CACHE_DIR, exist_ok=True)
for path in sorted(glob.glob(os.path.join(CAPTURE_DIR, "*.pcap*"))):
    stem = os.path.splitext(os.path.basename(path))[0]
    pieces = stem.split("__")
    if len(pieces) != 3:
        print("skipping (name is not type__device__date):", path)
        continue
    label, device, _ = pieces
    print(f"reading recording {stem} ...")
    pk = fe.prepare_packets(fe.read_packets(path, os.path.join(CACHE_DIR, stem + ".csv")))
    flows = ml_common.drop_dhcp(fe.flows_in_chunks(pk))
    if flows is None or flows.empty:
        continue
    mac = recording_mac(flows)
    flows = flows[features + ["_start"]].copy()
    # same physical device as automatic data? then use the same key, so the honest test
    # never has the "same" phone in training and in test at the same time
    key = f"mac_{ml_common.device_id(mac)}" if mac else device
    flows["label"], flows["device"], flows["source"], flows["name"] = label, key, "recording", device
    parts.append(flows)
    print(f"   {len(flows):,} flows" + (f" (device MAC found, key {key})" if mac else ""))

# ---------- 1b. automatic flows ----------
if args.auto:
    from pymongo import MongoClient
    db = MongoClient(os.environ.get("MONGO_URI", "mongodb://localhost:27017"))[
        os.environ.get("MONGO_DB", "wifi_endpoint_profiling")]
    mode = (db["ml_settings"].find_one({"_id": "settings"}) or {}).get("mode", "learning")
    print(f"\nautomatic flows (mode: {mode})")
    for dev_id, entry in ml_common.read_auto_index().items():
        mac = entry.get("mac", "")
        doc = db["device_labels"].find_one({"mac": mac})
        if doc:
            label, source = doc["label"], "admin label"
        elif mode == "deployment":
            row = db["live_devices"].find_one({"mac": mac}) or {}
            label, source = ml_common.class_from_dhcp(row.get("device_type"), row.get("reason")), "DHCP label"
        else:
            label, source = None, None
        path = os.path.join(ml_common.AUTO_DIR, f"{dev_id}.csv")
        if not label or not os.path.exists(path):
            print(f"   {dev_id}: no label, not used")
            continue
        flows = ml_common.drop_dhcp(pd.read_csv(path))
        if flows.empty:
            continue
        flows = flows[features + ["_start"]].copy()
        flows["label"], flows["device"], flows["source"] = label, f"mac_{dev_id}", source
        flows["name"] = entry.get("hostname") or dev_id
        parts.append(flows)
        print(f"   {dev_id}: {len(flows):,} flows, {label} ({source})")

if not parts:
    raise SystemExit("No labelled data yet. Record devices or label them in the dashboard first.")
data = pd.concat(parts, ignore_index=True)
data[features] = data[features].replace([np.inf, -np.inf], np.nan)
data = data.dropna(subset=features)
data = (data.sample(frac=1, random_state=SEED).groupby("device", group_keys=False).head(MAX_FLOWS_PER_DEVICE)
            .sort_values(["device", "_start"]).reset_index(drop=True))

data["_rank"] = data["source"].map({"recording": 0, "admin label": 1}).fillna(2)
first = data.sort_values("_rank").groupby("device").first()
data["label"] = data["device"].map(first["label"])         # same device -> same label
data["source"] = data["device"].map(first["source"])
data["target"] = data["label"].map(ml_common.group_of)     # smartphone/tablet -> mobile
devices = first[["label", "source"]].copy()
devices["target"] = devices["label"].map(ml_common.group_of)
devices["name"] = data.groupby("device")["name"].agg(lambda n: " + ".join(sorted(set(map(str, n)))))
per_class = devices["target"].value_counts()
print("\nDevices per class the model learns (phone + tablet = mobile):")
print(per_class.to_string())
if len(per_class) < 2:
    raise SystemExit("Need at least 2 classes (for example smartphone and laptop).")


# ---------- 2. honest test ----------
def scores(model, test):
    proba = model.predict_proba(test[features])
    classes = model.classes_
    truth = test["target"].values
    flow_acc = float((classes[proba.argmax(1)] == truth).mean())
    wins = [proba[i:i + WINDOW].mean(0) for i in range(0, len(proba) - WINDOW + 1, WINDOW)]
    win_acc = float(np.mean([classes[w.argmax()] == truth[0] for w in wins])) if wins else np.nan
    whole = proba.mean(0)
    return flow_acc, win_acc, classes[whole.argmax()], float(whole.max())


rows = []
for device, meta in devices.iterrows():
    label = meta["label"]
    target = meta["target"]
    others = devices[(devices["target"] == target) & (devices.index != device)]
    if len(others):
        test, train = data[data["device"] == device], data[data["device"] != device]
        kind = "unseen device"
    else:
        own = data[data["device"] == device]
        cut = int(len(own) * 0.7)
        test = own.iloc[cut:]
        train = pd.concat([data[data["device"] != device], own.iloc[:cut]])
        kind = "same device, later traffic (only device of its class)"
    if len(test) < WINDOW or train["target"].nunique() < 2:
        continue
    model = fit(train)
    flow_acc, win_acc, predicted, conf = scores(model, test)
    rows.append({"device": meta["name"], "device_key": device, "true_type": label, "ml_class": target,
                 "label_source": meta["source"],
                 "test": kind, "test_flows": len(test), "flow_accuracy": round(flow_acc, 3),
                 "window20_accuracy": round(win_acc, 3), "whole_device_prediction": predicted,
                 "confidence": round(conf, 3), "correct": bool(predicted == target)})

results = pd.DataFrame(rows)
print("\n==================== HONEST TEST ====================")
print(results.to_string(index=False) if len(results) else "(nothing could be tested)")

unseen = results[results["test"] == "unseen device"] if len(results) else results
trusted = unseen[unseen["label_source"].isin(["recording", "admin label"])] if len(unseen) else unseen
if len(trusted):
    basis, score, scored = "unseen devices with a human label", float(trusted["correct"].mean()), trusted
elif len(unseen):
    basis, score, scored = "unseen devices (DHCP labels only)", float(unseen["correct"].mean()), unseen
else:
    basis, score, scored = "none (no class has 2+ devices yet)", None, None
tested = {} if scored is None else {str(k): bool(v) for k, v in zip(scored["device_key"], scored["correct"])}
honest = {
    "unseen_devices_tested": int(len(unseen)),
    "unseen_device_correct": int(unseen["correct"].sum()) if len(unseen) else 0,
    "unseen_human_labelled_tested": int(len(trusted)),
    "unseen_window20_accuracy_mean": round(float(unseen["window20_accuracy"].mean()), 3) if len(unseen) else None,
    "unseen_flow_accuracy_mean": round(float(unseen["flow_accuracy"].mean()), 3) if len(unseen) else None,
    "score": None if score is None else round(score, 3), "score_basis": basis,
}
print("\nHonest test summary:", honest)

# Test-only mode: save the honest-test results to a separate file and stop here,
# so no new model version is saved, nothing is deployed and docs/own_model_results.csv is untouched.
if args.test_only:
    name = "docs/port_test_" + (args.drop.replace(",", "_") or "baseline") + ".csv"
    os.makedirs("docs", exist_ok=True)
    results.to_csv(name, index=False)
    raise SystemExit(f"Test only: results saved to {name}. No model was saved or deployed.")

# ---------- 3. final model, version and safe deploy ----------
final = fit(data)
version = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
os.makedirs(ml_common.VERSIONS_DIR, exist_ok=True)
joblib.dump({"model": final, "features": features},
            os.path.join(ml_common.VERSIONS_DIR, f"own_rf_{version}.joblib"))

info = ml_common.read_info()
if info and "versions" not in info and os.path.exists(ml_common.MODEL_PATH):
    # a model from the first version of this script: keep it as an old version
    legacy = "legacy_" + str(info.get("trained_at", "old")).replace(":", "").replace("-", "")
    shutil.copyfile(ml_common.MODEL_PATH, os.path.join(ml_common.VERSIONS_DIR, f"own_rf_{legacy}.joblib"))
    old_entry = {"version": legacy, "score": None, "score_basis": "older script", "deployed": True,
                 "classes": info.get("classes", []), "honest_test": info.get("honest_test", {}),
                 "trained_at": info.get("trained_at")}
    info = {"versions": [old_entry], "active_version": legacy, "active": old_entry}
info.setdefault("versions", [])
active = next((v for v in info["versions"] if v["version"] == info.get("active_version")), None)

old_tested = (active or {}).get("tested") or {}
common = sorted(set(old_tested) & set(tested))
old_count = ((active or {}).get("honest_test") or {}).get("unseen_devices_tested", 0) or 0
if args.force or active is None:
    deploy, reason = True, "forced" if args.force else "first model"
elif score is None:
    deploy, reason = False, "the new model could not be tested on an unseen device"
elif active.get("score") is None:
    deploy, reason = True, "the current model has no test score"
elif common:
    # fair comparison: only the devices that BOTH models were tested on
    old_c = sum(old_tested[d] for d in common) / len(common)
    new_c = sum(tested[d] for d in common) / len(common)
    if new_c >= old_c:
        deploy, reason = True, f"on the {len(common)} devices both were tested on: {new_c:.2f} >= {old_c:.2f}"
    else:
        deploy, reason = False, f"on the {len(common)} devices both were tested on: {new_c:.2f} < {old_c:.2f}"
elif len(tested) > old_count:
    deploy, reason = True, f"tested on more devices ({len(tested)} vs {old_count}), a harder test"
elif score >= active["score"]:
    deploy, reason = True, f"test {score:.2f} >= current {active['score']:.2f}"
else:
    deploy, reason = False, f"test {score:.2f} is worse than current {active['score']:.2f}"

entry = {"version": version, "trained_at": datetime.datetime.now().isoformat(timespec="seconds"),
         "sklearn_version": sklearn.__version__, "classes": [str(c) for c in final.classes_],
         "devices": int(len(devices)), "flows_used": int(len(data)),
         "devices_by_class": {str(k): int(v) for k, v in per_class.items()},
         "label_groups": ml_common.ML_GROUP,
         "honest_test": honest, "score": honest["score"], "score_basis": basis,
         "deployed": deploy, "deploy_reason": reason, "tested": tested}
info["versions"].append(entry)
ml_common.write_info(info)
if deploy:
    ml_common.use_version(version)
os.makedirs("docs", exist_ok=True)
results.to_csv("docs/own_model_results.csv", index=False)
print(f"\nVersion {version}: {'NOW IN USE' if deploy else 'saved but NOT used'} ({reason})")
"""Honest evaluation: does the model recognise a device it has NEVER seen?

The MAC address is used ONLY to decide which flows belong to which physical
device when splitting train/test. It is never a model input.

Three tests, from easiest to hardest:
  A. Random row split         (what we reported before: 89.2%) - same device in train and test
  B. Time split per device    (first 80% of each device's flows train, last 20% test)
  C. Unseen-device split      (whole devices held out; only classes with 2+ devices)

Run from the project root:   python device_level_eval.py
"""
import os
import warnings

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import accuracy_score, f1_score
from sklearn.model_selection import GroupKFold, train_test_split

warnings.filterwarnings("ignore")

RAW = "data/raw"
FILES = ["UNSW_IoT_Traces", "CIC_IoT_Part_1", "CIC_IoT_Part_2", "Lab_1", "Lab_2"]
CAP_PER_DEVICE = 1000     # at most this many flows per device (keeps big devices from dominating)
FOLDS = 5
SEED = 42

classes = set(str(c) for c in joblib.load("models/label_encoder.joblib").classes_)
features = [c for c in pd.read_csv("data/processed/feature_matrix_v2.csv", nrows=0).columns if c != "Type"]
print(f"{len(classes)} classes, {len(features)} features")

# ---------- load ----------
parts = []
for fidx, name in enumerate(FILES):
    path = os.path.join(RAW, name + ".csv")
    print("reading", path)
    d = pd.read_csv(path, usecols=features + ["MAC", "Type"])
    d = d[d["Type"].isin(classes)]
    d[features] = d[features].replace([np.inf, -np.inf], np.nan)
    d = d.dropna()
    d["order"] = d.index
    d["fidx"] = fidx
    d["device"] = d["MAC"].astype(str) + "|" + d["Type"].astype(str)
    d = d.sample(frac=1, random_state=SEED)
    d = d[d.groupby("device").cumcount() < CAP_PER_DEVICE]
    d[features] = d[features].astype("float32")
    parts.append(d.drop(columns=["MAC"]))
data = pd.concat(parts, ignore_index=True)
del parts
data = data.sort_values(["device", "fidx", "order"]).reset_index(drop=True)

dev_per_class = data.groupby("Type")["device"].nunique()
print("\nDevices per class (after cleaning):")
print(dev_per_class.sort_values().to_string())
print("Total flows:", len(data), " devices:", data["device"].nunique())
missing = classes - set(dev_per_class.index)
if missing:
    print("WARNING: no usable rows for", sorted(missing))

X = data[features].values
y = data["Type"].values
device = data["device"].values


def new_rf():
    return RandomForestClassifier(n_estimators=200, n_jobs=-1, random_state=SEED,
                                  class_weight="balanced_subsample")


def device_vote(model, Xte, dev_te, y_te):
    proba = pd.DataFrame(model.predict_proba(Xte), columns=model.classes_)
    proba["device"] = dev_te
    mean = proba.groupby("device").mean()
    pred = pd.Series(mean.values.argmax(axis=1), index=mean.index).map(lambda i: model.classes_[i])
    truth = pd.Series(y_te, index=dev_te).groupby(level=0).first().reindex(pred.index)
    return pred, truth


results = []

# ---------- A: random row split ----------
Xtr, Xte, ytr, yte = train_test_split(X, y, test_size=0.2, random_state=SEED, stratify=y)
m = new_rf().fit(Xtr, ytr)
p = m.predict(Xte)
results.append(("A. Random row split (same devices in train and test)", accuracy_score(yte, p),
                f1_score(yte, p, average="macro"), None))
print("\nA done")

# ---------- B: time split inside each device ----------
pos = data.groupby("device").cumcount() / data.groupby("device")["device"].transform("size")
test_mask = (pos >= 0.8).values
m = new_rf().fit(X[~test_mask], y[~test_mask])
p = m.predict(X[test_mask])
pred_d, truth_d = device_vote(m, X[test_mask], device[test_mask], y[test_mask])
results.append(("B. Time split per device (same devices, later flows)", accuracy_score(y[test_mask], p),
                f1_score(y[test_mask], p, average="macro"), float((pred_d == truth_d).mean())))
print("B done")

# ---------- C: unseen devices (only classes with 2+ devices) ----------
multi = set(dev_per_class[dev_per_class >= 2].index)
is_multi = np.isin(y, list(multi))
idx_multi = np.where(is_multi)[0]
gkf = GroupKFold(n_splits=FOLDS)
flow_true, flow_pred, dev_true, dev_pred = [], [], [], []
for k, (_, te_local) in enumerate(gkf.split(idx_multi, groups=device[idx_multi]), 1):
    te = idx_multi[te_local]
    tr = np.setdiff1d(np.arange(len(data)), te)
    m = new_rf().fit(X[tr], y[tr])
    flow_true.extend(y[te]); flow_pred.extend(m.predict(X[te]))
    pd_, td_ = device_vote(m, X[te], device[te], y[te])
    dev_pred.extend(pd_.values); dev_true.extend(td_.values)
    print(f"C fold {k}/{FOLDS} done")
flow_true, flow_pred = np.array(flow_true), np.array(flow_pred)
dev_true, dev_pred = np.array(dev_true), np.array(dev_pred)
results.append((f"C. Unseen devices ({len(multi)} classes with 2+ devices)", accuracy_score(flow_true, flow_pred),
                f1_score(flow_true, flow_pred, average="macro"), float((dev_true == dev_pred).mean())))

per_class = pd.DataFrame({"true": flow_true, "ok": flow_true == flow_pred}).groupby("true")["ok"].mean().rename("flow_accuracy")
per_dev = pd.DataFrame({"true": dev_true, "ok": dev_true == dev_pred}).groupby("true")["ok"].agg(["mean", "size"])
per_class = pd.concat([per_class, per_dev.rename(columns={"mean": "device_accuracy", "size": "devices_tested"}),
                       dev_per_class.rename("devices_in_data")], axis=1).sort_values("flow_accuracy")

# ---------- report ----------
summary = pd.DataFrame(results, columns=["test", "flow_accuracy", "macro_f1", "device_level_accuracy"])
print("\n==================== RESULTS ====================")
print(summary.round(4).to_string(index=False))
print("\nPer class, unseen-device test (C):")
print(per_class.round(3).to_string())
print("\nClasses with only ONE device cannot be tested on an unseen device:")
print(sorted(set(classes) - multi))
os.makedirs("docs", exist_ok=True)
summary.to_csv("docs/device_level_results.csv", index=False)
per_class.to_csv("docs/device_level_per_class.csv")
print("\nSaved docs/device_level_results.csv and docs/device_level_per_class.csv")

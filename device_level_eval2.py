"""Unseen-device test v2: fair folds + feature ablation.

The MAC address is used ONLY to decide which flows belong to which physical
device when splitting train/test. It is never a model input.

Three tests, from easiest to hardest:
  A. Random row split         (what we reported before: 89.2%) - same device in train and test
  B. Time split per device    (first 80% of each device's flows train, last 20% test)
  C. Unseen-device split      (whole devices held out; only classes with 2+ devices)

Run from the project root:   python device_level_eval2.py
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



multi = set(dev_per_class[dev_per_class >= 2].index)
idx_multi = np.where(np.isin(y, list(multi)))[0]

# fair folds: the devices of each class are spread over DIFFERENT folds, so a class
# always keeps most of its other devices in training
rng = np.random.default_rng(SEED)
fold_of = {}
for cls_name in sorted(multi):
    devs = sorted(data.loc[data["Type"] == cls_name, "device"].unique())
    rng.shuffle(devs)
    for i, dv in enumerate(devs):
        fold_of[dv] = i % FOLDS
fold_arr = np.array([fold_of.get(dv, -1) for dv in device])

SETS = {
    "all 79 features": features,
    "without SrcPort": [f for f in features if f != "SrcPort"],
    "without SrcPort and DstPort": [f for f in features if f not in ("SrcPort", "DstPort")],
}

summary, per_class_all = [], {}
for set_name, cols in SETS.items():
    Xs = data[cols].values
    ft, fp, dt, dp = [], [], [], []
    for k in range(FOLDS):
        te = idx_multi[fold_arr[idx_multi] == k]
        if len(te) == 0:
            continue
        tr = np.setdiff1d(np.arange(len(data)), te)
        m = new_rf().fit(Xs[tr], y[tr])
        ft.extend(y[te]); fp.extend(m.predict(Xs[te]))
        pd_, td_ = device_vote(m, Xs[te], device[te], y[te])
        dp.extend(pd_.values); dt.extend(td_.values)
        print(f"{set_name}: fold {k + 1}/{FOLDS} done")
    ft, fp, dt, dp = map(np.array, (ft, fp, dt, dp))
    summary.append((set_name, accuracy_score(ft, fp), f1_score(ft, fp, average="macro"), float((dt == dp).mean())))
    per_class_all[set_name] = pd.DataFrame({"t": dt, "ok": dt == dp}).groupby("t")["ok"].mean()

summary = pd.DataFrame(summary, columns=["feature_set", "flow_accuracy", "macro_f1", "device_level_accuracy"])
pc = pd.DataFrame(per_class_all)
pc["devices"] = dev_per_class
print("\n==================== UNSEEN-DEVICE RESULTS (fair folds) ====================")
print(summary.round(4).to_string(index=False))
print("\nDevice-level accuracy per class:")
print(pc.sort_values(pc.columns[0]).round(3).to_string())
os.makedirs("docs", exist_ok=True)
summary.to_csv("docs/unseen_device_results.csv", index=False)
pc.to_csv("docs/unseen_device_per_class.csv")
print("\nSaved docs/unseen_device_results.csv and docs/unseen_device_per_class.csv")
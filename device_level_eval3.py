"""Unseen-device test v3: classify WINDOWS of flows (mean/std of many flows) instead of single flows.

The MAC address is used ONLY to decide which flows belong to which physical
device when splitting train/test. It is never a model input.

Three tests, from easiest to hardest:
  A. Random row split         (what we reported before: 89.2%) - same device in train and test
  B. Time split per device    (first 80% of each device's flows train, last 20% test)
  C. Unseen-device split      (whole devices held out; only classes with 2+ devices)

Run from the project root:   python device_level_eval3.py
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




WINDOWS = [20, 50]
multi = set(dev_per_class[dev_per_class >= 2].index)

rng = np.random.default_rng(SEED)
fold_of = {}
for cls_name in sorted(multi):
    devs = sorted(data.loc[data["Type"] == cls_name, "device"].unique())
    rng.shuffle(devs)
    for i, dv in enumerate(devs):
        fold_of[dv] = i % FOLDS
dev_fold = pd.Series(fold_of)

# row indices of every device, in time order (data is already sorted that way)
dev_rows = data.groupby("device").indices


def make_windows(W):
    out = []  # (device, type, row indices)
    for dv, rows in dev_rows.items():
        for s0 in range(0, len(rows) - W + 1, W):
            out.append((dv, y[rows[s0]], rows[s0:s0 + W]))
    return out


def aggregate(wins, kind):
    mean = np.array([X[w[2]].mean(axis=0) for w in wins])
    if kind == "mean":
        return mean
    std = np.array([X[w[2]].std(axis=0) for w in wins])
    return np.hstack([mean, std])


win_sets = {W: make_windows(W) for W in WINDOWS}
for W, wins in win_sets.items():
    print(f"window size {W}: {len(wins)} windows")

recs = {}   # (method, W) -> lists


def add(key, win_true, win_pred, dev_ids, dev_proba_classes, proba):
    r = recs.setdefault(key, {"wt": [], "wp": [], "dev": [], "dpr": [], "classes": None})
    r["wt"].extend(win_true); r["wp"].extend(win_pred)
    r["dev"].extend(dev_ids); r["dpr"].append(proba); r["classes"] = dev_proba_classes


for k in range(FOLDS):
    test_devs = set(dev_fold.index[dev_fold == k])
    if not test_devs:
        continue
    flow_te = np.array([dv in test_devs for dv in device])
    flow_model = new_rf().fit(X[~flow_te], y[~flow_te])
    flow_proba = flow_model.predict_proba(X[flow_te])
    flow_pos = {row: j for j, row in enumerate(np.where(flow_te)[0])}
    for W, wins in win_sets.items():
        te_w = [i for i, w in enumerate(wins) if w[0] in test_devs]
        tr_w = [i for i, w in enumerate(wins) if w[0] not in test_devs]
        if not te_w:
            continue
        te_wins = [wins[i] for i in te_w]
        tr_wins = [wins[i] for i in tr_w]
        true = [w[1] for w in te_wins]
        devs = [w[0] for w in te_wins]
        # baseline: average the single-flow model over the window
        bp = np.array([flow_proba[[flow_pos[r] for r in w[2]]].mean(axis=0) for w in te_wins])
        bc = flow_model.classes_
        add(("single-flow model, averaged", W), true, bc[bp.argmax(axis=1)], devs, bc, bp)
        # new: model trained on window statistics
        for kind in ("mean", "mean+std"):
            Xtr, Xte = aggregate(tr_wins, kind), aggregate(te_wins, kind)
            m = new_rf().fit(Xtr, [w[1] for w in tr_wins])
            p = m.predict_proba(Xte)
            add((f"window model ({kind})", W), true, m.classes_[p.argmax(axis=1)], devs, m.classes_, p)
    print(f"fold {k + 1}/{FOLDS} done")

rows, per_class = [], {}
for (method, W), r in sorted(recs.items(), key=lambda kv: (kv[0][1], kv[0][0])):
    wt, wp = np.array(r["wt"]), np.array(r["wp"])
    proba = np.vstack(r["dpr"])
    df = pd.DataFrame(proba, columns=r["classes"]); df["device"] = r["dev"]; df["true"] = wt
    mean = df.groupby("device")[list(r["classes"])].mean()
    pred = pd.Series(np.array(r["classes"])[mean.values.argmax(axis=1)], index=mean.index)
    truth = df.groupby("device")["true"].first().reindex(pred.index)
    dev_acc = float((pred == truth).mean())
    rows.append((method, W, len(wt), accuracy_score(wt, wp), f1_score(wt, wp, average="macro"), dev_acc))
    per_class[f"{method} W={W}"] = pd.DataFrame({"t": truth, "ok": pred == truth}).groupby("t")["ok"].mean()

summary = pd.DataFrame(rows, columns=["method", "window_size", "windows_tested", "window_accuracy", "macro_f1", "device_level_accuracy"])
print("\n==================== WINDOW EXPERIMENT (unseen devices, fair folds) ====================")
print(summary.round(4).to_string(index=False))
pc = pd.DataFrame(per_class)
pc["devices"] = dev_per_class
print("\nDevice-level accuracy per class:")
print(pc.round(2).to_string())
os.makedirs("docs", exist_ok=True)
summary.to_csv("docs/window_experiment_results.csv", index=False)
pc.to_csv("docs/window_experiment_per_class.csv")
print("\nSaved docs/window_experiment_results.csv and docs/window_experiment_per_class.csv")
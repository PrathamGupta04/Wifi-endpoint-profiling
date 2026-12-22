import datetime
import json
import os
import uuid

import joblib
import numpy as np
import pandas as pd
from flask import Flask, g, jsonify, request
from flask_cors import CORS
from pymongo import MongoClient
from sklearn.model_selection import train_test_split

from auth import api_key_required, audit_event, init_auth, login_required
from ml_admin import decorate_live_device, init_ml_admin

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024  # reject request bodies over 5 MB

# only the dashboard may call this API from a browser (not every website)
ALLOWED_ORIGINS = os.environ.get(
    "ALLOWED_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173,http://localhost:5174,http://127.0.0.1:5174,http://localhost:5175,http://127.0.0.1:5175"
).split(",")
CORS(
    app,
    origins=ALLOWED_ORIGINS,
    allow_headers=["Content-Type", "Authorization", "X-API-Key"],
    methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    max_age=600,
)


@app.after_request
def add_security_headers(response):
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Cache-Control"] = "no-store"
    return response


rf_model = joblib.load("../models/random_forest.joblib")
label_encoder = joblib.load("../models/label_encoder.joblib")

client = MongoClient(os.environ.get("MONGO_URI", "mongodb://localhost:27017"))
db = client[os.environ.get("MONGO_DB", "wifi_endpoint_profiling")]
profiles_collection = db["device_profiles"]
live_devices_collection = db["live_devices"]
init_auth(app, db)  # users, login, roles, audit log
init_ml_admin(app, db, live_devices_collection)  # labels, ML mode, retrain

CONFIDENCE_THRESHOLD = 0.5
DATASET_PATH = "../data/processed/feature_matrix_v2.csv"

FEATURE_COLUMNS = [
    'SrcPort', 'DstPort', 'Protocol', 'FlowDuration', 'TotFwdPkts', 'TotBwdPkts',
    'TotLenFwdPkts', 'TotLenBwdPkts', 'FwdPktLenMax', 'FwdPktLenMin', 'FwdPktLenMean',
    'FwdPktLenStd', 'BwdPktLenMax', 'BwdPktLenMin', 'BwdPktLenMean', 'BwdPktLenStd',
    'FlowByts/s', 'FlowPkts/s', 'FlowIATMean', 'FlowIATStd', 'FlowIATMax', 'FlowIATMin',
    'FwdIATTot', 'FwdIATMean', 'FwdIATStd', 'FwdIATMax', 'FwdIATMin', 'BwdIATTot',
    'BwdIATMean', 'BwdIATStd', 'BwdIATMax', 'BwdIATMin', 'FwdPSHFlags', 'BwdPSHFlags',
    'FwdURGFlags', 'BwdURGFlags', 'FwdHeaderLen', 'BwdHeaderLen', 'FwdPkts/s', 'BwdPkts/s',
    'PktLenMin', 'PktLenMax', 'PktLenMean', 'PktLenStd', 'PktLenVar', 'FINFlagCnt',
    'SYNFlagCnt', 'RSTFlagCnt', 'PSHFlagCnt', 'ACKFlagCnt', 'URGFlagCnt', 'CWEFlagCount',
    'ECEFlagCnt', 'Down/UpRatio', 'PktSizeAvg', 'FwdSegSizeAvg', 'BwdSegSizeAvg',
    'FwdByts/bAvg', 'FwdPkts/bAvg', 'FwdBlkRateAvg', 'BwdByts/bAvg', 'BwdPkts/bAvg',
    'BwdBlkRateAvg', 'SubflowFwdPkts', 'SubflowFwdByts', 'SubflowBwdPkts', 'SubflowBwdByts',
    'InitFwdWinByts', 'InitBwdWinByts', 'FwdActDataPkts', 'FwdSegSizeMin', 'ActiveMean',
    'ActiveStd', 'ActiveMax', 'ActiveMin', 'IdleMean', 'IdleStd', 'IdleMax', 'IdleMin'
]

print("Number of features expected:", len(FEATURE_COLUMNS))
print("Model loaded successfully!")

_test_flows = None


def get_test_flows():
    """Held-out 20% of the dataset (same split as training). Loaded once, on first use."""
    global _test_flows
    if _test_flows is None:
        df = pd.read_csv(DATASET_PATH)
        X = df.drop(columns=["Type"])
        y = df["Type"]
        _, X_test, _, y_test = train_test_split(
            X, y, test_size=0.2, random_state=42, stratify=y
        )
        test = X_test.copy()
        test["Type"] = y_test
        _test_flows = test
    return _test_flows


def clean_features(features_dict):
    if not isinstance(features_dict, dict):
        raise ValueError("Features must be an object of feature_name: number")
    values = []
    for col in FEATURE_COLUMNS:
        value = features_dict.get(col, 0)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"Feature '{col}' must be a number")
        if not np.isfinite(value):
            raise ValueError(f"Feature '{col}' must be a finite number")
        values.append(value)
    return values


def build_profile(rows, data):
    probabilities = rf_model.predict_proba(np.array(rows)).mean(axis=0)

    best_index = int(np.argmax(probabilities))
    best_guess = str(label_encoder.classes_[best_index])
    confidence = float(probabilities[best_index])
    final_label = best_guess if confidence >= CONFIDENCE_THRESHOLD else "Unclassified"

    return {
        "profile_id": str(uuid.uuid4()),
        "predicted_device_type": final_label,
        "best_guess": best_guess,
        "confidence_score": round(confidence, 4),
        "class_probabilities": {
            str(name): round(float(p), 4)
            for name, p in zip(label_encoder.classes_, probabilities)
        },
        "flow_count": len(rows),
        "mac_address": data.get("mac_address", "unknown"),
        "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "source": data.get("source", "offline"),
    }


@app.route("/api/health", methods=["GET"])
def health():
    return jsonify({"status": "Server is running!"})


@app.route("/api/classify", methods=["POST"])
@login_required(["admin"])
def classify_device():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Request body must be JSON"}), 400

    try:
        rows = [clean_features(data.get("features", {}))]
    except ValueError as error:
        return jsonify({"error": str(error)}), 400

    profile = build_profile(rows, data)
    profiles_collection.insert_one(dict(profile))
    audit_event("classify", g.user["username"], f"{profile['predicted_device_type']} (1 flow)")
    return jsonify(profile), 201


@app.route("/api/classify-device", methods=["POST"])
@login_required(["admin"])
def classify_device_profile():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Request body must be JSON"}), 400

    flows = data.get("flows")
    if not isinstance(flows, list) or len(flows) == 0:
        return jsonify({"error": "'flows' must be a non-empty list"}), 400

    try:
        rows = [clean_features(flow) for flow in flows]
    except ValueError as error:
        return jsonify({"error": str(error)}), 400

    profile = build_profile(rows, data)

    # "save": false lets the dashboard try a classification without storing it
    if data.get("save", True) is False:
        return jsonify(profile), 200

    profiles_collection.insert_one(dict(profile))
    audit_event(
        "classify", g.user["username"],
        f"{profile['predicted_device_type']} ({len(rows)} flows, source={profile['source']})",
    )
    return jsonify(profile), 201


@app.route("/api/profiles", methods=["GET"])
@login_required()
def get_profiles():
    limit = int(request.args.get("limit", 50))
    profiles = list(
        profiles_collection.find({}, {"_id": 0})
        .sort("timestamp", -1)
        .limit(limit)
    )
    return jsonify(profiles), 200


@app.route("/api/stats", methods=["GET"])
@login_required()
def get_stats():
    profiles = list(profiles_collection.find({}, {"_id": 0}))
    total = len(profiles)

    type_counts = {}
    buckets = {"below 50%": 0, "50-70%": 0, "70-90%": 0, "90-100%": 0}
    confidence_sum = 0

    for profile in profiles:
        label = profile.get("predicted_device_type", "Unclassified")
        confidence = profile.get("confidence_score", 0)

        type_counts[label] = type_counts.get(label, 0) + 1
        confidence_sum += confidence

        if confidence < 0.5:
            buckets["below 50%"] += 1
        elif confidence < 0.7:
            buckets["50-70%"] += 1
        elif confidence < 0.9:
            buckets["70-90%"] += 1
        else:
            buckets["90-100%"] += 1

    return jsonify({
        "total_profiles": total,
        "average_confidence": round(confidence_sum / total, 4) if total else 0,
        "unclassified_count": type_counts.get("Unclassified", 0),
        "device_type_counts": type_counts,
        "confidence_buckets": buckets,
    }), 200


@app.route("/api/model-comparison", methods=["GET"])
@login_required()
def get_model_comparison():
    try:
        with open("../models/model_comparison.json") as file:
            return jsonify(json.load(file)), 200
    except FileNotFoundError:
        return jsonify({"error": "model_comparison.json not found"}), 404


@app.route("/api/device-types", methods=["GET"])
@login_required()
def get_device_types():
    return jsonify(sorted(str(name) for name in label_encoder.classes_)), 200


@app.route("/api/sample-flows", methods=["GET"])
@login_required(["admin"])
def get_sample_flows():
    device_type = request.args.get("type", "")
    try:
        count = max(1, min(int(request.args.get("count", 20)), 50))
    except ValueError:
        return jsonify({"error": "count must be a number"}), 400

    try:
        test = get_test_flows()
    except FileNotFoundError:
        return jsonify({"error": "Dataset file not found"}), 404

    subset = test[test["Type"] == device_type]
    if subset.empty:
        return jsonify({"error": f"Unknown device type '{device_type}'"}), 404

    sample = subset.sample(n=min(count, len(subset)))
    flows = sample.drop(columns=["Type"]).to_dict(orient="records")
    return jsonify({"type": device_type, "count": len(flows), "flows": flows}), 200


@app.route("/api/live-devices", methods=["POST"])
@api_key_required
def post_live_devices():
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not isinstance(data.get("devices"), list):
        return jsonify({"error": "'devices' must be a list"}), 400

    now = datetime.datetime.now(datetime.timezone.utc)
    saved = 0
    for device in data["devices"]:
        if not isinstance(device, dict) or not device.get("mac"):
            continue
        live_devices_collection.update_one(
            {"mac": device["mac"]},
            {
                "$set": {
                    "ip": device.get("ip", ""),
                    "hostname": device.get("hostname", ""),
                    "vendor_class": device.get("vendor_class", ""),
                    "device_type": device.get("device_type", "Unknown device"),
                    "reason": device.get("reason", ""),
                    "last_seen": now,
                },
                "$setOnInsert": {"first_seen": now},
            },
            upsert=True,
        )
        saved += 1
    return jsonify({"saved": saved}), 200


@app.route("/api/live-ml", methods=["POST"])
@api_key_required
def post_live_ml():
    """ml_watcher.py sends the ML prediction for devices that watcher.py already added."""
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not isinstance(data.get("devices"), list):
        return jsonify({"error": "'devices' must be a list"}), 400

    now = datetime.datetime.now(datetime.timezone.utc)
    updated = 0
    for device in data["devices"][:200]:
        if not isinstance(device, dict) or not isinstance(device.get("mac"), str):
            continue
        ml_type = device.get("ml_type")
        confidence = device.get("ml_confidence")
        flows = device.get("ml_flows", 0)
        top = device.get("ml_top", [])
        if not isinstance(ml_type, str) or len(ml_type) > 40:
            continue
        if confidence is not None and (isinstance(confidence, bool) or not isinstance(confidence, (int, float))
                                       or not 0 <= confidence <= 1):
            continue
        if isinstance(flows, bool) or not isinstance(flows, int) or flows < 0:
            continue
        if not isinstance(top, list):
            continue
        clean_top = [[str(t[0])[:40], float(t[1])] for t in top[:5]
                     if isinstance(t, list) and len(t) == 2 and isinstance(t[1], (int, float))]
        result = live_devices_collection.update_one(
            {"mac": device["mac"]},
            {"$set": {"ml_type": ml_type, "ml_confidence": confidence, "ml_flows": flows,
                      "ml_top": clean_top, "ml_updated": now}},
        )
        updated += result.matched_count
    return jsonify({"updated": updated}), 200


@app.route("/api/live-devices", methods=["GET"])
@login_required(allow_api_key=True)
def get_live_devices():
    seconds = int(request.args.get("seconds", 30))
    cutoff = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(seconds=seconds)
    devices = list(
        live_devices_collection.find({"last_seen": {"$gte": cutoff}}, {"_id": 0})
        .sort("last_seen", -1)
    )
    for device in devices:
        for field in ("last_seen", "first_seen", "ml_updated"):
            if isinstance(device.get(field), datetime.datetime):
                device[field] = device[field].replace(tzinfo=datetime.timezone.utc).isoformat()
        decorate_live_device(device)
    return jsonify(devices), 200


if __name__ == "__main__":
    # debug mode is OFF by default: the debugger console would let anyone run code.
    # For development only:  set FLASK_DEBUG=1
    app.run(host="127.0.0.1", port=5000, debug=os.environ.get("FLASK_DEBUG") == "1", use_reloader=False) 
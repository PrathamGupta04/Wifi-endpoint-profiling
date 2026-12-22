"""Live ML administration: device labels, learning/deployment mode, retrain, restore, status.

Who can do what:
  admin    - set labels, change mode, retrain, restore an older model
  viewer   - read the status
  watcher  - (API key) read the settings and ask for a retrain in deployment mode
"""
import datetime
import os
import re
import subprocess
import sys
import threading

from flask import Blueprint, g, jsonify, request

from auth import audit_event, login_required

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)
import ml_common  # noqa: E402  (lives in the project root)

MAC_RE = re.compile(r"^[0-9a-f]{2}(:[0-9a-f]{2}){5}$")
MODES = ("learning", "deployment")
ml_bp = Blueprint("ml_admin", __name__)
_train_lock = threading.Lock()
labels = settings = status = live = None


def utcnow():
    return datetime.datetime.now(datetime.timezone.utc)


def iso(value):
    if isinstance(value, datetime.datetime):
        return value.replace(tzinfo=datetime.timezone.utc).isoformat()
    return value


def get_settings():
    doc = settings.find_one({"_id": "settings"}) or {}
    return {"mode": doc.get("mode", "learning"), "auto_retrain_hours": doc.get("auto_retrain_hours", 6)}


def label_for(mac):
    doc = labels.find_one({"mac": mac})
    return doc["label"] if doc else None


def decorate_live_device(device):
    """Add the admin label and the final DHCP+ML decision to one live-devices row."""
    device["label"] = label_for(device.get("mac", ""))
    dhcp_class = ml_common.class_from_dhcp(device.get("device_type"), device.get("reason"))
    fresh = ml_common.ml_is_fresh(device.get("ml_updated"))
    other = ml_common.other_type_from_dhcp(device.get("device_type"), device.get("reason"))
    final, source, review = ml_common.fuse(device["label"], dhcp_class, device.get("ml_type"), fresh, other)
    device["dhcp_class"] = dhcp_class
    device["final_type"], device["final_source"], device["needs_review"] = final, source, review
    return device


# ---------- labels ----------
@ml_bp.route("/api/device-labels", methods=["POST"])
@login_required(roles=["admin"])
def set_label():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Request body must be JSON"}), 400
    mac, label = data.get("mac"), data.get("label")
    if not isinstance(mac, str) or not MAC_RE.match(mac.lower()):
        return jsonify({"error": "Invalid MAC address"}), 400
    if not isinstance(label, str) or (label and label not in ml_common.CLASSES):
        return jsonify({"error": f"label must be one of {list(ml_common.CLASSES)} or empty"}), 400
    mac = mac.lower()
    if label:
        labels.update_one({"mac": mac}, {"$set": {"label": label, "by": g.user["username"], "updated": utcnow()}},
                          upsert=True)
    else:
        labels.delete_one({"mac": mac})
    audit_event("device_label", g.user["username"], f"{mac} -> {label or 'cleared'}")
    return jsonify({"mac": mac, "label": label or None}), 200


# ---------- settings ----------
@ml_bp.route("/api/ml/settings", methods=["GET"])
@login_required(allow_api_key=True)
def read_settings():
    return jsonify(get_settings()), 200


@ml_bp.route("/api/ml/settings", methods=["POST"])
@login_required(roles=["admin"])
def write_settings():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Request body must be JSON"}), 400
    update = {}
    if "mode" in data:
        if data["mode"] not in MODES:
            return jsonify({"error": f"mode must be one of {list(MODES)}"}), 400
        update["mode"] = data["mode"]
    if "auto_retrain_hours" in data:
        hours = data["auto_retrain_hours"]
        if isinstance(hours, bool) or not isinstance(hours, int) or not 0 <= hours <= 168:
            return jsonify({"error": "auto_retrain_hours must be 0-168 (0 = off)"}), 400
        update["auto_retrain_hours"] = hours
    if not update:
        return jsonify({"error": "Nothing to change"}), 400
    settings.update_one({"_id": "settings"}, {"$set": update}, upsert=True)
    audit_event("ml_settings", g.user["username"], str(update))
    return jsonify(get_settings()), 200


# ---------- retrain ----------
def _run_training(log_path):
    command = [sys.executable, "train_own_model.py", "--auto"]
    try:
        with open(log_path, "w") as log:
            code = subprocess.run(command, cwd=PROJECT_ROOT, stdout=log, stderr=subprocess.STDOUT).returncode
        with open(log_path) as log:
            tail = log.read()[-3000:]
        info = ml_common.read_info(PROJECT_ROOT)
        last = (info.get("versions") or [{}])[-1]
        status.update_one({"_id": "train"}, {"$set": {
            "state": "done" if code == 0 else "failed",
            "finished": utcnow(), "exit_code": code, "log_tail": tail,
            "result": {"version": last.get("version"), "deployed": last.get("deployed"),
                       "reason": last.get("deploy_reason"), "score": last.get("score")} if code == 0 else None,
        }}, upsert=True)
    except Exception as error:  # never leave the status stuck on "running"
        status.update_one({"_id": "train"}, {"$set": {"state": "failed", "finished": utcnow(),
                                                      "log_tail": str(error)}}, upsert=True)
    finally:
        _train_lock.release()


@ml_bp.route("/api/ml/retrain", methods=["POST"])
@login_required(roles=["admin"], allow_api_key=True)
def retrain():
    if not _train_lock.acquire(blocking=False):
        return jsonify({"error": "Training is already running"}), 409
    os.makedirs(os.path.join(PROJECT_ROOT, "logs"), exist_ok=True)
    stamp = utcnow().strftime("%Y%m%d_%H%M%S")
    log_path = os.path.join(PROJECT_ROOT, "logs", f"train_{stamp}.log")
    who = g.user["username"] if g.get("user") else "watcher (auto)"
    status.update_one({"_id": "train"}, {"$set": {"state": "running", "started": utcnow(), "by": who,
                                                  "finished": None, "result": None, "log_tail": ""}}, upsert=True)
    audit_event("ml_retrain", who if g.get("user") else None, who)
    threading.Thread(target=_run_training, args=(log_path,), daemon=True).start()
    return jsonify({"state": "running"}), 202


@ml_bp.route("/api/ml/restore", methods=["POST"])
@login_required(roles=["admin"])
def restore():
    if _train_lock.locked():
        return jsonify({"error": "Wait until training has finished"}), 409
    version = ml_common.restore_previous(PROJECT_ROOT)
    if not version:
        return jsonify({"error": "There is no earlier model to go back to"}), 404
    audit_event("ml_restore", g.user["username"], version)
    return jsonify({"active_version": version}), 200


@ml_bp.route("/api/ml/activate", methods=["POST"])
@login_required(roles=["admin"])
def activate():
    """Put any saved model version into use (for example one the safe-deploy rule did not use)."""
    if _train_lock.locked():
        return jsonify({"error": "Wait until training has finished"}), 409
    data = request.get_json(silent=True)
    version = data.get("version") if isinstance(data, dict) else None
    if not isinstance(version, str) or not re.fullmatch(r"[A-Za-z0-9_]{1,40}", version):
        return jsonify({"error": "Invalid version"}), 400
    if not ml_common.use_version(version, PROJECT_ROOT):
        return jsonify({"error": "Unknown version"}), 404
    audit_event("ml_activate", g.user["username"], version)
    return jsonify({"active_version": version}), 200


# ---------- status ----------
@ml_bp.route("/api/ml/status", methods=["GET"])
@login_required(allow_api_key=True)
def ml_status():
    info = ml_common.read_info(PROJECT_ROOT)
    train = status.find_one({"_id": "train"}, {"_id": 0}) or {"state": "never"}
    for key in ("started", "finished"):
        train[key] = iso(train.get(key))

    index = ml_common.read_auto_index(PROJECT_ROOT)
    mode = get_settings()["mode"]
    devices = []
    for dev_id, entry in index.items():
        mac = entry.get("mac", "")
        label = label_for(mac)
        row = live.find_one({"mac": mac}, {"_id": 0, "device_type": 1, "reason": 1, "hostname": 1}) or {}
        dhcp_class = ml_common.class_from_dhcp(row.get("device_type"), row.get("reason"))
        used_as = label if label else (dhcp_class if mode == "deployment" else None)
        devices.append({"device_id": dev_id, "hostname": row.get("hostname", ""), "flows": entry.get("rows", 0),
                        "label": label, "dhcp_class": dhcp_class,
                        "training_label": used_as,
                        "label_source": "admin" if label else ("dhcp" if used_as else "not used")})
    devices.sort(key=lambda d: -d["flows"])
    return jsonify({
        "settings": get_settings(),
        "training": train,
        "model": {
            "active_version": info.get("active_version"),
            "trained_at": info.get("trained_at"),
            "classes": info.get("classes", []),
            "honest_test": (info["active"].get("honest_test") or {}) if info.get("active") else info.get("honest_test"),
            "versions": [dict({k: v.get(k) for k in ("version", "score", "score_basis", "deployed", "deploy_reason",
                                                     "devices")},
                              devices_tested=((v.get("honest_test") or {}).get("unseen_devices_tested")))
                         for v in info.get("versions", [])[-6:]],
            "can_restore": len([v for v in info.get("versions", []) if v.get("deployed")]) > 1,
        },
        "auto_data": {"devices": devices, "total_flows": sum(d["flows"] for d in devices),
                      "labelled_devices": sum(1 for d in devices if d["training_label"])},
    }), 200


def init_ml_admin(app, db, live_collection):
    global labels, settings, status, live
    labels = db["device_labels"]
    settings = db["ml_settings"]
    status = db["ml_status"]
    live = live_collection
    labels.create_index("mac", unique=True)
    # a server restart while training was running must not leave "running" forever
    status.update_one({"_id": "train", "state": "running"},
                      {"$set": {"state": "failed", "log_tail": "Server restarted during training"}})
    app.register_blueprint(ml_bp)
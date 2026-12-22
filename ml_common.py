"""Shared rules for the live ML system (used by the backend, ml_watcher.py and train_own_model.py)."""
import datetime
import hashlib
import json
import os
import shutil

CLASSES = ("smartphone", "laptop", "tablet")          # labels a person can give (dashboard dropdown)
# What the ML model learns. Phones and tablets send almost the same traffic (same apps, same OS
# services), so the model learns "mobile" vs "laptop"; DHCP (hostname) tells phone from tablet.
ML_GROUP = {"smartphone": "mobile", "tablet": "mobile", "laptop": "laptop"}
ML_CLASSES = ("mobile", "laptop")


def group_of(name):
    """smartphone/tablet -> mobile, laptop -> laptop (also accepts an ML class directly)."""
    return ML_GROUP.get(name, name)
AUTO_DIR = os.path.join("data", "auto_flows")            # flows saved automatically by ml_watcher.py
AUTO_INDEX = os.path.join(AUTO_DIR, "index.json")
MAX_ROWS_PER_DEVICE = 20000                             # stop saving a device after this many flows
MODEL_PATH = os.path.join("models", "own_rf.joblib")
INFO_PATH = os.path.join("models", "own_model_info.json")
VERSIONS_DIR = os.path.join("models", "own_versions")
ML_FRESH_SECONDS = 180                                  # an ML prediction older than this is ignored
DHCP_PORTS = {67, 68}


def device_id(mac):
    """Short anonymous id for a device's flow file (the MAC itself is not written in the file name)."""
    return hashlib.sha256(mac.strip().lower().encode()).hexdigest()[:12]


def class_from_dhcp(device_type, reason=""):
    """Turn the DHCP fingerprint label into one of CLASSES, or None when DHCP had no clue."""
    text = (device_type or "").lower()
    if not text or "unknown" in text or "no clue" in (reason or "").lower():
        return None
    if "tablet" in text or "ipad" in text:
        return "tablet"
    if "laptop" in text or "pc" in text or "mac" in text or "windows" in text:
        return "laptop"
    if "phone" in text:
        return "smartphone"
    return None


def other_type_from_dhcp(device_type, reason=""):
    """A DHCP type the live ML model does not know (printer, smart TV, IoT ...), else None."""
    if class_from_dhcp(device_type, reason) or not device_type or "unknown" in device_type.lower():
        return None
    return device_type.replace("(probable)", "").strip().lower()


def drop_dhcp(flows):
    """DHCP is what gives the labels, so the model must not learn from DHCP packets themselves."""
    if flows is None or flows.empty:
        return flows
    mask = flows["SrcPort"].isin(DHCP_PORTS) | flows["DstPort"].isin(DHCP_PORTS)
    return flows[~mask]


def ml_is_fresh(ml_updated):
    if not ml_updated:
        return False
    if isinstance(ml_updated, str):
        try:
            ml_updated = datetime.datetime.fromisoformat(ml_updated)
        except ValueError:
            return False
    if ml_updated.tzinfo is None:
        ml_updated = ml_updated.replace(tzinfo=datetime.timezone.utc)
    age = datetime.datetime.now(datetime.timezone.utc) - ml_updated
    return age.total_seconds() <= ML_FRESH_SECONDS


def fuse(label, dhcp_class, ml_type, ml_fresh, dhcp_other=None):
    """Final decision from: admin label, DHCP class and ML prediction.
    dhcp_other: a type DHCP recognised that the live ML does not know (printer, TV ...).
    Returns (final_type, source, needs_review)."""
    if label in CLASSES:
        return label, "confirmed by admin", False
    if dhcp_other:
        return dhcp_other, "DHCP (the live ML does not know this type)", False
    # older models answer smartphone/tablet/laptop, newer ones mobile/laptop: both are accepted
    ml_class = ml_type if (ml_fresh and (ml_type in CLASSES or ml_type in ML_CLASSES)) else None
    if dhcp_class and ml_class:
        if group_of(dhcp_class) == group_of(ml_class):
            return dhcp_class, "DHCP + ML agree", False         # DHCP gives the finer type (phone/tablet)
        return "conflict", f"DHCP says {dhcp_class}, ML says {ml_class}", True
    if dhcp_class:
        return dhcp_class, "DHCP only", False
    if ml_class:
        source = "ML only: phone or tablet" if ml_class == "mobile" else "ML only (DHCP had no clue)"
        return ml_class, source, False
    if ml_fresh and ml_type == "Collecting":
        return "unknown", "collecting traffic", False
    if ml_fresh and ml_type == "Uncertain":
        return "unknown", "ML uncertain, DHCP no clue", True
    return "unknown", "no clue yet", True


# ---------- model versions ----------
def read_info(root="."):
    try:
        with open(os.path.join(root, INFO_PATH)) as file:
            return json.load(file)
    except (OSError, ValueError):
        return {}


def write_info(info, root="."):
    os.makedirs(os.path.join(root, "models"), exist_ok=True)
    tmp = os.path.join(root, INFO_PATH + ".tmp")
    with open(tmp, "w") as file:
        json.dump(info, file, indent=2)
    os.replace(tmp, os.path.join(root, INFO_PATH))


def activate_version(version, root="."):
    """Copy a saved version over the live model file (ml_watcher reloads it automatically)."""
    src = os.path.join(root, VERSIONS_DIR, f"own_rf_{version}.joblib")
    tmp = os.path.join(root, MODEL_PATH + ".tmp")
    shutil.copyfile(src, tmp)
    os.replace(tmp, os.path.join(root, MODEL_PATH))


def use_version(version, root="."):
    """Put a saved version into use and make the summary describe it. Returns False if unknown."""
    info = read_info(root)
    entry = next((v for v in info.get("versions", []) if v["version"] == version), None)
    if entry is None or not os.path.exists(os.path.join(root, VERSIONS_DIR, f"own_rf_{version}.joblib")):
        return False
    activate_version(version, root)
    entry["deployed"] = True
    info["active_version"] = version
    info["active"] = entry
    # the summary fields must describe the model that is now in use
    info["honest_test"] = entry.get("honest_test") or {}
    info["classes"] = entry.get("classes", info.get("classes", []))
    info["trained_at"] = entry.get("trained_at")
    write_info(info, root)
    return True


def restore_previous(root="."):
    """Go back to the version that was in use before the current one. Returns the version or None."""
    info = read_info(root)
    names = [v["version"] for v in info.get("versions", []) if v.get("deployed")]
    active = info.get("active_version")
    position = names.index(active) if active in names else len(names)
    if position == 0:
        return None
    target = names[position - 1]
    return target if use_version(target, root) else None


def read_auto_index(root="."):
    try:
        with open(os.path.join(root, AUTO_INDEX)) as file:
            return json.load(file)
    except (OSError, ValueError):
        return {}


def write_auto_index(index, root="."):
    os.makedirs(os.path.join(root, AUTO_DIR), exist_ok=True)
    tmp = os.path.join(root, AUTO_INDEX + ".tmp")
    with open(tmp, "w") as file:
        json.dump(index, file, indent=2)
    os.replace(tmp, os.path.join(root, AUTO_INDEX))
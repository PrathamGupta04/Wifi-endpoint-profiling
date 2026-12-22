"""Authentication and authorisation for the Flask API.

Who can do what:
  admin   - everything (classify, manage users, read the audit log)
  viewer  - read-only dashboard
  watcher - the watcher.py script, identified by an API key (machine to machine)
"""
import datetime
import hmac
import json
import os
import re
import secrets
import time
import uuid
from functools import wraps

import jwt
from flask import Blueprint, g, jsonify, request
from pymongo.errors import DuplicateKeyError
from werkzeug.security import check_password_hash, generate_password_hash

# ---------- settings ----------
TOKEN_MINUTES = 30          # a login token stops working after this
MAX_FAILED_ATTEMPTS = 5     # wrong passwords before the account is locked
LOCK_MINUTES = 15           # how long the lock lasts
LOGIN_LIMIT = 20            # login requests allowed per IP ...
LOGIN_WINDOW = 60           # ... per this many seconds
ROLES = ("admin", "viewer")
USERNAME_RE = re.compile(r"^[a-z0-9_.-]{3,32}$")
UTC = datetime.timezone.utc

SECRETS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "secrets.json")


def utcnow():
    return datetime.datetime.now(UTC)


def as_utc(value):
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=UTC)


# ---------- secrets (never written in the code) ----------
def load_secrets():
    """Read secrets.json; create it with random values the first time."""
    data = {}
    if os.path.exists(SECRETS_FILE):
        with open(SECRETS_FILE) as file:
            data = json.load(file)
    changed = False
    for key in ("jwt_secret", "watcher_api_key"):
        if key not in data:
            data[key] = secrets.token_urlsafe(48)
            changed = True
    if changed:
        with open(SECRETS_FILE, "w") as file:
            json.dump(data, file, indent=2)
    return {
        "jwt_secret": os.environ.get("JWT_SECRET", data["jwt_secret"]),
        "watcher_api_key": os.environ.get("WATCHER_API_KEY", data["watcher_api_key"]),
    }


_config = load_secrets()
JWT_SECRET = _config["jwt_secret"]
WATCHER_KEY = _config["watcher_api_key"]

# a fake hash, used so that "unknown user" takes as long as "wrong password"
DUMMY_HASH = generate_password_hash("not-a-real-password")

auth_bp = Blueprint("auth", __name__)
users = audit = revoked = None


def init_auth(app, db):
    global users, audit, revoked
    users = db["users"]
    audit = db["audit_log"]
    revoked = db["revoked_tokens"]
    users.create_index("username", unique=True)
    audit.create_index("timestamp")
    revoked.create_index("jti", unique=True)
    revoked.create_index("expires_at", expireAfterSeconds=0)  # old entries delete themselves
    app.register_blueprint(auth_bp)


# ---------- helpers ----------
def client_ip():
    return request.remote_addr or "unknown"


def audit_event(action, username=None, detail="", ok=True):
    audit.insert_one({
        "timestamp": utcnow(),
        "action": action,
        "username": username,
        "ip": client_ip(),
        "ok": ok,
        "detail": detail,
    })


def valid_username(value):
    return isinstance(value, str) and bool(USERNAME_RE.match(value.strip().lower()))


def password_problem(password):
    if not isinstance(password, str):
        return "Password must be text"
    if len(password) < 8:
        return "Password must be at least 8 characters"
    if len(password) > 128:
        return "Password must be at most 128 characters"
    if not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
        return "Password must contain both letters and numbers"
    return None


def create_user_doc(username, password, role):
    return {
        "username": username,
        "password_hash": generate_password_hash(password),  # salted hash, never the password
        "role": role,
        "disabled": False,
        "failed_attempts": 0,
        "locked_until": None,
        "created_at": utcnow(),
        "last_login": None,
        "password_changed_at": None,
    }


def public_user(user):
    locked_until = as_utc(user.get("locked_until"))
    last_login = as_utc(user.get("last_login"))
    created = as_utc(user.get("created_at"))
    return {
        "username": user["username"],
        "role": user["role"],
        "disabled": bool(user.get("disabled")),
        "locked": bool(locked_until and locked_until > utcnow()),
        "last_login": last_login.isoformat() if last_login else None,
        "created_at": created.isoformat() if created else None,
    }


_attempts = {}


def is_rate_limited(ip):
    now = time.time()
    recent = [t for t in _attempts.get(ip, []) if now - t < LOGIN_WINDOW]
    recent.append(now)
    _attempts[ip] = recent
    return len(recent) > LOGIN_LIMIT


def make_token(user):
    now = utcnow()
    payload = {
        "sub": user["username"],
        "role": user["role"],
        "jti": uuid.uuid4().hex,
        "iat": now,
        "exp": now + datetime.timedelta(minutes=TOKEN_MINUTES),
    }
    return jwt.encode(payload, JWT_SECRET, algorithm="HS256")


def api_key_is_valid():
    provided = request.headers.get("X-API-Key", "")
    return bool(provided) and hmac.compare_digest(provided.encode(), WATCHER_KEY.encode())


# ---------- decorators ----------
def login_required(roles=None, allow_api_key=False):
    """Require a valid login token (and, optionally, one of the given roles)."""
    def decorator(view):
        @wraps(view)
        def wrapper(*args, **kwargs):
            if allow_api_key and api_key_is_valid():
                g.user = None
                return view(*args, **kwargs)

            header = request.headers.get("Authorization", "")
            if not header.startswith("Bearer "):
                return jsonify({"error": "Authentication required"}), 401
            token = header[7:].strip()
            try:
                claims = jwt.decode(
                    token, JWT_SECRET, algorithms=["HS256"],  # only HS256 - blocks "alg: none"
                    options={"require": ["exp", "iat", "sub", "jti"]},
                )
            except jwt.ExpiredSignatureError:
                return jsonify({"error": "Session expired. Please sign in again."}), 401
            except jwt.InvalidTokenError:
                return jsonify({"error": "Invalid token"}), 401

            if revoked.find_one({"jti": claims["jti"]}):
                return jsonify({"error": "Session ended. Please sign in again."}), 401

            user = users.find_one({"username": claims["sub"]})
            if not user or user.get("disabled"):
                return jsonify({"error": "Account is disabled or removed"}), 401

            changed = as_utc(user.get("password_changed_at"))
            if changed and claims["iat"] < int(changed.timestamp()):
                return jsonify({"error": "Password was changed. Please sign in again."}), 401

            # the role comes from the database, not from the token,
            # so a role change takes effect immediately
            if roles and user["role"] not in roles:
                audit_event("access_denied", user["username"], f"{request.method} {request.path}", ok=False)
                return jsonify({"error": "You do not have permission to do this"}), 403

            g.user = user
            g.claims = claims
            return view(*args, **kwargs)
        return wrapper
    return decorator


def api_key_required(view):
    """For the watcher script: it sends an API key instead of a user login."""
    @wraps(view)
    def wrapper(*args, **kwargs):
        if not api_key_is_valid():
            audit_event("watcher_rejected", detail=request.path, ok=False)
            return jsonify({"error": "Invalid or missing API key"}), 401
        return view(*args, **kwargs)
    return wrapper


def _other_active_admins(exclude_username):
    return users.count_documents({"role": "admin", "disabled": {"$ne": True}, "username": {"$ne": exclude_username}})


# ---------- routes ----------
@auth_bp.route("/api/auth/login", methods=["POST"])
def login():
    if is_rate_limited(client_ip()):
        audit_event("login_rate_limited", detail="too many attempts from this IP", ok=False)
        response = jsonify({"error": "Too many login attempts. Please wait a minute."})
        response.headers["Retry-After"] = str(LOGIN_WINDOW)
        return response, 429

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Request body must be JSON"}), 400

    username = data.get("username")
    password = data.get("password")
    # both must be plain text: this blocks NoSQL injection such as {"$ne": ""}
    if (not isinstance(username, str) or not isinstance(password, str)
            or not username.strip() or not password
            or len(username) > 64 or len(password) > 128):
        return jsonify({"error": "Username and password are required"}), 400

    username = username.strip().lower()
    user = users.find_one({"username": username})
    now = utcnow()

    if user:
        locked_until = as_utc(user.get("locked_until"))
        if locked_until and locked_until > now:
            minutes = int((locked_until - now).total_seconds() // 60) + 1
            audit_event("login_blocked", username, "account is locked", ok=False)
            return jsonify({"error": f"Account locked after too many failed attempts. Try again in {minutes} minute(s)."}), 423

    password_ok = check_password_hash(user["password_hash"] if user else DUMMY_HASH, password)
    if not user or not password_ok or user.get("disabled"):
        if user:
            attempts = user.get("failed_attempts", 0) + 1
            changes = {"failed_attempts": attempts}
            if attempts >= MAX_FAILED_ATTEMPTS:
                changes = {"failed_attempts": 0, "locked_until": now + datetime.timedelta(minutes=LOCK_MINUTES)}
                audit_event("account_locked", username, f"{MAX_FAILED_ATTEMPTS} failed attempts", ok=False)
            users.update_one({"username": username}, {"$set": changes})
        audit_event("login_failed", username, ok=False)
        # the same message for "no such user" and "wrong password"
        return jsonify({"error": "Invalid username or password"}), 401

    users.update_one({"username": username}, {"$set": {"failed_attempts": 0, "locked_until": None, "last_login": now}})
    audit_event("login_success", username)
    return jsonify({
        "token": make_token(user),
        "expires_in": TOKEN_MINUTES * 60,
        "user": public_user({**user, "last_login": now}),
    }), 200


@auth_bp.route("/api/auth/me", methods=["GET"])
@login_required()
def me():
    expires = datetime.datetime.fromtimestamp(g.claims["exp"], UTC)
    return jsonify({**public_user(g.user), "expires_at": expires.isoformat()}), 200


def _revoke_current_token():
    revoked.insert_one({
        "jti": g.claims["jti"],
        "expires_at": datetime.datetime.fromtimestamp(g.claims["exp"], UTC),
    })


@auth_bp.route("/api/auth/logout", methods=["POST"])
@login_required()
def logout():
    _revoke_current_token()
    audit_event("logout", g.user["username"])
    return jsonify({"message": "Signed out"}), 200


@auth_bp.route("/api/auth/change-password", methods=["POST"])
@login_required()
def change_password():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Request body must be JSON"}), 400
    current = data.get("current_password")
    new = data.get("new_password")
    if not isinstance(current, str) or not isinstance(new, str):
        return jsonify({"error": "Current and new password are required"}), 400

    if not check_password_hash(g.user["password_hash"], current):
        audit_event("password_change_failed", g.user["username"], "wrong current password", ok=False)
        return jsonify({"error": "Current password is incorrect"}), 400
    problem = password_problem(new)
    if problem:
        return jsonify({"error": problem}), 400
    if new == current:
        return jsonify({"error": "New password must be different from the current one"}), 400

    users.update_one(
        {"username": g.user["username"]},
        {"$set": {"password_hash": generate_password_hash(new), "password_changed_at": utcnow()}},
    )
    _revoke_current_token()
    audit_event("password_changed", g.user["username"])
    return jsonify({"message": "Password changed. Please sign in again."}), 200


@auth_bp.route("/api/users", methods=["GET"])
@login_required(["admin"])
def list_users():
    return jsonify([public_user(u) for u in users.find({}).sort("username", 1)]), 200


@auth_bp.route("/api/users", methods=["POST"])
@login_required(["admin"])
def create_user():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Request body must be JSON"}), 400
    username = data.get("username")
    password = data.get("password")
    role = data.get("role", "viewer")
    if not valid_username(username):
        return jsonify({"error": "Username must be 3-32 characters: letters, numbers, dot, dash or underscore"}), 400
    if role not in ROLES:
        return jsonify({"error": "Role must be admin or viewer"}), 400
    problem = password_problem(password)
    if problem:
        return jsonify({"error": problem}), 400

    username = username.strip().lower()
    if users.find_one({"username": username}):
        return jsonify({"error": "That username already exists"}), 409
    try:
        users.insert_one(create_user_doc(username, password, role))
    except DuplicateKeyError:
        return jsonify({"error": "That username already exists"}), 409
    audit_event("user_created", g.user["username"], f"{username} ({role})")
    return jsonify(public_user(users.find_one({"username": username}))), 201


@auth_bp.route("/api/users/<username>", methods=["PATCH"])
@login_required(["admin"])
def update_user(username):
    target = users.find_one({"username": username})
    if not target:
        return jsonify({"error": "User not found"}), 404
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Request body must be JSON"}), 400

    changes = {}
    details = []
    is_self = username == g.user["username"]

    if "disabled" in data:
        if not isinstance(data["disabled"], bool):
            return jsonify({"error": "'disabled' must be true or false"}), 400
        if data["disabled"] and (is_self or (target["role"] == "admin" and not _other_active_admins(username))):
            return jsonify({"error": "You cannot disable yourself or the last active admin"}), 400
        changes["disabled"] = data["disabled"]
        details.append("disabled" if data["disabled"] else "enabled")

    if "role" in data:
        if data["role"] not in ROLES:
            return jsonify({"error": "Role must be admin or viewer"}), 400
        if data["role"] != target["role"] and (is_self or (target["role"] == "admin" and not _other_active_admins(username))):
            return jsonify({"error": "You cannot change your own role or demote the last admin"}), 400
        changes["role"] = data["role"]
        details.append(f"role={data['role']}")

    if data.get("unlock") is True:
        changes.update({"locked_until": None, "failed_attempts": 0})
        details.append("unlocked")

    if not changes:
        return jsonify({"error": "Nothing to change"}), 400
    users.update_one({"username": username}, {"$set": changes})
    audit_event("user_updated", g.user["username"], f"{username}: {', '.join(details)}")
    return jsonify(public_user(users.find_one({"username": username}))), 200


@auth_bp.route("/api/users/<username>", methods=["DELETE"])
@login_required(["admin"])
def delete_user(username):
    target = users.find_one({"username": username})
    if not target:
        return jsonify({"error": "User not found"}), 404
    if username == g.user["username"] or (target["role"] == "admin" and not _other_active_admins(username)):
        return jsonify({"error": "You cannot delete yourself or the last active admin"}), 400
    users.delete_one({"username": username})
    audit_event("user_deleted", g.user["username"], username)
    return jsonify({"message": "User deleted"}), 200


@auth_bp.route("/api/audit-log", methods=["GET"])
@login_required(["admin"])
def get_audit_log():
    try:
        limit = max(1, min(int(request.args.get("limit", 100)), 500))
    except ValueError:
        return jsonify({"error": "limit must be a number"}), 400
    rows = []
    for item in audit.find({}, {"_id": 0}).sort("timestamp", -1).limit(limit):
        item["timestamp"] = as_utc(item["timestamp"]).isoformat()
        rows.append(item)
    return jsonify(rows), 200
"""Security tests for the login system. Run with the Flask server running:

    python test_security.py

It signs in as an admin, creates two temporary test users, runs the checks and
deletes the temporary users again. The last test waits about a minute so the
login rate limit resets (add --no-wait to skip that wait).
"""
import csv
import datetime
import json
import secrets
import sys
import time
import uuid

import jwt
import requests

from api_client import BASE, login

admin = login()
results = []


def call(method, path, **kwargs):
    return requests.request(method, f"{BASE}{path}", timeout=15, **kwargs)


def record(test_id, description, expected, actual, passed):
    results.append([test_id, description, expected, actual, "PASS" if passed else "FAIL"])


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def sign_in(username, password):
    return call("POST", "/api/auth/login", json={"username": username, "password": password})


# ---- set up two temporary users ----
VIEWER, LOCKED = "sec_viewer", "sec_lock"
good_password = "Test" + secrets.token_hex(6) + "9"
for name in (VIEWER, LOCKED):
    call("DELETE", f"/api/users/{name}", headers=admin)
    created = call("POST", "/api/users", headers=admin, json={"username": name, "password": good_password, "role": "viewer"})
    if created.status_code != 201:
        raise SystemExit(f"Could not create test user {name}: {created.status_code} {created.text}")

with open("secrets.json") as file:
    server_secret = json.load(file)
api_key = server_secret["watcher_api_key"]
now = datetime.datetime.now(datetime.timezone.utc)


def forged(sub, exp_delta, algorithm="HS256"):
    payload = {"sub": sub, "role": "admin", "jti": uuid.uuid4().hex,
               "iat": now + exp_delta - datetime.timedelta(minutes=30), "exp": now + exp_delta}
    key = None if algorithm == "none" else server_secret["jwt_secret"]
    return jwt.encode(payload, key, algorithm=algorithm)


# ---- login checks ----
r = call("GET", "/api/stats")
record("SEC01", "Request without a token", "401", r.status_code, r.status_code == 401)

r = call("GET", "/api/stats", headers=bearer("garbage"))
record("SEC02", "Request with a made-up token", "401", r.status_code, r.status_code == 401)

wrong = sign_in(VIEWER, "wrong-password-1")
record("SEC03", "Wrong password", "401", wrong.status_code, wrong.status_code == 401)

unknown = sign_in("nobody_here", "wrong-password-1")
same = wrong.json().get("error") == unknown.json().get("error")
record("SEC04", "Unknown user gives the same message (no user guessing)", "401, same message", f"{unknown.status_code}, same={same}", unknown.status_code == 401 and same)

r = call("POST", "/api/auth/login", json={"username": {"$ne": ""}, "password": {"$ne": ""}})
record("SEC05", "NoSQL injection in the login form", "400", r.status_code, r.status_code == 400)

viewer_login = sign_in(VIEWER, good_password)
viewer_token = viewer_login.json().get("token", "")
record("SEC06", "Correct login returns a token", "200 + token", viewer_login.status_code, viewer_login.status_code == 200 and bool(viewer_token))

# ---- role checks ----
r = call("POST", "/api/classify-device", headers=bearer(viewer_token), json={"flows": [{}]})
record("SEC07", "Viewer cannot classify (admin only)", "403", r.status_code, r.status_code == 403)

r = call("GET", "/api/stats", headers=bearer(viewer_token))
record("SEC08", "Viewer can read the dashboard data", "200", r.status_code, r.status_code == 200)

r = call("GET", "/api/users", headers=bearer(viewer_token))
record("SEC09", "Viewer cannot list users (admin only)", "403", r.status_code, r.status_code == 403)

# ---- lockout ----
codes = [sign_in(LOCKED, "wrong-password-2").status_code for _ in range(5)]
blocked = sign_in(LOCKED, good_password)
record("SEC10", "Account locks after 5 wrong passwords (even the right password is refused)", "401 x5, then 423", f"{codes}, then {blocked.status_code}", codes == [401] * 5 and blocked.status_code == 423)

call("PATCH", f"/api/users/{LOCKED}", headers=admin, json={"unlock": True})
after = sign_in(LOCKED, good_password)
record("SEC11", "Admin can unlock the account", "200", after.status_code, after.status_code == 200)

# ---- token checks ----
fresh = sign_in(VIEWER, good_password).json().get("token", "")
call("POST", "/api/auth/logout", headers=bearer(fresh))
r = call("GET", "/api/stats", headers=bearer(fresh))
record("SEC12", "Token stops working after logout", "401", r.status_code, r.status_code == 401)

tampered = admin["Authorization"].split(" ")[1]
tampered = tampered[:-2] + ("AA" if not tampered.endswith("AA") else "BB")
r = call("GET", "/api/stats", headers=bearer(tampered))
record("SEC13", "Tampered token", "401", r.status_code, r.status_code == 401)

r = call("GET", "/api/stats", headers=bearer(forged("admin", datetime.timedelta(minutes=-5))))
record("SEC14", "Expired token", "401", r.status_code, r.status_code == 401)

r = call("GET", "/api/stats", headers=bearer(forged("admin", datetime.timedelta(minutes=10), algorithm="none")))
record("SEC15", "Unsigned token (algorithm none)", "401", r.status_code, r.status_code == 401)

# ---- watcher API key ----
r = call("POST", "/api/live-devices", json={"devices": []})
record("SEC16", "Watcher endpoint without the API key", "401", r.status_code, r.status_code == 401)

r = call("POST", "/api/live-devices", json={"devices": []}, headers={"X-API-Key": api_key})
record("SEC17", "Watcher endpoint with the API key", "200", r.status_code, r.status_code == 200)

# ---- other protections ----
r = call("POST", "/api/users", headers=admin, json={"username": "sec_weak", "password": "abc", "role": "viewer"})
record("SEC18", "Weak password is rejected", "400", r.status_code, r.status_code == 400)

r = call("GET", "/api/health")
ok = r.headers.get("X-Content-Type-Options") == "nosniff" and r.headers.get("X-Frame-Options") == "DENY"
record("SEC19", "Security headers are sent", "nosniff + DENY", f"{r.headers.get('X-Content-Type-Options')}, {r.headers.get('X-Frame-Options')}", ok)

r = call("GET", "/api/health", headers={"Origin": "http://evil.example"})
allowed = r.headers.get("Access-Control-Allow-Origin")
record("SEC20", "A foreign website is not allowed by CORS", "no allow header", allowed, allowed is None)

r = call("POST", "/api/auth/login", data="x" * (6 * 1024 * 1024), headers={"Content-Type": "application/json"})
record("SEC21", "Oversized request body (6 MB)", "413", r.status_code, r.status_code == 413)

log = call("GET", "/api/audit-log?limit=200", headers=admin).json()
actions = {row["action"] for row in log}
needed = {"login_success", "login_failed", "account_locked", "access_denied"}
record("SEC22", "Audit log records logins, failures, lockouts and denied access", "all 4 actions present", sorted(needed & actions), needed <= actions)

# ---- clean up ----
for name in (VIEWER, LOCKED):
    call("DELETE", f"/api/users/{name}", headers=admin)

# ---- rate limit (last, because it blocks logins for a minute) ----
codes = [sign_in("nobody_here", "x").status_code for _ in range(30)]
record("SEC23", "Too many login requests from one computer", "some 429", f"{codes.count(429)} of 30 refused", 429 in codes)

with open("../docs/security_test_results.csv", "w", newline="") as out:
    writer = csv.writer(out)
    writer.writerow(["ID", "Test", "Expected", "Actual", "Result"])
    writer.writerows(results)

for row in results:
    print(" | ".join(str(c) for c in row))
passed = sum(1 for row in results if row[-1] == "PASS")
print(f"\n{passed} of {len(results)} security tests passed")
if "--no-wait" not in sys.argv:
    print("Waiting 62 seconds so the login limit resets...")
    time.sleep(62)
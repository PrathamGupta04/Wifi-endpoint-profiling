"""Automated API tests (pytest) + response-time measurements.

Needs the server running (python app.py) and an admin login given through environment variables:

    $env:TEST_USER = "admin"
    $env:TEST_PASSWORD = "your-password"
    python -m pytest test_api_pytest.py -v -s

Response times are saved to ../docs/response_times.csv (the limits below are our own targets).
"""
import csv
import os
import statistics
import time

import pytest
import requests

from api_client import BASE

REPEATS = 10
LIMITS = {                     # seconds, median of REPEATS calls (our own targets)
    "health": 0.3,
    "stats": 1.0,
    "profiles (limit 50)": 1.0,
    "classify-device (20 flows, not saved)": 2.0,
}
timings = {}


@pytest.fixture(scope="session")
def headers():
    user, password = os.environ.get("TEST_USER"), os.environ.get("TEST_PASSWORD")
    if not user or not password:
        pytest.exit("Set TEST_USER and TEST_PASSWORD first (see the top of this file).")
    r = requests.post(f"{BASE}/api/auth/login", json={"username": user, "password": password}, timeout=10)
    assert r.status_code == 200, f"login failed: {r.status_code} {r.text}"
    return {"Authorization": f"Bearer {r.json()['token']}"}


@pytest.fixture(scope="session", autouse=True)
def save_timings():
    yield
    if not timings:
        return
    os.makedirs("../docs", exist_ok=True)
    with open("../docs/response_times.csv", "w", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(["endpoint", "calls", "median_s", "max_s", "limit_s", "result"])
        for name, values in timings.items():
            med, worst = statistics.median(values), max(values)
            writer.writerow([name, len(values), round(med, 4), round(worst, 4), LIMITS[name],
                             "PASS" if med <= LIMITS[name] else "FAIL"])
    print("\nSaved ../docs/response_times.csv")


def get_flows(headers, device_type, count=20):
    r = requests.get(f"{BASE}/api/sample-flows", params={"type": device_type, "count": count},
                     headers=headers, timeout=30)
    assert r.status_code == 200, r.text
    return r.json()["flows"]


def classify(headers, flows, save=False):
    return requests.post(f"{BASE}/api/classify-device", json={"flows": flows, "save": save},
                         headers=headers, timeout=30)


# ---------- functional ----------
def test_health():
    r = requests.get(f"{BASE}/api/health", timeout=5)
    assert r.status_code == 200


@pytest.mark.parametrize("path", ["/api/profiles", "/api/stats", "/api/model-comparison", "/api/device-types"])
def test_login_required(path):
    assert requests.get(f"{BASE}{path}", timeout=5).status_code == 401


def test_device_types_has_19_classes(headers):
    r = requests.get(f"{BASE}/api/device-types", headers=headers, timeout=5)
    assert r.status_code == 200 and len(r.json()) == 19


def test_model_comparison_three_models(headers):
    r = requests.get(f"{BASE}/api/model-comparison", headers=headers, timeout=5)
    names = [m["name"] for m in r.json()["models"]]
    assert r.status_code == 200 and len(names) == 3


@pytest.mark.parametrize("device_type", ["printer", "router", "PC", "AirPurifier"])
def test_classify_known_type(headers, device_type):
    r = classify(headers, get_flows(headers, device_type))
    body = r.json()
    assert r.status_code == 200
    assert body["predicted_device_type"] == device_type, body["best_guess"]


def test_probabilities_are_valid(headers):
    body = classify(headers, get_flows(headers, "smartphone")).json()
    probs = body["class_probabilities"]
    assert len(probs) == 19
    assert abs(sum(probs.values()) - 1.0) < 0.01
    assert 0.0 <= body["confidence_score"] <= 1.0


def test_save_false_does_not_store_profile(headers):
    before = requests.get(f"{BASE}/api/stats", headers=headers, timeout=5).json()["total_profiles"]
    classify(headers, get_flows(headers, "printer"), save=False)
    after = requests.get(f"{BASE}/api/stats", headers=headers, timeout=5).json()["total_profiles"]
    assert before == after


def test_sample_flows_count_is_capped(headers):
    r = requests.get(f"{BASE}/api/sample-flows", params={"type": "printer", "count": 500},
                     headers=headers, timeout=30)
    assert r.status_code == 200 and r.json()["count"] <= 50


def test_sample_flows_unknown_type(headers):
    r = requests.get(f"{BASE}/api/sample-flows", params={"type": "toaster"}, headers=headers, timeout=5)
    assert r.status_code == 404


@pytest.mark.parametrize("body", [{"flows": []}, {"flows": "abc"}, {}, {"flows": [{"SrcPort": "x"}]}])
def test_bad_classify_requests_give_400(headers, body):
    r = requests.post(f"{BASE}/api/classify-device", json=body, headers=headers, timeout=5)
    assert r.status_code == 400


# ---------- response time ----------
def measure(name, call):
    values = []
    for _ in range(REPEATS):
        start = time.perf_counter()
        response = call()
        values.append(time.perf_counter() - start)
        assert response.status_code == 200, response.text
    timings[name] = values
    median = statistics.median(values)
    print(f"\n{name}: median {median * 1000:.0f} ms, max {max(values) * 1000:.0f} ms")
    assert median <= LIMITS[name], f"median {median:.3f}s is above the {LIMITS[name]}s target"


def test_time_health():
    measure("health", lambda: requests.get(f"{BASE}/api/health", timeout=10))


def test_time_stats(headers):
    measure("stats", lambda: requests.get(f"{BASE}/api/stats", headers=headers, timeout=10))


def test_time_profiles(headers):
    measure("profiles (limit 50)", lambda: requests.get(f"{BASE}/api/profiles?limit=50", headers=headers, timeout=10))


def test_time_classify(headers):
    flows = get_flows(headers, "smartphone")
    measure("classify-device (20 flows, not saved)", lambda: classify(headers, flows))
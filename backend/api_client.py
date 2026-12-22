"""Small helper for the test and seed scripts: sign in and return the auth header."""
import getpass
import os

import requests

BASE = "http://127.0.0.1:5000"


def login(username=None, password=None):
    username = username or os.environ.get("TEST_USER") or input("Admin username: ")
    password = password or os.environ.get("TEST_PASSWORD") or getpass.getpass("Password: ")
    response = requests.post(
        f"{BASE}/api/auth/login",
        json={"username": username, "password": password},
        timeout=10,
    )
    if response.status_code != 200:
        raise SystemExit(f"Login failed ({response.status_code}): {response.text}")
    return {"Authorization": f"Bearer {response.json()['token']}"}
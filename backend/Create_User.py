"""Create the first admin (or any user), or reset a password, from the command line.

There is NO public sign-up page on purpose: only someone with access to this
computer can create the first admin.

Run from the backend folder:   python create_user.py
"""
import getpass
import os

from pymongo import MongoClient
from werkzeug.security import generate_password_hash

from auth import ROLES, create_user_doc, password_problem, utcnow, valid_username

client = MongoClient(os.environ.get("MONGO_URI", "mongodb://localhost:27017"))
users = client[os.environ.get("MONGO_DB", "wifi_endpoint_profiling")]["users"]
users.create_index("username", unique=True)

username = input("Username (3-32 letters, numbers, . - _): ").strip().lower()
if not valid_username(username):
    raise SystemExit("Invalid username.")

existing = users.find_one({"username": username})
if existing:
    answer = input(f"'{username}' already exists. Reset the password? (y/n): ").strip().lower()
    if answer != "y":
        raise SystemExit("Nothing changed.")
else:
    role = input("Role (admin/viewer) [admin]: ").strip().lower() or "admin"
    if role not in ROLES:
        raise SystemExit("Role must be admin or viewer.")

password = getpass.getpass("Password (min 8 characters, letters and numbers): ")
problem = password_problem(password)
if problem:
    raise SystemExit(problem)
if password != getpass.getpass("Repeat the password: "):
    raise SystemExit("The passwords do not match.")

if existing:
    users.update_one(
        {"username": username},
        {"$set": {
            "password_hash": generate_password_hash(password),
            "password_changed_at": utcnow(),
            "failed_attempts": 0,
            "locked_until": None,
            "disabled": False,
        }},
    )
    print(f"Password reset for '{username}'.")
else:
    users.insert_one(create_user_doc(username, password, role))
    print(f"User '{username}' created with role '{role}'.")
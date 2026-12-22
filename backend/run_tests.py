import csv

import pandas as pd
import requests

from api_client import BASE as URL, login

headers = login()  # the API now needs a login token
df = pd.read_csv("../data/processed/feature_matrix_v2.csv")
results = []


def flows_of(device_type, count=20):
    sample = df[df["Type"] == device_type].sample(count, random_state=1)
    return sample.drop(columns=["Type"]).to_dict(orient="records")


def run(test_id, kind, description, expected, call, check):
    try:
        response = call()
        passed, actual = check(response)
    except Exception as error:
        passed, actual = False, f"error: {error}"
    results.append([test_id, kind, description, expected, actual, "PASS" if passed else "FAIL"])


def status_is(code):
    return lambda r: (r.status_code == code, f"status {r.status_code}")


def type_is(code, device_type):
    def check(r):
        body = r.json()
        found = body.get("predicted_device_type")
        return (r.status_code == code and found == device_type,
                f"status {r.status_code}, type {found}")
    return check


post = lambda path, body=None, **kw: (lambda: requests.post(f"{URL}{path}", json=body, headers=headers, **kw))
get = lambda path: (lambda: requests.get(f"{URL}{path}", headers=headers))

run("TC01", "Positive", "Health check", "status 200",
    get("/api/health"), status_is(200))
run("TC02", "Positive", "20 smartphone flows as one device", "201, smartphone",
    post("/api/classify-device", {"flows": flows_of("smartphone")}), type_is(201, "smartphone"))
run("TC03", "Positive", "20 printer flows as one device", "201, printer",
    post("/api/classify-device", {"flows": flows_of("printer")}), type_is(201, "printer"))
run("TC04", "Positive", "20 camera flows as one device", "201, Camera",
    post("/api/classify-device", {"flows": flows_of("Camera")}), type_is(201, "Camera"))
run("TC05", "Positive", "Empty features give low confidence", "201, Unclassified",
    post("/api/classify", {"features": {}}), type_is(201, "Unclassified"))
run("TC06", "Positive", "Read saved profiles", "200 and a list",
    get("/api/profiles"),
    lambda r: (r.status_code == 200 and isinstance(r.json(), list),
               f"status {r.status_code}, {len(r.json())} profiles"))
run("TC07", "Positive", "Read statistics", "200 with total_profiles",
    get("/api/stats"),
    lambda r: (r.status_code == 200 and "total_profiles" in r.json(),
               f"status {r.status_code}"))
run("TC08", "Positive", "Read model comparison", "200 with 3 models",
    get("/api/model-comparison"),
    lambda r: (r.status_code == 200 and len(r.json()["models"]) == 3,
               f"status {r.status_code}, {len(r.json()['models'])} models"))

run("TC09", "Negative", "Plain text instead of JSON", "status 400",
    lambda: requests.post(f"{URL}/api/classify", data="hello", headers=headers), status_is(400))
run("TC10", "Negative", "Feature value is text", "status 400",
    post("/api/classify", {"features": {"SrcPort": "abc"}}), status_is(400))
run("TC11", "Negative", "Features sent as a list", "status 400",
    post("/api/classify", {"features": [1, 2, 3]}), status_is(400))
run("TC12", "Negative", "Empty flows list", "status 400",
    post("/api/classify-device", {"flows": []}), status_is(400))
run("TC13", "Negative", "Flows field missing", "status 400",
    post("/api/classify-device", {}), status_is(400))
run("TC14", "Negative", "Unknown address", "status 404",
    get("/api/unknown"), status_is(404))

with open("../docs/test_results.csv", "w", newline="") as out:
    writer = csv.writer(out)
    writer.writerow(["ID", "Type", "Description", "Expected", "Actual", "Result"])
    writer.writerows(results)

for row in results:
    print(" | ".join(row))
passed = sum(1 for row in results if row[-1] == "PASS")
print(f"\n{passed} of {len(results)} tests passed")
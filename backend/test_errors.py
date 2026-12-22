import requests

URL = "http://127.0.0.1:5000"

def show(name, response):
    print(f"{name}: status {response.status_code} -> {response.json()}")

show("Plain text instead of JSON",
     requests.post(f"{URL}/api/classify", data="hello"))
show("Feature is text, not a number",
     requests.post(f"{URL}/api/classify", json={"features": {"SrcPort": "abc"}}))
show("Features is a list, not an object",
     requests.post(f"{URL}/api/classify", json={"features": [1, 2, 3]}))
show("Empty flows list",
     requests.post(f"{URL}/api/classify-device", json={"flows": []}))
show("Flows missing",
     requests.post(f"{URL}/api/classify-device", json={}))
show("A flow with a bad value",
     requests.post(f"{URL}/api/classify-device", json={"flows": [{"FlowDuration": "x"}]}))
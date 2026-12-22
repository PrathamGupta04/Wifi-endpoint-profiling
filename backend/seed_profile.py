import pandas as pd
import requests
from pymongo import MongoClient
from sklearn.model_selection import train_test_split

from api_client import BASE, login

URL = f"{BASE}/api/classify-device"
FLOWS_PER_DEVICE = 20
DEVICES_PER_TYPE = 3

headers = login()  # the API now needs an admin login token

df = pd.read_csv("../data/processed/feature_matrix_v2.csv")
X = df.drop(columns=["Type"])
y = df["Type"]

_, X_test, _, y_test = train_test_split(
    X, y, test_size=0.2, random_state=42, stratify=y
)
test_df = X_test.copy()
test_df["Type"] = y_test

collection = MongoClient("mongodb://localhost:27017")["wifi_endpoint_profiling"]["device_profiles"]
removed = collection.delete_many({}).deleted_count
print(f"Cleared {removed} old profiles")

for device_type in sorted(test_df["Type"].unique()):
    flows_of_type = test_df[test_df["Type"] == device_type].sample(frac=1, random_state=7)

    for i in range(DEVICES_PER_TYPE):
        chunk = flows_of_type.iloc[i * FLOWS_PER_DEVICE:(i + 1) * FLOWS_PER_DEVICE]
        flows = chunk.drop(columns=["Type"]).to_dict(orient="records")

        result = requests.post(URL, json={"flows": flows, "source": "offline"}, headers=headers).json()
        print(f"{device_type} #{i + 1} -> {result['predicted_device_type']} ({result['confidence_score']})")
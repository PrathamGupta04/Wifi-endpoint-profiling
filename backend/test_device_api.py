import pandas as pd
import requests

df = pd.read_csv("../data/processed/feature_matrix_v2.csv")

for device_type in ["smartphone", "printer", "Camera"]:
    sample = df[df["Type"] == device_type].sample(20, random_state=1)
    flows = sample.drop(columns=["Type"]).to_dict(orient="records")

    response = requests.post(
        "http://127.0.0.1:5000/api/classify-device",
        json={"flows": flows, "source": "offline"},
    )
    result = response.json()
    print(device_type, "->", result["predicted_device_type"],
          "| confidence:", result["confidence_score"],
          "| flows:", result["flow_count"])
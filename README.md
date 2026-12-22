# Agentless Wi-Fi Endpoint Device Profiling Using Machine Learning

MCA Capstone Project, PES University (Aug - Dec 2026)
Pratham Gupta, PES1PG25CA161 · Guide: Dr. Premalatha H M

The system identifies the type of device connected to a Wi-Fi hotspot (mobile or laptop)
without installing anything on the device. It reads only packet headers: the DHCP message a
device sends when it joins, and the statistics of its traffic (79 flow features). Packet
content is never read and the MAC address is never a model input.

## Results

| Model | Data | Result |
| --- | --- | --- |
| Random Forest (dataset model) | UNSW HomeNet, 18,758 flows, 19 device types, 80/20 split | 89.2 % accuracy on 3,752 test flows; 88.2 % +/- 0.4 % in 5-fold cross-validation |
| KNN / Logistic Regression | same | 81.3 % / 66.6 % |
| Dataset model on unseen devices | whole devices held out | 58.2 % of devices correct |
| Live model (Random Forest, 300 trees) | 18,401 flows from 8 devices on the project hotspot | 8 of 8 unseen devices correct (leave-one-device-out) |

Tests: 112 in total, all passed (86 automated, 26 manual).

## Project structure

| Path | Purpose |
| --- | --- |
| `backend/app.py` | Flask REST API: classification, profiles, statistics, model comparison, live devices |
| `backend/auth.py` | JWT login, admin and viewer roles, lockout, rate limit, API key, audit log, users |
| `backend/ml_admin.py` | Device labels, learning/deployment mode, retraining, model versions, Final type |
| `backend/fingerprint.py` | DHCP rules (hostname and vendor class to device type) |
| `backend/watcher.py` | Finds devices on the hotspot (DHCP + ARP) and sends them to the API |
| `ml_watcher.py` | Captures hotspot traffic every minute, extracts flows, saves them, predicts mobile/laptop |
| `flow_extractor.py` | Builds the 79 flow features from a capture file |
| `ml_common.py`, `live_common.py` | Shared helpers (grouping, fusion, versions, hotspot interface, API key) |
| `train_own_model.py` | Trains the live model with a leave-one-device-out test and safe deployment |
| `capture_device.py` | Records the traffic of one device as a labelled recording |
| `device_level_eval*.py` | Device-level, unseen-device and window experiments (results in `docs/`) |
| `src/02_train_models.ipynb` | Prepares the UNSW HomeNet data and trains the three dataset models |
| `frontend/` | React + Vite dashboard |
| `models/` | Trained models and their test results |
| `docs/` | Report, presentation, result files and screenshots |

## Requirements

Windows 11 with Mobile Hotspot, Python 3.11, Node.js 20.19 or newer, MongoDB Community Server
(running on localhost:27017) and Wireshark (tshark) for packet capture.

```
python -m venv venv
venv\Scripts\python.exe -m pip install -r requirements.txt
cd frontend
npm install
Download `random_forest.joblib` from the [Releases page](https://github.com/PrathamGupta04/Wifi-endpoint-profiling/releases) and place it in the `models/` folder.
```

## How to run

Quick start: turn on Mobile Hotspot, then double-click `RESTART_DEMO.bat` and accept the
Administrator prompt. It closes old copies and starts all four parts, then opens
http://localhost:5173. `stop_demo.ps1` stops them again.

Manual start (four terminals; terminals 3 and 4 as Administrator, from the project folder):

```
cd backend; ..\venv\Scripts\python.exe app.py                 # 1 Flask API on port 5000
cd frontend; npm run dev -- --port 5173 --strictPort           # 2 dashboard
.\venv\Scripts\python.exe backend\watcher.py                  # 3 device discovery
.\venv\Scripts\python.exe ml_watcher.py                       # 4 live ML
```

Retrain the live model from the dashboard (Live ML panel), or:

```
.\venv\Scripts\python.exe train_own_model.py --auto
```

## Tests

With the Flask API running, from the `backend` folder:

```
..\venv\Scripts\python.exe -m pytest test_fingerprint_rules.py -v
..\venv\Scripts\python.exe run_tests.py
$env:TEST_USER = "admin"; $env:TEST_PASSWORD = "<your password>"
..\venv\Scripts\python.exe -m pytest test_api_pytest.py -v -s
..\venv\Scripts\python.exe test_security.py --no-wait          # run last (it triggers the rate limit)
```

## Privacy

Only traffic statistics are stored. The capture files in `data/_live` hold the last four
minutes and can be deleted after a demo:

```
Remove-Item .\data\_live\ring_*.pcapng
```

Do not share `backend/secrets.json`, `backend/credentials.txt` or `data/auto_flows/index.json`.

## Dataset

UNSW HomeNet (Kaggle: mizanunswcyber/iot-and-non-iot-device-classification-dataset). Download
the CSV files and place them in `data/raw/`.

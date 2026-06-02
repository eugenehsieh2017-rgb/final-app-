"""
scripts/get_capabilities.py
===========================
取得 openEO 後端的 Capabilities JSON，探索所有支援的 Endpoints 與其資訊。
"""
import sys
import os
import json
import base64
import requests
from pathlib import Path
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")

proxy_url = os.getenv("OPENEO_URL")
user = os.getenv("OPENEO_USER")
pwd = os.getenv("OPENEO_PASSWORD")

auth_str = f"{user}:{pwd}"
b64_auth = base64.b64encode(auth_str.encode('utf-8')).decode('utf-8')

headers = {
    "Authorization": f"Basic {b64_auth}",
}

print(f"Requesting root: {proxy_url}")
res = requests.get(proxy_url, headers=headers, verify=False)
print(f"Status Code: {res.status_code}")
try:
    print(json.dumps(res.json(), indent=2))
except Exception as e:
    print(f"Error parsing JSON: {e}")
    print(res.text)

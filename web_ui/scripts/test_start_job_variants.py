"""
scripts/test_start_job_variants.py
==================================
多方面測試 /jobs/{job_id}/results (啟動 Batch Job) 端點 (無 Emoji，防止 CP950 編碼錯誤)。
"""
import sys
import os
import base64
import requests
from pathlib import Path
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.append(str(PROJECT_ROOT))
load_dotenv(PROJECT_ROOT / ".env")

if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

proxy_url = os.getenv("OPENEO_URL")
user = os.getenv("OPENEO_USER")
pwd = os.getenv("OPENEO_PASSWORD")

auth_str = f"{user}:{pwd}"
b64_auth = base64.b64encode(auth_str.encode('utf-8')).decode('utf-8')

from analysis.eo_tools import get_openeo_connection
conn = get_openeo_connection()

TEST_BBOX = {"west": 120.53, "south": 23.98, "east": 120.56, "north": 24.0}
cube = conn.load_collection(
    "sentinel2_taiwan",
    spatial_extent={**TEST_BBOX, "crs": "EPSG:4326"},
    temporal_extent=["2024-05-01", "2024-05-05"],
    bands=["red", "nir"],
)

job = cube.save_result(format="GeoTIFF").create_job(title="test_variant_job")
job_id = job.job_id
print(f"Created Job ID: {job_id}")

url = f"{proxy_url}jobs/{job_id}/results"
base_headers = {
    "Authorization": f"Basic {b64_auth}",
}

variants = [
    {
        "name": "A: No Content-Type, No Body",
        "headers": {},
        "data": None,
        "json": None
    },
    {
        "name": "B: Content-Type = application/octet-stream, Empty Body",
        "headers": {"Content-Type": "application/octet-stream"},
        "data": b"",
        "json": None
    },
    {
        "name": "C: Content-Type = application/octet-stream, Dummy Body",
        "headers": {"Content-Type": "application/octet-stream"},
        "data": b"start",
        "json": None
    },
    {
        "name": "D: Content-Type = application/json, JSON empty object body {}",
        "headers": {"Content-Type": "application/json"},
        "data": None,
        "json": {}
    },
    {
        "name": "E: Content-Type = text/plain, Empty Body",
        "headers": {"Content-Type": "text/plain"},
        "data": "",
        "json": None
    },
    {
        "name": "F: Content-Type = multipart/form-data, No Body",
        "headers": {"Content-Type": "multipart/form-data"},
        "data": None,
        "json": None
    },
    {
        "name": "G: No Content-Type, Body string '{}'",
        "headers": {},
        "data": "{}",
        "json": None
    }
]

for var in variants:
    print(f"\n--- Testing variant: {var['name']} ---")
    headers = base_headers.copy()
    headers.update(var["headers"])
    
    try:
        if var["json"] is not None:
            res = requests.post(url, headers=headers, json=var["json"], verify=False)
        else:
            res = requests.post(url, headers=headers, data=var["data"], verify=False)
            
        print(f"   Status Code: {res.status_code}")
        print(f"   Response Body: {res.text.strip()}")
        if res.status_code == 202:
            print("   SUCCESS! This variant works!")
            break
    except Exception as e:
        print(f"   Exception: {e}")

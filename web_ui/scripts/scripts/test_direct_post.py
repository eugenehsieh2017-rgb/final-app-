"""
scripts/test_direct_post.py
===========================
測試直接透過 requests.post 呼罩 /jobs/{job_id}/results 來啟動 Batch Job。
這樣可以精確控制 Headers，避開 HTTP 415 Unsupported Content-Type 錯誤。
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

proxy_url = os.getenv("OPENEO_URL")
user = os.getenv("OPENEO_USER")
pwd = os.getenv("OPENEO_PASSWORD")

auth_str = f"{user}:{pwd}"
b64_auth = base64.b64encode(auth_str.encode('utf-8')).decode('utf-8')

# 1. 建立已認證的 openEO Connection 來建立一個 Job
from analysis.eo_tools import get_openeo_connection
conn = get_openeo_connection()

TEST_BBOX = {"west": 120.53, "south": 23.98, "east": 120.56, "north": 24.0}
TEST_DATE_START = "2024-05-01"
TEST_DATE_END   = "2024-05-31"

cube = conn.load_collection(
    "sentinel2_taiwan",
    spatial_extent={**TEST_BBOX, "crs": "EPSG:4326"},
    temporal_extent=[TEST_DATE_START, TEST_DATE_END],
    bands=["red", "nir"],
)

job = cube.save_result(format="GeoTIFF").create_job(title="test_direct_post_job")
job_id = job.job_id
print(f"成功建立 Job! ID: {job_id}")

# 2. 用不同的 Content-Type 嘗試啟動 Job
url = f"{proxy_url}jobs/{job_id}/results"
headers = {
    "Authorization": f"Basic {b64_auth}",
}

print(f"嘗試啟動 Job 網址: {url}")

# 測試 A: 不帶 Content-Type
print("\n--- 測試 A: 不帶 Content-Type 和 Body ---")
try:
    # 複製 headers 避免污染
    h_a = headers.copy()
    res = requests.post(url, headers=h_a, verify=False)
    print(f"Status Code: {res.status_code}")
    print(f"Response Text: {res.text}")
except Exception as e:
    print(f"測試 A 失敗: {e}")

# 測試 B: 帶 Content-Type: application/x-www-form-urlencoded
print("\n--- 測試 B: Content-Type = application/x-www-form-urlencoded ---")
try:
    h_b = headers.copy()
    h_b["Content-Type"] = "application/x-www-form-urlencoded"
    res = requests.post(url, headers=h_b, data="", verify=False)
    print(f"Status Code: {res.status_code}")
    print(f"Response Text: {res.text}")
except Exception as e:
    print(f"測試 B 失敗: {e}")

# 測試 C: 帶 Content-Type: text/plain
print("\n--- 測試 C: Content-Type = text/plain ---")
try:
    h_c = headers.copy()
    h_c["Content-Type"] = "text/plain"
    res = requests.post(url, headers=h_c, data="", verify=False)
    print(f"Status Code: {res.status_code}")
    print(f"Response Text: {res.text}")
except Exception as e:
    print(f"測試 C 失敗: {e}")

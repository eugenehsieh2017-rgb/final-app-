"""
scripts/debug_openeo_traffic.py
===============================
Intercept and print all openEO HTTP requests and responses (no emoji, safe encoding).
"""
import sys
import os
import time
import requests
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.append(str(PROJECT_ROOT))

from dotenv import load_dotenv
load_dotenv(PROJECT_ROOT / ".env")

# Reconfigure stdout for utf-8
if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

original_send = requests.Session.send

def debug_send(self, request, **kwargs):
    print("\n" + "=" * 80)
    print(f"[HTTP REQUEST] {request.method} {request.url}")
    print("--- Headers ---")
    for k, v in request.headers.items():
        val = v if "auth" not in k.lower() else "Bearer ****** or Basic ******"
        print(f"  {k}: {val}")
    if request.body:
        print("--- Body ---")
        try:
            if isinstance(request.body, bytes):
                body_str = request.body.decode('utf-8', errors='replace')
            else:
                body_str = str(request.body)
            print(f"  {body_str[:1000]}")
        except Exception as e:
            print(f"  [Error reading body: {e}]")
    else:
        print("--- Body: None ---")
    print("=" * 80)

    # Perform request
    response = original_send(self, request, **kwargs)

    print("\n" + "=" * 80)
    print(f"[HTTP RESPONSE] {response.status_code} for {request.method} {request.url}")
    print("--- Headers ---")
    for k, v in response.headers.items():
        print(f"  {k}: {v}")
    print("--- Body ---")
    try:
        print(f"  {response.text[:1000]}")
    except Exception as e:
        print(f"  [Error reading body: {e}]")
    print("=" * 80 + "\n")

    return response

# Replace Session.send
requests.Session.send = debug_send

try:
    from analysis.eo_tools import get_openeo_connection
    print(">>> Starting get_openeo_connection()...")
    conn = get_openeo_connection()
    print(">>> Connection success!")
    
    print(">>> Running list_collections()...")
    conn.list_collections()
    
    print(">>> Creating job...")
    TEST_BBOX = {"west": 120.53, "south": 23.98, "east": 120.56, "north": 24.0}
    cube = conn.load_collection(
        "sentinel2_taiwan",
        spatial_extent={**TEST_BBOX, "crs": "EPSG:4326"},
        temporal_extent=["2024-05-01", "2024-05-15"],
        bands=["red", "nir"],
    )
    job = cube.save_result(format="GeoTIFF").create_job(title="test_debug_job")
    print(f">>> Job created! ID: {job.job_id}")

    print("\n>>> TRYING TO START JOB (will trigger POST /jobs/{id}/results)...")
    try:
        job.start_job()
        print(">>> Job started successfully!")
    except Exception as je:
        print(f">>> Job start failed with exception: {je}")

    print("\n>>> TRYING TO RUN SYNCHRONOUS DOWNLOAD (will trigger POST /result)...")
    try:
        out_path = PROJECT_ROOT / "data" / "eo_outputs" / f"debug_sync_{int(time.time())}.tif"
        cube.save_result(format="GeoTIFF").download(str(out_path))
        print(">>> Synchronous download success!")
    except Exception as se:
        print(f">>> Synchronous download failed with exception: {se}")

except Exception as e:
    print(f">>> Exception occurred: {e}")


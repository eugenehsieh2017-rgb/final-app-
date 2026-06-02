"""
scripts/test_openeo_download.py
================================
Test Taiwan GeoDataCube openEO connection and imagery download.
Uses Batch Job approach (create_job -> start_and_wait -> get_results)
because the backend returns HTTP 415 for synchronous /result calls.

Usage:
    python scripts/test_openeo_download.py
"""

import sys, os, time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.append(str(PROJECT_ROOT))

if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from dotenv import load_dotenv
load_dotenv(PROJECT_ROOT / ".env")

OUTPUT_DIR = PROJECT_ROOT / "data" / "eo_outputs"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

TEST_BBOX = {"west": 120.5300, "south": 23.9800, "east": 120.5600, "north": 24.0000}
TEST_DATE_START = "2024-05-01"
TEST_DATE_END   = "2024-05-31"
SEP = "=" * 60

def ok(m):   print(f"  OK  {m}")
def err(m):  print(f"  ERR {m}")
def info(m): print(f"  ... {m}")

# ── Step 1: Connect ─────────────────────────────────────────────────────────
print(SEP)
print("  Step 1 - Connect + Auth")
print(SEP)
try:
    from analysis.eo_tools import get_openeo_connection
    conn = get_openeo_connection()
    ok(f"Connected: {os.getenv('OPENEO_URL')}")
    ok(f"User: {os.getenv('OPENEO_USER')}")
except Exception as e:
    err(f"Connection failed: {e}")
    sys.exit(1)

# ── Step 2: List Collections ────────────────────────────────────────────────
print()
print(SEP)
print("  Step 2 - List Collections")
print(SEP)
try:
    cols = conn.list_collections()
    names = [c.get("id", str(c)) if isinstance(c, dict) else str(c) for c in cols]
    ok(f"Found {len(names)} collections:")
    for n in sorted(names):
        print(f"    - {n}")
    for needed in ["sentinel2_taiwan", "SouthTW_10m", "SouthTW_20m", "SouthTW_60m"]:
        match = any(needed.lower() in n.lower() for n in names)
        (ok if match else err)(f"{'EXISTS' if match else 'MISSING'}: {needed}")
except Exception as e:
    err(f"List collections failed: {e}")

# ── Step 3: Download sentinel2_taiwan via Batch Job ─────────────────────────
print()
print(SEP)
print("  Step 3 - Batch Job: sentinel2_taiwan (red + nir)")
print(f"  BBox : {TEST_BBOX}")
print(f"  Dates: {TEST_DATE_START} ~ {TEST_DATE_END}")
print(SEP)
try:
    t0 = time.time()
    cube = conn.load_collection(
        "sentinel2_taiwan",
        spatial_extent={**TEST_BBOX, "crs": "EPSG:4326"},
        temporal_extent=[TEST_DATE_START, TEST_DATE_END],
        bands=["red", "nir"],
    )
    job = cube.save_result(format="GeoTIFF").create_job(title="geo_orchestrator_test_s2")
    info(f"Job ID: {job.job_id}")
    info("Waiting for job (1-5 min)...")
    job.start_and_wait(max_poll_interval=20)

    out_path = OUTPUT_DIR / f"test_s2_{int(time.time())}.tif"
    assets = list(job.get_results().get_assets())
    if assets:
        assets[0].download(str(out_path))
        mb = out_path.stat().st_size / 1024 / 1024
        ok(f"Downloaded in {time.time()-t0:.0f}s, {mb:.2f} MB -> {out_path.name}")
    else:
        err("Job done but no output assets")
except Exception as e:
    err(f"Batch Job failed: {e}")

# ── Step 4: NDVI via Batch Job ───────────────────────────────────────────────
print()
print(SEP)
print("  Step 4 - Batch Job: NDVI")
print(SEP)
try:
    t0 = time.time()
    cube_ndvi = conn.load_collection(
        "sentinel2_taiwan",
        spatial_extent={**TEST_BBOX, "crs": "EPSG:4326"},
        temporal_extent=[TEST_DATE_START, TEST_DATE_END],
    ).process("ndvi")

    job2 = cube_ndvi.save_result(format="GeoTIFF").create_job(title="geo_orchestrator_test_ndvi")
    info(f"Job ID: {job2.job_id}")
    info("Waiting for job...")
    job2.start_and_wait(max_poll_interval=20)

    out_path2 = OUTPUT_DIR / f"test_ndvi_{int(time.time())}.tif"
    assets2 = list(job2.get_results().get_assets())
    if assets2:
        assets2[0].download(str(out_path2))
        mb2 = out_path2.stat().st_size / 1024 / 1024
        ok(f"NDVI downloaded in {time.time()-t0:.0f}s, {mb2:.2f} MB -> {out_path2.name}")
    else:
        err("NDVI job done but no output assets")
except Exception as e:
    err(f"NDVI Batch Job failed: {e}")

# ── Summary ──────────────────────────────────────────────────────────────────
print()
print(SEP)
print("  Summary")
print(SEP)
tifs = list(OUTPUT_DIR.glob("test_*.tif"))
if tifs:
    print(f"  Downloaded {len(tifs)} file(s):")
    for f in sorted(tifs):
        print(f"    {f.name}  ({f.stat().st_size/1024:.0f} KB)")
else:
    print("  No files downloaded. See errors above.")
print(SEP)

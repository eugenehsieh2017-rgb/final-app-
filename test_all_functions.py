import sys
import json
import logging
from pathlib import Path

# Add project root to path
PROJECT_ROOT = Path("D:/畢業專題實作/final 0527/final").resolve()
sys.path.append(str(PROJECT_ROOT))

# Import tools
from web_ui.analysis.eo_tools import (
    calculate_local_vari,
    calculate_ndvi,
    classify_landcover,
    detect_local_change,
    extract_local_water_features,
    classify_local_kmeans
)
from web_ui.analysis.spatial_tools import calculate_overlay_intersection

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("TestRunner")

test_polygon = {
    "type": "Polygon", 
    "coordinates": [[[120.73, 24.24], [120.73, 24.27], [120.78, 24.27], [120.78, 24.24], [120.73, 24.24]]]
}
test_date = "2025-03-10"

results = {}

def run_test(name, func, *args, **kwargs):
    logger.info(f"--- Running {name} ---")
    try:
        res = func(*args, **kwargs)
        results[name] = "✅ PASS"
        logger.info(f"Result: {res[:300] if isinstance(res, str) else res}")
    except Exception as e:
        results[name] = f"❌ FAIL: {e}"
        logger.error(f"Failed: {e}")

# 1. VARI
run_test("calculate_local_vari", calculate_local_vari, test_polygon, test_date)

# 2. NDVI
run_test("calculate_ndvi", calculate_ndvi, test_polygon, test_date)

# 3. Landcover
run_test("classify_landcover", classify_landcover, test_polygon, test_date)

# 4. K-Means
run_test("classify_local_kmeans", classify_local_kmeans, test_polygon, test_date, 3)

# 5. Water Features
run_test("extract_local_water_features", extract_local_water_features, test_polygon, test_date)

# 6. Change Detection
out_dir = PROJECT_ROOT / "data" / "analysis_results"
mock_tif = out_dir / f"VARI-{test_date}.tif"
if mock_tif.exists():
    run_test("detect_local_change", detect_local_change, str(mock_tif), str(mock_tif))
else:
    results["detect_local_change"] = "⚠️ SKIP (Need valid TIFF)"

# 7. Spatial Overlay
run_test("calculate_overlay_intersection", calculate_overlay_intersection, "slopeland_conservation", geojson_polygon=test_polygon)

print("\n" + "="*40)
print("🎯 TEST RESULTS SUMMARY")
print("="*40)
for k, v in results.items():
    print(f"{k:35}: {v}")
print("="*40)

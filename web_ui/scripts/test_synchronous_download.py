"""
scripts/test_synchronous_download.py
====================================
測試 Synchronous Download (POST /result)，使用：
- 正確格式 GeoTIFF
- 正確憑證 fcu_aigeo_llm
- 小範圍、少波段以加快速度
"""
import sys
import os
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.append(str(PROJECT_ROOT))

if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from dotenv import load_dotenv
load_dotenv(PROJECT_ROOT / ".env")

OUTPUT_DIR = PROJECT_ROOT / "data" / "eo_outputs"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

# 為了加快速度，用非常小的範圍（100x100公尺，約大村鄉大葉大學）
TEST_BBOX = {
    "west":  120.53960,
    "south":  23.98940,
    "east":  120.54060,
    "north":  23.99030,
}
TEST_DATE_START = "2024-05-01"
TEST_DATE_END   = "2024-05-15"

print("=" * 60)
print("  Step 1 - 連線並取得已認證的 openEO Connection")
print("=" * 60)
try:
    from analysis.eo_tools import get_openeo_connection
    conn = get_openeo_connection()
    print(f"  [OK] 連線成功！User: {os.getenv('OPENEO_USER')}")
except Exception as e:
    print(f"  [ERR] 連線失敗: {e}")
    sys.exit(1)

print("\n" + "=" * 60)
print("  Step 2 - 測試同步下載 (Synchronous Download)")
print("  使用 .save_result(format='GeoTIFF').download()")
print("=" * 60)
try:
    t0 = time.time()
    print("  [...] 載入 DataCube (sentinel2_taiwan, bands: red, nir)...")
    cube = conn.load_collection(
        "sentinel2_taiwan",
        spatial_extent={**TEST_BBOX, "crs": "EPSG:4326"},
        temporal_extent=[TEST_DATE_START, TEST_DATE_END],
        bands=["red", "nir"],
    )

    out_path = OUTPUT_DIR / f"test_sync_s2_{int(time.time())}.tif"
    print(f"  [...] 開始同步下載 → {out_path.name} ...")
    
    # 同步下載會呼叫 POST /result 端點
    cube.save_result(format="GeoTIFF").download(str(out_path))
    
    elapsed = time.time() - t0
    size_mb = out_path.stat().st_size / 1024 / 1024
    print(f"  [OK] 同步下載成功！")
    print(f"       耗時: {elapsed:.1f} 秒")
    print(f"       檔案大小: {size_mb:.2f} MB")
    print(f"       路徑: {out_path}")
except Exception as e:
    print(f"  [ERR] 同步下載失敗: {e}")

print("\n" + "=" * 60)
print("  Step 3 - 測試同步下載 NDVI")
print("=" * 60)
try:
    t0 = time.time()
    print("  [...] 載入 DataCube 並套用 ndvi process...")
    cube_ndvi = conn.load_collection(
        "sentinel2_taiwan",
        spatial_extent={**TEST_BBOX, "crs": "EPSG:4326"},
        temporal_extent=[TEST_DATE_START, TEST_DATE_END],
    ).process("ndvi")

    out_path_ndvi = OUTPUT_DIR / f"test_sync_ndvi_{int(time.time())}.tif"
    print(f"  [...] 開始同步下載 NDVI → {out_path_ndvi.name} ...")
    
    cube_ndvi.save_result(format="GeoTIFF").download(str(out_path_ndvi))
    
    elapsed = time.time() - t0
    size_mb = out_path_ndvi.stat().st_size / 1024 / 1024
    print(f"  [OK] NDVI 同步下載成功！")
    print(f"       耗時: {elapsed:.1f} 秒")
    print(f"       檔案大小: {size_mb:.2f} MB")
    print(f"       路徑: {out_path_ndvi}")
except Exception as e:
    print(f"  [ERR] NDVI 同步下載失敗: {e}")

print("=" * 60)

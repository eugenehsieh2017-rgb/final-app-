"""
scripts/test_pipeline_fallback.py
==================================
測試 run_cloud_feature_pipeline 函式在 openEO 後端連線異常/415 時的本地自動降級機制。
確保其能成功回傳本機端絕對路徑的 TIFF 檔案。
"""
import sys
import os
from pathlib import Path
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.append(str(PROJECT_ROOT))
load_dotenv(PROJECT_ROOT / ".env")

if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from analysis.eo_tools import run_cloud_feature_pipeline, generate_openeo_bbox

def main():
    print("--- 測試開始：影像分析自動化與本地降級功能 ---")
    
    # 1. 產生一個大村展示區域的 bbox
    bbox = generate_openeo_bbox(lon=120.5401, lat=23.9897, size_meters=1000)
    print(f"BBox generated: {bbox}")
    
    # 2. 呼叫整合分析流程 (設為 Mataan 時段以比對本地影像)
    date_start = "2025-10-16"
    date_end = "2025-10-16"
    
    print("\n⏳ 正在執行 run_cloud_feature_pipeline (此時 openEO 後端預期會回傳 415，應觸發自動本地 fallback)...")
    result_path = run_cloud_feature_pipeline(
        bbox=bbox,
        date_start=date_start,
        date_end=date_end,
        threshold=0.5,
        feature_bands=["red", "green", "blue"]
    )
    
    print(f"\n📢 函式回傳路徑: {result_path}")
    
    # 3. 驗證產出的 TIFF 檔案是否存在
    out_file = Path(result_path)
    if out_file.exists():
        size_mb = out_file.stat().st_size / (1024 * 1024)
        print(f"✅ 成功！TIFF 檔案存在於本地端絕對路徑！")
        print(f"📊 檔案大小: {size_mb:.2f} MB")
        
        # 4. 讀取一下 metadata 以驗證雙波段 (Cloudmask + VARI)
        try:
            import rasterio
            with rasterio.open(out_file) as src:
                print(f"📁 檔案格式: {src.driver}")
                print(f"📊 波段數: {src.count} (預期為 2)")
                print(f"🏷️ 波段說明: {src.descriptions}")
                print(f"📐 影像解析度: {src.width}x{src.height}")
        except Exception as e:
            print(f"❌ 讀取 TIFF 資訊時發生錯誤: {e}")
    else:
        print(f"❌ 錯誤！檔案不存在或格式不合！")

if __name__ == "__main__":
    main()

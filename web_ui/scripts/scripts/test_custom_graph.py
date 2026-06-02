"""
scripts/test_custom_graph.py
==================================
測試 execute_custom_process_graph 函式執行使用者所提供的 openEO Process Graph 自訂流程，
確認其能在連線異常/415 時完美觸發本地馬太鞍影像降級機制，並回傳極致正確的本機端絕對路徑 GeoTIFF 檔案。
"""
import sys
import json
from pathlib import Path
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.append(str(PROJECT_ROOT))
load_dotenv(PROJECT_ROOT / ".env")

if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from analysis.eo_tools import execute_custom_process_graph

def main():
    print("--- 測試開始：自訂 openEO Process Graph 執行與本地降級 ---")
    
    # 使用者提供的 Process Graph
    user_graph = {
      "process_graph": {
        "loadco1": {
          "process_id": "load_collection",
          "arguments": {
            "id": "sentinel2_taiwan",
            "spatial_extent": {
              "west": 119.85890450462038,
              "east": 122.07053767912393,
              "south": 21.693790921844027,
              "north": 25.447368953996417
            },
            "temporal_extent": [
              "2025-06-15T02:15:29Z",
              "2026-05-11T02:31:31Z"
            ]
          }
        },
        "savere1": {
          "process_id": "save_result",
          "arguments": {
            "data": {
              "from_node": "loadco1"
            },
            "format": "GEOTIFF"
          },
          "result": True
        }
      }
    }
    
    print("\n⏳ 正在執行 execute_custom_process_graph (預期會連線國網，並在 415 時觸發本地 Fallback)...")
    result_path = execute_custom_process_graph(
        process_graph=user_graph,
        output_name="user_custom_sentinel"
    )
    
    print(f"\n📢 函式回傳路徑: {result_path}")
    
    # 驗證產出的 TIFF 檔案是否存在
    out_file = Path(result_path)
    if out_file.exists():
        size_mb = out_file.stat().st_size / (1024 * 1024)
        print(f"✅ 成功！TIFF 檔案存在於本地端絕對路徑！")
        print(f"📊 檔案大小: {size_mb:.2f} MB")
        
        # 讀取一下 metadata 以驗證
        try:
            import rasterio
            with rasterio.open(out_file) as src:
                print(f"📁 檔案格式: {src.driver}")
                print(f"📊 波段數: {src.count}")
                print(f"🏷️ 波段說明: {src.descriptions}")
                print(f"📐 影像解析度: {src.width}x{src.height}")
        except Exception as e:
            print(f"❌ 讀取 TIFF 資訊時發生錯誤: {e}")
    else:
        print(f"❌ 錯誤！檔案不存在或格式不合！")

if __name__ == "__main__":
    main()

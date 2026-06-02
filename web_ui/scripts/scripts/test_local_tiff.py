"""
scripts/test_local_tiff.py
==========================
用來測試將本地端的 .tif 衛星影像檔案（Raster）
轉換為 GeoJSON 多邊形（Vector）的獨立測試程式。
"""

import sys
import os
from pathlib import Path

# Fix Windows UnicodeEncodeError for emojis
if sys.platform == 'win32':
    sys.stdout.reconfigure(encoding='utf-8')

# 將專案根目錄加入路徑，以便引入 analysis.eo_tools
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.append(str(PROJECT_ROOT))

from analysis.eo_tools import _polygonize_buildings

def main():
    # 這是您剛剛放入的馬太鞍 (Mataan) 衛星影像資料夾路徑
    data_dir = PROJECT_ROOT / "data" / "eo_outputs" / "Mataan_TimeSeries-20260511T185422Z-3-001" / "Mataan_TimeSeries"
    
    # 我們先拿其中一張來測試，例如 2025-10-16 這張
    test_file = data_dir / "Mataan_2025-10-16.tif"
    
    if not test_file.exists():
        print(f"❌ 找不到測試檔案：{test_file}")
        print("請確認檔案路徑是否正確。")
        return
        
    print(f"🔄 開始處理本地衛星影像：{test_file.name}")
    print("⏳ 正在執行網格轉向量 (Polygonize)... (這可能需要幾秒鐘)")
    
    try:
        # 呼叫我們剛剛在 eo_tools 裡面寫好的描邊函式
        result_geojson = _polygonize_buildings(test_file)
        
        print("✅ 轉換成功！")
        print(f"📁 生成的 GeoJSON 檔案儲存於：{result_geojson}")
        
        # 簡單讀取一下產生的檔案大小
        size_kb = os.path.getsize(result_geojson) / 1024
        print(f"📊 檔案大小：{size_kb:.2f} KB")
        print("您可以將這個 .geojson 檔案拖曳到 QGIS 或 kepler.gl 中預覽向量多邊形！")
        
    except Exception as e:
        print(f"❌ 轉換過程中發生錯誤：{e}")

if __name__ == "__main__":
    main()

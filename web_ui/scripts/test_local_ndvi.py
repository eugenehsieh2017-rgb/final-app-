"""
scripts/test_local_ndvi.py
==========================
針對本地端僅有 RGB 三個波段的衛星圖（缺乏近紅外光 NIR），
使用 VARI (Visible Atmospherically Resistant Index) 來模擬/替代 NDVI 的植被指數計算。
"""

import sys
import os
import numpy as np
import rasterio
from pathlib import Path

# Fix Windows UnicodeEncodeError for emojis
if sys.platform == 'win32':
    sys.stdout.reconfigure(encoding='utf-8')

# 將專案根目錄加入路徑
PROJECT_ROOT = Path(__file__).resolve().parent.parent

def calculate_rgb_ndvi(tiff_path):
    print(f"🔄 正在讀取影像：{tiff_path.name}")
    
    with rasterio.open(tiff_path) as src:
        # 檢查波段數量
        if src.count < 3:
            print("❌ 錯誤：這張影像波段少於 3 個，無法計算。")
            return
            
        print(f"📊 影像資訊：共 {src.count} 個波段，解析度 {src.width}x{src.height}")
        print(f"🏷️ 波段標籤：{src.descriptions}")
        
        # 根據我們剛才檢查的結果，這批影像的波段為 ('B4', 'B3', 'B2') = (紅, 綠, 藍)
        red = src.read(1).astype(np.float32)
        green = src.read(2).astype(np.float32)
        blue = src.read(3).astype(np.float32)
        
        print("🧮 影像不包含近紅外光 (NIR)，正在使用 VARI 公式計算替代植被指數...")
        # VARI = (Green - Red) / (Green + Red - Blue)
        # 加上 1e-8 避免分母為 0
        vari = (green - red) / (green + red - blue + 1e-8)
        
        # 將結果限制在 -1 到 1 之間
        vari = np.clip(vari, -1.0, 1.0)
        
        # 準備輸出資料夾 (與原本的 eo_outputs 平行)
        results_dir = PROJECT_ROOT / "data" / "analysis_results"
        results_dir.mkdir(parents=True, exist_ok=True)
        
        # 準備輸出檔案路徑
        out_path = results_dir / (tiff_path.stem + "_VARI.tif")
        
        # 將計算結果存成新的 GeoTIFF
        kwargs = src.meta.copy()
        kwargs.update(
            dtype=rasterio.float32,
            count=1,
            compress='lzw'
        )
        
        with rasterio.open(out_path, 'w', **kwargs) as dst:
            dst.write(vari, 1)
            dst.set_band_description(1, 'VARI (RGB-based Vegetation Index)')
            
        print(f"✅ 計算完成！")
        print(f"📁 植被指數影像已儲存至：{out_path}")

def main():
    data_dir = PROJECT_ROOT / "data" / "eo_outputs" / "Mataan_TimeSeries-20260511T185422Z-3-001" / "Mataan_TimeSeries"
    test_file = data_dir / "Mataan_2025-10-16.tif"
    
    if not test_file.exists():
        print(f"❌ 找不到測試檔案：{test_file}")
        return
        
    calculate_rgb_ndvi(test_file)

if __name__ == "__main__":
    main()

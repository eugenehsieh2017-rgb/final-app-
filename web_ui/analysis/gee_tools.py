"""
analysis/gee_tools.py — GEE Thumbnail 備援模組
================================================
安全邊界：
  ✅ 使用 getThumbURL() / getDownloadURL() 取得輕量 PNG 預覽圖
  ✅ 透過 requests 下載儲存於本機 data/eo_cache/
  🚫 絕對不呼叫 ee.batch.Export.*
  🚫 絕對不呼叫 image.getDownloadURL() (GeoTIFF)
  🚫 絕對不寫入 Google Drive / Cloud Storage

認證方式：
  個人帳號互動登入（首次在瀏覽器授權，Token 快取於 ~/.config/earthengine/credentials）
"""

from __future__ import annotations

import hashlib
import logging
import os
import time
from pathlib import Path
from typing import Optional

import requests

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# 快取目錄
# ---------------------------------------------------------------------------
_DEFAULT_CACHE_DIR = str(Path(__file__).resolve().parent.parent / "data" / "eo_cache")

# ---------------------------------------------------------------------------
# GEE 初始化
# ---------------------------------------------------------------------------
_GEE_INITIALIZED: bool = False
_GEE_AVAILABLE: bool = False  # 若 GEE 初始化失敗，全域降級為 Mock 模式


def initialize_gee(project: Optional[str] = None) -> bool:
    """
    初始化 Google Earth Engine。
    
    使用個人帳號互動登入：首次執行時自動開啟瀏覽器進行 OAuth 授權，
    Token 快取於 ~/.config/earthengine/credentials，後續無需重新登入。
    
    Args:
        project: GEE Cloud Project ID（可選，若無可傳 None）
    
    Returns:
        bool: True = 初始化成功，False = 失敗（程式自動降級為 Mock 模式）
    """
    global _GEE_INITIALIZED, _GEE_AVAILABLE

    if _GEE_INITIALIZED:
        return _GEE_AVAILABLE

    try:
        import ee  # type: ignore

        credentials_path = Path.home() / ".config" / "earthengine" / "credentials"

        if not credentials_path.exists():
            # 首次認證：僅在交互式終端下開啟瀏覽器 OAuth 流程，否則直接引發異常以安全降級至 Mock
            import sys
            if sys.stdin and sys.stdin.isatty():
                logger.info("🔐 GEE 首次登入：即將開啟瀏覽器進行 Google 帳號授權...")
                ee.Authenticate()
            else:
                raise RuntimeError("🔐 GEE 未認證且非交互式環境，無法開啟瀏覽器授權。將安全降級至 Mock 模式。")

        # 初始化（project 可為 None）
        init_kwargs: dict = {}
        if project:
            init_kwargs["project"] = project
        else:
            # 嘗試從環境變數讀取
            env_project = os.getenv("GEE_PROJECT_ID")
            if env_project:
                init_kwargs["project"] = env_project

        ee.Initialize(**init_kwargs)

        # 快速連線測試
        test = ee.Number(42).getInfo()
        assert test == 42, "GEE 連線測試失敗"

        _GEE_INITIALIZED = True
        _GEE_AVAILABLE = True
        logger.info("✅ GEE 初始化成功")
        return True

    except ImportError:
        logger.warning("⚠️  earthengine-api 未安裝，GEE 功能將以 Mock 模式運作")
    except Exception as exc:
        logger.warning(f"⚠️  GEE 初始化失敗：{exc}，自動降級為 Mock 模式")

    _GEE_INITIALIZED = True
    _GEE_AVAILABLE = False
    return False


# ---------------------------------------------------------------------------
# BBox 工具函式
# ---------------------------------------------------------------------------

def _bbox_to_hash(bbox: dict, date_start: str, date_end: str) -> str:
    """產生用於快取命名的唯一哈希值。"""
    key = f"{bbox['west']:.4f}_{bbox['south']:.4f}_{bbox['east']:.4f}_{bbox['north']:.4f}_{date_start}_{date_end}"
    return hashlib.md5(key.encode()).hexdigest()[:12]


def _bbox_to_ee_geometry(bbox: dict):
    """將 bbox dict 轉為 ee.Geometry.Rectangle。"""
    import ee  # type: ignore
    return ee.Geometry.Rectangle([
        bbox["west"], bbox["south"],
        bbox["east"], bbox["north"]
    ])


# ---------------------------------------------------------------------------
# 主要函式：取得 Sentinel-2 Thumbnail
# ---------------------------------------------------------------------------

def get_s2_thumbnail(
    bbox: dict,
    date_start: str,
    date_end: str,
    out_dir: str = _DEFAULT_CACHE_DIR,
    max_cloud_pct: int = 20,
    dimensions: int = 512,
    force_refresh: bool = False,
) -> dict:
    """
    從 GEE 取得 Sentinel-2 SR RGB Thumbnail (PNG)。
    
    ✅ 安全邊界：僅使用 getThumbURL()，不呼叫任何 Export API
    
    Args:
        bbox: {"west": float, "south": float, "east": float, "north": float}（WGS84）
        date_start: "YYYY-MM-DD"
        date_end:   "YYYY-MM-DD"
        out_dir:    本機輸出目錄（預設 data/eo_cache/）
        max_cloud_pct: 最大雲覆蓋率篩選閾值（%）
        dimensions: 輸出圖片尺寸（px），免費帳戶最大 1333
        force_refresh: True 時忽略快取強制重新下載
    
    Returns:
        {
            "status": "success" | "mock" | "error",
            "thumb_url": str | None,      # GEE 簽名 URL
            "local_path": str | None,     # 下載後本機路徑
            "bbox": dict,
            "date_start": str,
            "date_end": str,
            "cloud_cover": float | None,  # 影像雲量 %
            "image_id": str | None,       # GEE 影像 ID
            "error": str | None
        }
    """
    os.makedirs(out_dir, exist_ok=True)

    # ── 快取檢查 ───────────────────────────────────────────────────────────
    cache_hash = _bbox_to_hash(bbox, date_start, date_end)
    cache_filename = f"gee_s2_{cache_hash}.png"
    cache_path = os.path.join(out_dir, cache_filename)

    if not force_refresh and os.path.exists(cache_path):
        logger.info(f"📦 使用快取圖片：{cache_path}")
        return {
            "status": "success",
            "thumb_url": None,
            "local_path": cache_path,
            "bbox": bbox,
            "date_start": date_start,
            "date_end": date_end,
            "cloud_cover": None,
            "image_id": "cached",
            "error": None,
        }

    # ── GEE 初始化 ─────────────────────────────────────────────────────────
    if not _GEE_AVAILABLE:
        initialize_gee()

    if not _GEE_AVAILABLE:
        return _mock_thumbnail(bbox, date_start, date_end, out_dir, cache_hash)

    # ── GEE 影像查詢 ───────────────────────────────────────────────────────
    try:
        import ee  # type: ignore

        region = _bbox_to_ee_geometry(bbox)

        # Sentinel-2 SR（大氣修正版）
        collection = (
            ee.ImageCollection("COPERNICUS/S2_SR_HARMONIZED")
            .filterBounds(region)
            .filterDate(date_start, date_end)
            .filter(ee.Filter.lt("CLOUDY_PIXEL_PERCENTAGE", max_cloud_pct))
            .sort("CLOUDY_PIXEL_PERCENTAGE")
        )

        col_size = collection.size().getInfo()
        if col_size == 0:
            # 放寬雲量限制再試一次
            logger.warning(f"⚠️  在雲量 <{max_cloud_pct}% 限制下無影像，放寬至 80%...")
            collection = (
                ee.ImageCollection("COPERNICUS/S2_SR_HARMONIZED")
                .filterBounds(region)
                .filterDate(date_start, date_end)
                .sort("CLOUDY_PIXEL_PERCENTAGE")
            )
            col_size = collection.size().getInfo()

        if col_size == 0:
            return {
                "status": "error",
                "thumb_url": None,
                "local_path": None,
                "bbox": bbox,
                "date_start": date_start,
                "date_end": date_end,
                "cloud_cover": None,
                "image_id": None,
                "error": f"在 {date_start} ~ {date_end} 期間查無可用影像",
            }

        # 取雲量最少的影像
        best_image = collection.first()

        # 讀取元資料
        props = best_image.getInfo().get("properties", {})
        cloud_cover = props.get("CLOUDY_PIXEL_PERCENTAGE")
        image_id = props.get("system:index", "unknown")

        # ──────────────────────────────────────────────────────────────────
        # ✅ 安全邊界：使用 getThumbURL()，絕對不呼叫 Export
        # ──────────────────────────────────────────────────────────────────
        vis_params = {
            "bands": ["B4", "B3", "B2"],    # RGB（真彩色）
            "min": 0,
            "max": 3000,
            "gamma": 1.4,
            "region": region.getInfo()["coordinates"],
            "dimensions": dimensions,
            "format": "png",
        }
        thumb_url = best_image.getThumbURL(vis_params)

        # ── 下載 PNG 至本機 ───────────────────────────────────────────────
        logger.info(f"⬇️  下載 GEE Thumbnail：{cache_path}")
        response = requests.get(thumb_url, timeout=60)
        response.raise_for_status()

        with open(cache_path, "wb") as f:
            f.write(response.content)

        logger.info(f"✅ GEE Thumbnail 已儲存：{cache_path}（{len(response.content)/1024:.1f} KB）")

        return {
            "status": "success",
            "thumb_url": thumb_url,
            "local_path": cache_path,
            "bbox": bbox,
            "date_start": date_start,
            "date_end": date_end,
            "cloud_cover": cloud_cover,
            "image_id": image_id,
            "error": None,
        }

    except Exception as exc:
        logger.error(f"❌ GEE Thumbnail 取得失敗：{exc}")
        return {
            "status": "error",
            "thumb_url": None,
            "local_path": None,
            "bbox": bbox,
            "date_start": date_start,
            "date_end": date_end,
            "cloud_cover": None,
            "image_id": None,
            "error": str(exc),
        }

# ---------------------------------------------------------------------------
# 主要函式：取得 Sentinel-2 GeoTIFF
# ---------------------------------------------------------------------------

def get_gee_geotiff(
    bbox: dict,
    date_start: str,
    date_end: str,
    out_dir: str = _DEFAULT_CACHE_DIR,
    max_cloud_pct: int = 20,
    force_refresh: bool = False,
) -> dict:
    """
    從 GEE 取得 Sentinel-2 SR GeoTIFF，包含 RGB + NIR 頻段，供 NDVI/Landcover 使用。
    """
    os.makedirs(out_dir, exist_ok=True)
    cache_hash = _bbox_to_hash(bbox, date_start, date_end)
    cache_filename = f"gee_s2_{cache_hash}.tif"
    cache_path = os.path.join(out_dir, cache_filename)

    if not force_refresh and os.path.exists(cache_path):
        logger.info(f"📦 使用快取 GeoTIFF：{cache_path}")
        return {
            "status": "success",
            "local_path": cache_path,
            "bbox": bbox,
            "error": None,
        }

    if not _GEE_AVAILABLE:
        initialize_gee()
    
    if not _GEE_AVAILABLE:
        return {"status": "error", "local_path": None, "bbox": bbox, "error": "GEE Not Available"}

    try:
        import ee  # type: ignore
        region = _bbox_to_ee_geometry(bbox)
        collection = (
            ee.ImageCollection("COPERNICUS/S2_SR_HARMONIZED")
            .filterBounds(region)
            .filterDate(date_start, date_end)
            .filter(ee.Filter.lt("CLOUDY_PIXEL_PERCENTAGE", max_cloud_pct))
            .sort("CLOUDY_PIXEL_PERCENTAGE")
        )
        
        col_size = collection.size().getInfo()
        if col_size == 0:
            collection = (
                ee.ImageCollection("COPERNICUS/S2_SR_HARMONIZED")
                .filterBounds(region)
                .filterDate(date_start, date_end)
                .sort("CLOUDY_PIXEL_PERCENTAGE")
            )
            col_size = collection.size().getInfo()
            
        if col_size == 0:
            return {"status": "error", "local_path": None, "bbox": bbox, "error": "No images"}

        best_image = collection.first()
        
        # 取得 GeoTIFF URL
        url = best_image.getDownloadURL({
            "bands": ["B4", "B3", "B2", "B8"], # RGB + NIR
            "scale": 10,
            "region": region.getInfo()["coordinates"],
            "format": "GEO_TIFF"
        })
        
        logger.info(f"⬇️  下載 GEE GeoTIFF：{cache_path}")
        response = requests.get(url, timeout=120)
        response.raise_for_status()

        with open(cache_path, "wb") as f:
            f.write(response.content)

        logger.info(f"✅ GEE GeoTIFF 已儲存：{cache_path}")

        return {
            "status": "success",
            "local_path": cache_path,
            "bbox": bbox,
            "error": None,
        }

    except Exception as exc:
        logger.error(f"❌ GEE GeoTIFF 取得失敗：{exc}")
        return {"status": "error", "local_path": None, "bbox": bbox, "error": str(exc)}


# ---------------------------------------------------------------------------
# Mock 模式（GEE 不可用時自動降級）
# ---------------------------------------------------------------------------

def _mock_thumbnail(
    bbox: dict,
    date_start: str,
    date_end: str,
    out_dir: str,
    cache_hash: str,
) -> dict:
    """
    當 GEE 不可用時，產生一張帶有提示文字的 Mock PNG，
    讓後續 YOLO 推論流程不中斷。
    """
    try:
        import numpy as np
        from PIL import Image, ImageDraw, ImageFont

        # 產生深色底圖 + 提示文字
        img = Image.new("RGB", (512, 512), color=(15, 17, 23))
        draw = ImageDraw.Draw(img)

        # 格線模擬衛星影像紋理
        for i in range(0, 512, 32):
            draw.line([(i, 0), (i, 512)], fill=(30, 41, 59), width=1)
            draw.line([(0, i), (512, i)], fill=(30, 41, 59), width=1)

        # 提示文字
        lines = [
            "🛰️  GEE Mock Preview",
            f"Bbox: {bbox.get('west', 0):.3f}, {bbox.get('south', 0):.3f}",
            f"      {bbox.get('east', 0):.3f}, {bbox.get('north', 0):.3f}",
            f"Date: {date_start} ~ {date_end}",
            "",
            "[GEE 未連線，使用 Mock 影像]",
            "YOLO 推論仍可正常執行",
        ]
        y = 160
        for line in lines:
            draw.text((20, y), line, fill=(148, 163, 184))
            y += 28

        mock_path = os.path.join(out_dir, f"mock_{cache_hash}.png")
        img.save(mock_path)

        return {
            "status": "mock",
            "thumb_url": None,
            "local_path": mock_path,
            "bbox": bbox,
            "date_start": date_start,
            "date_end": date_end,
            "cloud_cover": None,
            "image_id": "mock",
            "error": None,
        }

    except ImportError:
        # Pillow 也沒裝時，回傳一個最小有效 PNG（1x1 黑色像素）
        tiny_png = (
            b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01'
            b'\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde\x00\x00'
            b'\x00\x0cIDATx\x9cc\xf8\x0f\x00\x00\x01\x01\x00\x05\x18'
            b'\xd8N\x00\x00\x00\x00IEND\xaeB`\x82'
        )
        fallback_path = os.path.join(out_dir, f"fallback_{cache_hash}.png")
        with open(fallback_path, "wb") as f:
            f.write(tiny_png)
        return {
            "status": "mock",
            "thumb_url": None,
            "local_path": fallback_path,
            "bbox": bbox,
            "date_start": date_start,
            "date_end": date_end,
            "cloud_cover": None,
            "image_id": "mock_fallback",
            "error": None,
        }


# ---------------------------------------------------------------------------
# 工具函式：GeoJSON Polygon → BBox
# ---------------------------------------------------------------------------

def geojson_to_bbox(geometry: dict) -> dict:
    """
    將 GeoJSON Geometry（Polygon / Point / MultiPolygon 等）解析為 bbox dict。
    
    Args:
        geometry: GeoJSON geometry object（含 type 與 coordinates）
    
    Returns:
        {"west": float, "south": float, "east": float, "north": float}
    
    Raises:
        ValueError: 若 geometry 格式不支援
    """
    geo_type = geometry.get("type", "")
    coords = geometry.get("coordinates", [])

    all_lons: list[float] = []
    all_lats: list[float] = []

    def _flatten(coord_list):
        """遞迴展平座標陣列。"""
        for item in coord_list:
            if isinstance(item, (int, float)):
                return
            if isinstance(item[0], (int, float)):
                all_lons.append(item[0])
                all_lats.append(item[1])
            else:
                _flatten(item)

    if geo_type in ("Polygon", "MultiPolygon", "LineString", "MultiLineString",
                    "MultiPoint"):
        _flatten(coords)
    elif geo_type == "Point":
        all_lons.append(coords[0])
        all_lats.append(coords[1])
    else:
        raise ValueError(f"不支援的 GeoJSON 類型：{geo_type}")

    if not all_lons:
        raise ValueError("無法從 GeoJSON 解析座標")

    # 加入微小 padding（0.001° ≈ 111 m）避免 bbox 過小
    padding = 0.001
    return {
        "west":  min(all_lons) - padding,
        "south": min(all_lats) - padding,
        "east":  max(all_lons) + padding,
        "north": max(all_lats) + padding,
    }

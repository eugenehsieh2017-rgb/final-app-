"""
analysis/gee_dynamic_fetcher.py
================================
模組一：前端互動地圖與 GEE 動態圖資擷取

職責：
  1. 提供 Streamlit-Folium 互動地圖，讓使用者用「矩形框選工具」自訂 ROI。
  2. 將使用者畫出的矩形 GeoJSON 轉換為 bbox dict，呼叫 GEE 取得衛星影像。
  3. 回傳 (local_image_path, bbox_dict) 供 yolo26_detector 使用。

設計原則：
  - 所有 GEE 呼叫透過現有 gee_tools.get_s2_thumbnail()，不直接呼叫 GEE Export API。
  - 與 app.py 解耦：本模組可被 import 也可作為 Streamlit 子頁面嵌入。
"""

from __future__ import annotations

import logging
import os
from datetime import date, timedelta
from pathlib import Path
from typing import Optional, Tuple

logger = logging.getLogger(__name__)

# 專案根目錄
_PROJECT_ROOT = Path(__file__).resolve().parent.parent
_CACHE_DIR = str(_PROJECT_ROOT / "data" / "eo_cache")


# ---------------------------------------------------------------------------
# 核心函式：從 Folium Draw 結果取得影像
# ---------------------------------------------------------------------------

def fetch_image_from_drawn_bbox(
    drawn_geojson: dict,
    date_start: str,
    date_end: str,
    max_cloud_pct: int = 20,
    dimensions: int = 1024,
    force_refresh: bool = False,
) -> dict:
    """
    接收 streamlit-folium st_folium() 回傳的 last_active_drawing GeoJSON，
    呼叫 gee_tools.get_s2_thumbnail() 取得衛星影像。

    Parameters
    ----------
    drawn_geojson : dict
        folium Draw 的輸出，格式為 GeoJSON Feature 或 Geometry。
        支援 type=Feature（含 geometry 子欄位）或直接的 Geometry dict。
    date_start : str   「YYYY-MM-DD」
    date_end   : str   「YYYY-MM-DD」
    max_cloud_pct : int  最大雲量過濾（%），預設 20
    dimensions : int     輸出影像邊長（px），免費帳戶最大 1333，預設 1024
    force_refresh : bool True 時忽略快取強制重新下載

    Returns
    -------
    dict
        {
            "status"      : "success" | "mock" | "error",
            "local_path"  : str | None,   # 本機 PNG 路徑
            "bbox"        : dict,          # {west, south, east, north}
            "thumb_url"   : str | None,
            "cloud_cover" : float | None,
            "image_id"    : str | None,
            "date_start"  : str,
            "date_end"    : str,
            "error"       : str | None,
        }
    """
    from analysis.gee_tools import get_s2_thumbnail, geojson_to_bbox  # type: ignore

    # ── 解析 GeoJSON ──────────────────────────────────────────────────────
    try:
        geometry = _extract_geometry(drawn_geojson)
        bbox = geojson_to_bbox(geometry)
    except Exception as exc:
        logger.error("BBox 解析失敗：%s", exc)
        return {
            "status": "error",
            "local_path": None,
            "bbox": {},
            "thumb_url": None,
            "cloud_cover": None,
            "image_id": None,
            "date_start": date_start,
            "date_end": date_end,
            "error": f"無法解析框選範圍：{exc}",
        }

    logger.info(
        "GEE 影像擷取 | bbox W:%.5f S:%.5f E:%.5f N:%.5f | %s ~ %s",
        bbox["west"], bbox["south"], bbox["east"], bbox["north"],
        date_start, date_end,
    )

    # ── 呼叫 GEE ──────────────────────────────────────────────────────────
    result = get_s2_thumbnail(
        bbox=bbox,
        date_start=date_start,
        date_end=date_end,
        out_dir=_CACHE_DIR,
        max_cloud_pct=max_cloud_pct,
        dimensions=dimensions,
        force_refresh=force_refresh,
    )

    return result


# ---------------------------------------------------------------------------
# 輔助函式
# ---------------------------------------------------------------------------

def _extract_geometry(geojson: dict) -> dict:
    """
    從 folium Draw 回傳值中提取 geometry dict。
    支援三種格式：
      - GeoJSON Feature: {"type": "Feature", "geometry": {...}}
      - GeoJSON FeatureCollection（取第一個 Feature）
      - 直接 Geometry dict: {"type": "Polygon", "coordinates": [...]}
    """
    if not isinstance(geojson, dict):
        raise TypeError(f"預期 dict，但收到 {type(geojson)}")

    geo_type = geojson.get("type", "")

    if geo_type == "Feature":
        geometry = geojson.get("geometry")
        if not geometry:
            raise ValueError("Feature 中沒有 geometry 欄位")
        return geometry

    if geo_type == "FeatureCollection":
        features = geojson.get("features", [])
        if not features:
            raise ValueError("FeatureCollection 為空")
        return _extract_geometry(features[0])

    # 直接就是 Geometry（Polygon / Rectangle 等）
    if geo_type in ("Polygon", "MultiPolygon", "Point", "LineString"):
        return geojson

    raise ValueError(f"不支援的 GeoJSON type：{geo_type}")


def get_default_date_range() -> Tuple[date, date]:
    """回傳建議的預設日期範圍（2025-08-01 ~ 2025-11-30）。"""
    return date(2025, 8, 1), date(2025, 11, 30)


def validate_bbox_size(bbox: dict, max_deg: float = 0.5) -> bool:
    """
    確認 bbox 不超過 max_deg 度（避免 GEE 圖片太大 / 超過免費配額）。
    台灣 0.5° ≈ 55 km，適合縣市級別的分析。
    """
    width  = abs(bbox["east"]  - bbox["west"])
    height = abs(bbox["north"] - bbox["south"])
    return width <= max_deg and height <= max_deg


# ---------------------------------------------------------------------------
# Streamlit UI 元件（可被 app.py Tab 嵌入）
# ---------------------------------------------------------------------------

def render_gee_fetcher_ui(container=None) -> Optional[dict]:
    """
    渲染完整的 GEE 影像擷取 UI 元件，回傳擷取結果 dict（或 None）。

    此函式被設計為可嵌入 app.py 任意 Tab 的 Streamlit 元件。

    Parameters
    ----------
    container : streamlit container, optional
        若提供則在該 container 內渲染，否則在當前頁面位置渲染。

    Returns
    -------
    dict | None
        成功時回傳 fetch_image_from_drawn_bbox() 的結果，
        未操作或出錯時回傳 None。
    """
    try:
        import streamlit as st
        import folium
        from folium.plugins import Draw
        from streamlit_folium import st_folium
    except ImportError as e:
        if container:
            container.error(f"缺少依賴套件：{e}，請執行 pip install streamlit-folium folium")
        return None

    ctx = container if container else st

    ctx.markdown("#### 🗺️ Step 1：框選分析範圍")
    ctx.caption(
        "使用地圖右上角的 **矩形框選工具** (□) 在感興趣區域上畫一個矩形，"
        "建議框選範圍不超過 0.5° × 0.5°（約 55km × 55km）。"
    )

    # ── 日期設定 ────────────────────────────────────────────────────────
    default_start, default_end = get_default_date_range()
    col_d1, col_d2, col_cloud, col_dim = ctx.columns([2, 2, 1, 1])

    with col_d1:
        date_start = st.date_input(
            "起始日期",
            value=default_start,
            min_value=date(2015, 1, 1),
            max_value=date.today(),
            key="gee_date_start",
        )
    with col_d2:
        date_end = st.date_input(
            "結束日期",
            value=default_end,
            min_value=date(2015, 1, 2),
            max_value=date.today() + timedelta(days=1),
            key="gee_date_end",
        )
    with col_cloud:
        max_cloud = st.number_input(
            "最大雲量 %",
            min_value=0,
            max_value=100,
            value=20,
            step=5,
            key="gee_cloud_pct",
        )
    with col_dim:
        dimensions = st.selectbox(
            "影像解析度",
            options=[512, 768, 1024],
            index=2,
            key="gee_dimensions",
        )

    # ── 地圖 ────────────────────────────────────────────────────────────
    # 預設中心點：彰化縣大村鄉（本專題核心研究區域）
    center_lat, center_lon = 23.99, 120.55

    m = folium.Map(
        location=[center_lat, center_lon],
        zoom_start=14,
        tiles=None,  # 不使用預設底圖，改用衛星圖
    )

    # 衛星影像底圖（ESRI World Imagery）
    folium.TileLayer(
        tiles="https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
        attr="Esri World Imagery",
        name="🛰️ 衛星影像",
        overlay=False,
        control=True,
    ).add_to(m)

    # 標注底圖（地名顯示）
    folium.TileLayer(
        tiles="https://services.arcgisonline.com/ArcGIS/rest/services/Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}",
        attr="Esri Labels",
        name="📍 地名標注",
        overlay=True,
        control=True,
    ).add_to(m)

    # Draw 工具：僅開放矩形
    draw = Draw(
        draw_options={
            "rectangle": {"shapeOptions": {"color": "#38bdf8", "weight": 2}},
            "polygon": False,
            "circle": False,
            "circlemarker": False,
            "marker": False,
            "polyline": False,
        },
        edit_options={"edit": True, "remove": True},
        position="topright",
    )
    draw.add_to(m)

    folium.LayerControl(position="bottomright").add_to(m)

    # ── 顯示地圖 ────────────────────────────────────────────────────────
    map_result = st_folium(
        m,
        width="100%",
        height=480,
        returned_objects=["last_active_drawing"],
        key="gee_fetcher_map",
    )

    drawn = map_result.get("last_active_drawing") if map_result else None

    # ── 觸發擷取 ────────────────────────────────────────────────────────
    fetch_result: Optional[dict] = None

    if drawn:
        try:
            geometry = _extract_geometry(drawn)
            from analysis.gee_tools import geojson_to_bbox  # type: ignore
            bbox_preview = geojson_to_bbox(geometry)

            ctx.info(
                f"📐 已框選範圍：W={bbox_preview['west']:.5f}°, "
                f"S={bbox_preview['south']:.5f}°, "
                f"E={bbox_preview['east']:.5f}°, "
                f"N={bbox_preview['north']:.5f}°"
            )

            if not validate_bbox_size(bbox_preview):
                ctx.warning(
                    "⚠️ 框選範圍過大（超過 0.5° × 0.5°），GEE 影像可能無法產生或品質低落，"
                    "建議縮小範圍再試。"
                )

        except Exception:
            pass

        col_btn, col_force = ctx.columns([3, 1])
        with col_btn:
            do_fetch = st.button(
                "🛰️ 擷取 GEE 衛星影像",
                type="primary",
                use_container_width=True,
                key="gee_fetch_btn",
            )
        with col_force:
            force_refresh = st.checkbox("忽略快取", value=False, key="gee_force_refresh")

        if do_fetch:
            if date_start >= date_end:
                ctx.error("❌ 起始日期必須早於結束日期！")
            else:
                with st.spinner("🛰️ 正在從 GEE 取得 Sentinel-2 影像，請稍候…"):
                    fetch_result = fetch_image_from_drawn_bbox(
                        drawn_geojson=drawn,
                        date_start=str(date_start),
                        date_end=str(date_end),
                        max_cloud_pct=int(max_cloud),
                        dimensions=int(dimensions),
                        force_refresh=force_refresh,
                    )

                _render_fetch_result(ctx, fetch_result)

    else:
        ctx.info("👆 請先在地圖上畫一個矩形來框選分析範圍。")

    return fetch_result


def _render_fetch_result(ctx, result: dict) -> None:
    """渲染 GEE 擷取結果的 UI 回饋。"""
    import streamlit as st

    if not result:
        return

    status = result.get("status")
    local_path = result.get("local_path")

    if status == "success" and local_path and os.path.exists(local_path):
        ctx.success(
            f"✅ 影像擷取成功！\n"
            f"- 影像 ID：`{result.get('image_id', 'N/A')}`\n"
            f"- 雲量：{result.get('cloud_cover', 'N/A')}%\n"
            f"- 本機路徑：`{local_path}`"
        )
        ctx.image(local_path, caption="GEE Sentinel-2 True Color (B4/B3/B2)", use_container_width=True)

        # 儲存至 session_state 供 YOLO 模組使用
        st.session_state["gee_last_image_path"] = local_path
        st.session_state["gee_last_bbox"] = result.get("bbox", {})
        st.session_state["gee_last_result"] = result

    elif status == "mock":
        ctx.warning(
            f"⚠️ GEE 不可用，已使用 Mock 模式產生示意影像：`{local_path}`\n"
            f"YOLO 推論仍可在此影像上正常執行。"
        )
        if local_path and os.path.exists(local_path):
            ctx.image(local_path, caption="Mock 影像（GEE 未連線）", use_container_width=True)
        st.session_state["gee_last_image_path"] = local_path
        st.session_state["gee_last_bbox"] = result.get("bbox", {})
        st.session_state["gee_last_result"] = result

    else:
        ctx.error(
            f"❌ 影像擷取失敗：{result.get('error', '未知錯誤')}\n"
            f"請確認 GEE 認證狀態或縮小框選範圍後重試。"
        )


# ---------------------------------------------------------------------------
# 純函式 API（供 app.py Agent Tool 呼叫，不含 Streamlit 元素）
# ---------------------------------------------------------------------------

def gee_fetch_tool(
    west: float,
    south: float,
    east: float,
    north: float,
    date_start: str,
    date_end: str,
    max_cloud_pct: int = 20,
    dimensions: int = 1024,
    force_refresh: bool = False,
) -> dict:
    """
    純函式版的 GEE 影像擷取工具，供 LLM HermesAgent 作為 Tool 呼叫。

    Parameters
    ----------
    west, south, east, north : float  WGS84 座標（EPSG:4326）
    date_start, date_end : str         "YYYY-MM-DD"
    max_cloud_pct : int                最大雲量 %（預設 20）
    dimensions : int                   輸出影像尺寸 px（預設 1024，最大 1333）
    force_refresh : bool               忽略快取（預設 False）

    Returns
    -------
    dict  同 fetch_image_from_drawn_bbox() 回傳格式
    """
    from analysis.gee_tools import get_s2_thumbnail  # type: ignore

    bbox = {"west": west, "south": south, "east": east, "north": north}

    logger.info(
        "gee_fetch_tool | bbox W:%.5f S:%.5f E:%.5f N:%.5f | %s ~ %s",
        west, south, east, north, date_start, date_end,
    )

    return get_s2_thumbnail(
        bbox=bbox,
        date_start=date_start,
        date_end=date_end,
        out_dir=_CACHE_DIR,
        max_cloud_pct=max_cloud_pct,
        dimensions=dimensions,
        force_refresh=force_refresh,
    )


# ---------------------------------------------------------------------------
# CLI 快速測試
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import json
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

    # 測試：大村鄉範圍
    test_bbox = {
        "west":  120.530,
        "south":  23.970,
        "east":  120.570,
        "north":  24.010,
    }

    print("=" * 60)
    print("gee_dynamic_fetcher.py — CLI 測試")
    print("=" * 60)
    print(f"測試 bbox: {json.dumps(test_bbox, indent=2)}")
    print(f"日期範圍: 2025-08-01 ~ 2025-11-30")
    print()

    result = gee_fetch_tool(
        west=test_bbox["west"],
        south=test_bbox["south"],
        east=test_bbox["east"],
        north=test_bbox["north"],
        date_start="2025-08-01",
        date_end="2025-11-30",
    )

    print("結果：")
    for k, v in result.items():
        print(f"  {k}: {v}")

    if result.get("status") in ("success", "mock"):
        print(f"\n✅ 影像儲存於：{result['local_path']}")
    else:
        print(f"\n❌ 錯誤：{result.get('error')}")

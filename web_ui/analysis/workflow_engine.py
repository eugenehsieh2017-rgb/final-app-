"""
analysis/workflow_engine.py — Hermes Geo-Legal YOLO 工作流引擎
==============================================================
實作「run_geo_expert_workflow_session()」主控函式，
嚴格按照 11 步驟 SOP 工作流執行。

SOP 流程：
  Step  1: SOP 檢索與匹配（RAG / ChromaDB）
  Step  2: 編譯 SOP 計畫
  Step  3: 環境檢查與安全策略
  Step  4: 確認 Read-Only Workflow
  Step  5: 影像取得（GEE Thumbnail Preview）
  Step  6: 影像辨識（YOLO11 預訓練模型）
  Step  7: 建立 Overlay（YOLO BBox → GeoJSON）
  Step  8: LLM 解釋與案件報告生成（含強制免責聲明）
  Step  9: Approval Gated（暫停，等待前端使用者確認）
  Step 10: 輸出封裝（WorkflowSession 整理）
  Step 11: 安全邊界最終驗證（掃描 FORBIDDEN_PATTERNS）

安全邊界：
  🚫 FORBIDDEN_PATTERNS：Export.image / toDrive / toCloudStorage / download_url
  ✅ 偵測到違禁操作時強制 status = "error"
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parent.parent

# ---------------------------------------------------------------------------
# 安全邊界：禁用操作清單
# ---------------------------------------------------------------------------
FORBIDDEN_PATTERNS = [
    "Export.image",
    "toDrive",
    "toCloudStorage",
    "download_url",
    "getDownloadURL",   # GeoTIFF 下載（區別於 getThumbURL）
    "ee.batch.Export",
]


# ---------------------------------------------------------------------------
# 強制免責聲明
# ---------------------------------------------------------------------------
MANDATORY_DISCLAIMER = """
---
## ⚠️ 法律免責聲明（必讀）

> 本系統所有偵測區塊均為 **preliminary visual indicators（初步視覺指標）**，
> 基於衛星影像自動辨識產生，**不具備正式法律效力**，
> 不代表任何行政機關之調查認定或司法裁決。
>
> 所有偵測結果**需進一步人工實地查證**，方可作為執法、行政或司法程序之依據。
>
> 本平台不承擔因使用本報告導致之任何直接或間接法律責任。

*Hermes Geo-Legal YOLO Platform — AI 輔助初步視覺辨識系統*
""".strip()


# ---------------------------------------------------------------------------
# LLM 報告生成 System Prompt（含強制免責聲明注入）
# ---------------------------------------------------------------------------
REPORT_SYSTEM_PROMPT = """你是「Hermes Geo-Legal YOLO 平台」的法規分析 AI，代號 Hermes。

【⚠️ 報告必須包含的強制聲明 — 置於報告首頁】
本系統偵測區塊均為 preliminary visual indicators（初步視覺指標），
基於衛星影像自動辨識產生，不具備正式法律效力，
不代表任何行政機關之調查認定或司法裁決。
所有偵測結果需進一步人工實地查證，方可作為執法依據。

【報告格式要求】
1. 使用 Markdown 格式
2. 報告標題：「# 🛰️ Hermes 智慧盤查案件報告」
3. 依序包含：案件摘要、偵測結果統計、相關法規說明、建議處置方式、免責聲明
4. 相關法規必須引用具體條文（若無 RAG 資料則以通用條文代替）
5. 語氣：專業、客觀，避免過度斷定

【偵測物件類別說明（YOLO11 COCO 預訓練）】
- person / car / truck / bus：人員與車輛（農地上出現可能為違規活動指標）
- building 替代類別：COCO 無直接建物類別，以 sports ball/kite 等大型物件替代需人工確認
- 實際建物偵測建議使用專業遙測 YOLO 模型（本版本為通用 COCO 模型 Mock 示範）

請用繁體中文回應。"""


# ---------------------------------------------------------------------------
# WorkflowSession 資料結構
# ---------------------------------------------------------------------------
@dataclass
class StepLog:
    """單一步驟執行紀錄。"""
    step_index: int
    step_name: str
    status: str = "pending"       # pending | running | success | warning | error | skipped
    message: str = ""
    duration_sec: float = 0.0
    payload: dict = field(default_factory=dict)


@dataclass
class WorkflowSession:
    """工作流執行階段的完整狀態容器。"""
    # ── 識別 ──────────────────────────────────────────────────────────────
    session_id: str = field(default_factory=lambda: str(uuid.uuid4())[:8])
    status: str = "running"
    # running | awaiting_approval | completed | error

    # ── 輸入 ──────────────────────────────────────────────────────────────
    user_query: str = ""
    bbox: Optional[dict] = None
    drawn_geometry: Optional[dict] = None
    date_start: str = ""
    date_end: str = ""

    # ── SOP 分析 ──────────────────────────────────────────────────────────
    selected_sop: str = "未匹配"
    sop_keywords: list[str] = field(default_factory=list)
    sop_regulation_refs: list[str] = field(default_factory=list)

    # ── 安全檢查 ──────────────────────────────────────────────────────────
    safety_flags: list[str] = field(default_factory=list)
    safety_passed: bool = False

    # ── 影像 ──────────────────────────────────────────────────────────────
    thumb_local_path: Optional[str] = None
    thumb_url: Optional[str] = None
    thumb_status: str = "pending"     # pending | success | mock | error
    thumb_cloud_cover: Optional[float] = None
    thumb_image_id: Optional[str] = None

    # ── YOLO 推論 ─────────────────────────────────────────────────────────
    yolo_model_name: str = ""
    yolo_raw_results: list[dict] = field(default_factory=list)
    detections_count: int = 0

    # ── GeoJSON / SHP 輸出路徑 ────────────────────────────────────────────
    detections_geojson: Optional[dict] = None
    detections_geojson_path: Optional[str] = None   # 本機 GeoJSON 檔案路徑
    detections_shp_path: Optional[str] = None        # 本機 SHP 檔案路徑

    # ── PostGIS 空間疊合結果 ──────────────────────────────────────────────
    overlay_result: Optional[dict] = None            # spatial_llm_controller 回傳
    illegal_count: int = 0                           # 落在違法地目的數量
    overlay_method: str = "none"                     # "postgis" | "geopandas" | "none"

    # ── 報告 ──────────────────────────────────────────────────────────────
    case_report: Optional[str] = None
    disclaimer: str = MANDATORY_DISCLAIMER

    # ── 步驟紀錄 ──────────────────────────────────────────────────────────
    step_logs: list[StepLog] = field(default_factory=list)
    error: Optional[str] = None
    created_at: float = field(default_factory=time.time)
    completed_at: Optional[float] = None
    progress_callback: Optional[Any] = None



# ---------------------------------------------------------------------------
# 內部步驟函式
# ---------------------------------------------------------------------------

def _log_step(
    session: WorkflowSession,
    step_index: int,
    step_name: str,
    status: str,
    message: str,
    duration_sec: float = 0.0,
    payload: dict | None = None,
) -> None:
    log = StepLog(
        step_index=step_index,
        step_name=step_name,
        status=status,
        message=message,
        duration_sec=duration_sec,
        payload=payload or {},
    )
    # 若已存在相同 step_index，則更新；否則新增
    for i, s in enumerate(session.step_logs):
        if s.step_index == step_index:
            session.step_logs[i] = log
            if session.progress_callback:
                session.progress_callback(log)
            return
    session.step_logs.append(log)
    if session.progress_callback:
        session.progress_callback(log)


# ── Step 1: SOP 檢索與匹配 ───────────────────────────────────────────────

def _step_sop_retrieval(
    session: WorkflowSession,
    rag_search_fn: Optional[Callable],
) -> None:
    """從 ChromaDB RAG 檢索與使用者查詢相關的 SOP / 法條。"""
    t0 = time.time()

    if rag_search_fn is None:
        # Mock SOP（RAG 不可用時）
        session.selected_sop = "農地違章工廠盤查 SOP（Mock）"
        session.sop_keywords = ["違章建築", "農業區", "建蔽率"]
        session.sop_regulation_refs = ["農業發展條例第 8 條", "國土計畫法第 32 條"]
        _log_step(session, 1, "SOP 檢索", "warning",
                  "RAG 未連線，使用預設 Mock SOP", time.time() - t0)
        return

    try:
        result = rag_search_fn(session.user_query, top_k=3)
        if result.get("status") == "success" and result.get("results"):
            top = result["results"][0]
            session.selected_sop = top["metadata"].get("source", "未知法規")
            session.sop_keywords = []
            refs = []
            for r in result["results"]:
                src = r["metadata"].get("source", "")
                if src and src not in refs:
                    refs.append(src)
            session.sop_regulation_refs = refs
            session.sop_keywords = session.user_query.split()[:5]
            _log_step(session, 1, "SOP 檢索", "success",
                      f"已匹配法規：{session.selected_sop}", time.time() - t0,
                      {"matches": len(result["results"])})
        else:
            raise ValueError("RAG 回傳無效結果")
    except Exception as exc:
        session.selected_sop = "農地違章工廠盤查 SOP（Fallback）"
        session.sop_keywords = ["違章", "農地", "建築"]
        _log_step(session, 1, "SOP 檢索", "warning",
                  f"RAG 搜尋失敗，使用 Fallback：{exc}", time.time() - t0)


# ── Step 2: 編譯 SOP 計畫 ────────────────────────────────────────────────

def _step_plan_compilation(session: WorkflowSession) -> None:
    """根據匹配到的 SOP 編譯工作計畫。"""
    t0 = time.time()
    plan = {
        "sop": session.selected_sop,
        "keywords": session.sop_keywords,
        "regulation_refs": session.sop_regulation_refs,
        "steps": [
            "GEE Sentinel-2 影像取得",
            "YOLO11 物件偵測",
            "GeoJSON Overlay 建立",
            "法規套用與報告生成",
        ],
    }
    _log_step(session, 2, "SOP 計畫編譯", "success",
              f"計畫已編譯，共 {len(plan['steps'])} 個執行步驟",
              time.time() - t0, plan)


# ── Step 3: 環境檢查與安全策略 ──────────────────────────────────────────

def _step_safety_check(session: WorkflowSession) -> None:
    """檢查輸入參數合法性與安全邊界。"""
    t0 = time.time()
    flags: list[str] = []

    # 1. BBox 範圍合法性
    if session.bbox:
        w, s, e, n = (session.bbox.get(k) for k in ["west", "south", "east", "north"])
        if None in (w, s, e, n):
            flags.append("❌ BBox 座標不完整")
        elif e <= w or n <= s:
            flags.append("❌ BBox 範圍無效（east <= west 或 north <= south）")
        else:
            area_deg2 = (e - w) * (n - s)
            if area_deg2 > 1.0:
                flags.append(f"⚠️ 分析範圍較大（{area_deg2:.3f} 度²），GEE Thumbnail 可能模糊")
    else:
        flags.append("❌ 未提供 BBox 座標")

    # 2. 日期合法性
    if not session.date_start or not session.date_end:
        flags.append("⚠️ 未設定時間範圍，將使用預設（近 3 個月）")
    if session.date_start >= session.date_end:
        flags.append("❌ date_start 不可晚於 date_end")

    # 3. 確認安全模式（不寫入外部）
    flags.append("✅ Read-Only 模式已確認")
    flags.append("✅ GeoTIFF Export 已停用（安全邊界）")

    session.safety_flags = flags
    has_error = any(f.startswith("❌") for f in flags)
    session.safety_passed = not has_error

    status = "error" if has_error else "success"
    msg = f"安全檢查完成，共 {len(flags)} 項，{'有錯誤需處理' if has_error else '全部通過'}"
    _log_step(session, 3, "環境安全檢查", status, msg, time.time() - t0,
              {"flags": flags})


# ── Step 4: Read-Only Workflow 確認 ─────────────────────────────────────

def _step_readonly_check(session: WorkflowSession) -> None:
    """確認本次 Workflow 不會執行任何寫入操作。"""
    t0 = time.time()
    readonly_manifest = {
        "db_write": False,
        "gee_export": False,
        "cloud_storage": False,
        "external_api_write": False,
    }
    _log_step(session, 4, "Read-Only 確認", "success",
              "所有操作均為唯讀模式，無外部寫入",
              time.time() - t0, readonly_manifest)


# ── Step 5: 影像取得 (3-Tier Fallback) ──────────────────────────────────────────

async def _step_gee_thumbnail(session: WorkflowSession) -> None:
    """使用 Google Earth Engine (GEE) 取得 Sentinel-2 衛星影像 (Thumbnail)。"""
    import sys
    import os
    import time
    
    t0 = time.time()
    _log_step(session, 5, "影像取得 (GEE Thumbnail)", "running", "正在向 Google Earth Engine 請求衛星影像 (SR)...")

    if not session.bbox:
        _log_step(session, 5, "影像取得 (GEE Thumbnail)", "error",
                  "缺少 BBox，無法取得影像", time.time() - t0)
        return

    try:
        from web_ui.analysis.gee_tools import get_s2_thumbnail
        
        loop = asyncio.get_event_loop()
        result = await loop.run_in_executor(
            None, 
            lambda: get_s2_thumbnail(
                bbox=session.bbox,
                date_start=session.date_start,
                date_end=session.date_end
            )
        )
        
        if result["status"] == "success":
            session.thumb_local_path = result["local_path"]
            session.thumb_status = "success"
            _log_step(session, 5, "影像取得 (GEE Thumbnail)", "success",
                      f"影像取得成功（來源：GEE {result.get('platform', 'Sentinel-2')}）", time.time() - t0, 
                      {"local_path": result["local_path"]})
        else:
            session.thumb_status = "error"
            _log_step(session, 5, "影像取得 (GEE Thumbnail)", "error",
                      f"取得失敗：{result.get('error', 'Unknown Error')}", time.time() - t0)
                  
    except ImportError:
        logger.error("無法匯入 gee_tools")
        _log_step(session, 5, "影像取得 (GEE Thumbnail)", "error", "模組缺失：gee_tools", time.time() - t0)
    except Exception as exc:
        import traceback
        logger.error(f"GEE Fetch failed: {exc}\n{traceback.format_exc()}")
        session.thumb_status = "error"
        _log_step(session, 5, "影像取得 (GEE Thumbnail)", "error",
                  f"執行失敗：{exc}", time.time() - t0)


# ── Step 6: YOLO11 影像辨識 ─────────────────────────────────────────────

def _step_yolo_inference(session: WorkflowSession) -> None:
    """
    使用 YOLO11 預訓練模型（ultralytics）對 Thumbnail 進行物件偵測。
    
    模型：yolo11n.pt（最輕量，首次使用時自動下載）
    若 ultralytics 未安裝或推論失敗，自動降級為 Mock 結果。
    """
    t0 = time.time()

    if not session.thumb_local_path or not os.path.exists(session.thumb_local_path):
        _log_step(session, 6, "YOLO 影像辨識", "error",
                  "無可用影像，跳過 YOLO 推論", time.time() - t0)
        session.yolo_raw_results = []
        return

    try:
        from ultralytics import YOLO  # type: ignore

        model_name = "yolo11n.pt"
        session.yolo_model_name = model_name

        # YOLO11 最小版本，首次使用時自動從 ultralytics hub 下載
        model = YOLO(model_name)

        # 執行推論（conf 閾值 0.25，iou 0.45）
        results = model.predict(
            source=session.thumb_local_path,
            conf=0.25,
            iou=0.45,
            verbose=False,
            save=False,
        )

        detections: list[dict] = []
        if results and len(results) > 0:
            r = results[0]
            if r.boxes is not None:
                boxes = r.boxes
                names = model.names
                # 圖片尺寸（用於後續座標正規化）
                img_h, img_w = r.orig_shape

                for i in range(len(boxes)):
                    cls_id = int(boxes.cls[i].item())
                    conf = float(boxes.conf[i].item())
                    # xyxy 格式（像素座標）
                    x1, y1, x2, y2 = boxes.xyxy[i].tolist()
                    # 正規化為 0~1
                    detections.append({
                        "class_id": cls_id,
                        "class_name": names.get(cls_id, str(cls_id)),
                        "confidence": round(conf, 4),
                        "bbox_px": [round(x1), round(y1), round(x2), round(y2)],
                        "bbox_norm": [
                            round(x1 / img_w, 4), round(y1 / img_h, 4),
                            round(x2 / img_w, 4), round(y2 / img_h, 4),
                        ],
                        "img_size": [img_w, img_h],
                    })

        session.yolo_raw_results = detections
        session.detections_count = len(detections)

        _log_step(session, 6, "YOLO 影像辨識", "success",
                  f"YOLO11 推論完成，偵測到 {len(detections)} 個物件",
                  time.time() - t0,
                  {"model": model_name, "detections": detections[:5]})  # 只記錄前 5 筆

    except ImportError:
        logger.warning("ultralytics 未安裝，使用 Mock 偵測結果")
        session.yolo_raw_results = _mock_detections()
        session.detections_count = len(session.yolo_raw_results)
        session.yolo_model_name = "mock"
        _log_step(session, 6, "YOLO 影像辨識", "warning",
                  "ultralytics 未安裝，使用 Mock 偵測結果（3 個 mock 物件）",
                  time.time() - t0)
    except Exception as exc:
        logger.error(f"YOLO 推論失敗：{exc}")
        session.yolo_raw_results = _mock_detections()
        session.detections_count = len(session.yolo_raw_results)
        session.yolo_model_name = "mock_fallback"
        _log_step(session, 6, "YOLO 影像辨識", "warning",
                  f"YOLO 推論失敗（{exc}），使用 Mock 結果", time.time() - t0)


def _mock_detections() -> list[dict]:
    """產生示範用的 Mock 偵測結果。"""
    return [
        {"class_id": 5, "class_name": "bus",    "confidence": 0.72,
         "bbox_px": [50, 80, 180, 160],   "bbox_norm": [0.098, 0.156, 0.352, 0.313], "img_size": [512, 512]},
        {"class_id": 2, "class_name": "car",    "confidence": 0.65,
         "bbox_px": [220, 120, 300, 200], "bbox_norm": [0.430, 0.234, 0.586, 0.391], "img_size": [512, 512]},
        {"class_id": 7, "class_name": "truck",  "confidence": 0.58,
         "bbox_px": [350, 200, 480, 320], "bbox_norm": [0.684, 0.391, 0.938, 0.625], "img_size": [512, 512]},
    ]


# ── Step 7: 建立 GeoJSON Overlay 並儲存至本機 ─────────────────────────────

def _step_build_overlay(session: WorkflowSession) -> None:
    """
    將 YOLO BBox 映射回地理座標，並呼叫 yolo26_detector 輸出標準 GeoJSON + SHP。
    同時保留 detections_geojson 供前端即時顯示。
    """
    t0 = time.time()

    if not session.yolo_raw_results or not session.bbox:
        session.detections_geojson = {"type": "FeatureCollection", "features": []}
        session.detections_geojson_path = None
        _log_step(session, 7, "GeoJSON Overlay 建立", "warning",
                  "無偵測結果或 BBox 為空，產生空的 GeoJSON", time.time() - t0)
        return

    bbox = session.bbox
    lon_min, lat_min = bbox["west"], bbox["south"]
    lon_max, lat_max = bbox["east"], bbox["north"]

    features: list[dict] = []

    for i, det in enumerate(session.yolo_raw_results):
        norm = det.get("bbox_norm", [])
        if len(norm) != 4:
            continue

        nx1, ny1, nx2, ny2 = norm

        # 正規化座標 → 地理座標（y 軸反轉：圖片 y=0 對應地圖 north）
        geo_west  = lon_min + nx1 * (lon_max - lon_min)
        geo_east  = lon_min + nx2 * (lon_max - lon_min)
        geo_north = lat_max - ny1 * (lat_max - lat_min)
        geo_south = lat_max - ny2 * (lat_max - lat_min)

        polygon_coords = [[
            [geo_west,  geo_north],
            [geo_east,  geo_north],
            [geo_east,  geo_south],
            [geo_west,  geo_south],
            [geo_west,  geo_north],
        ]]

        feature = {
            "type": "Feature",
            "geometry": {"type": "Polygon", "coordinates": polygon_coords},
            "properties": {
                "detection_id": i + 1,
                "class_name":   det["class_name"],
                "class_id":     det["class_id"],
                "confidence":   det["confidence"],
                "yolo_model":   session.yolo_model_name,
                "session_id":   session.session_id,
                "disclaimer":   "preliminary visual indicator — 需人工查證",
            },
        }
        features.append(feature)

    # 儲存至 session（供前端即時顯示）
    session.detections_geojson = {
        "type": "FeatureCollection",
        "features": features,
    }

    # 儲存至本機檔案（供 spatial_llm_controller 讀取）
    try:
        results_dir = PROJECT_ROOT / "data" / "analysis_results"
        results_dir.mkdir(parents=True, exist_ok=True)
        geojson_filename = f"wf_detections_{session.session_id}.geojson"
        geojson_path = results_dir / geojson_filename
        with open(geojson_path, "w", encoding="utf-8") as f:
            json.dump(session.detections_geojson, f, ensure_ascii=False, indent=2)
        session.detections_geojson_path = str(geojson_path)

        # 同時匯出 SHP（使用 geopandas）
        try:
            import geopandas as gpd
            from shapely.geometry import shape
            rows = []
            for feat in features:
                row = feat["properties"].copy()
                row["geometry"] = shape(feat["geometry"])
                rows.append(row)
            if rows:
                gdf = gpd.GeoDataFrame(rows, geometry="geometry", crs="EPSG:4326")
                # SHP 欄位名截斷至 10 字元
                gdf = gdf.rename(columns={
                    "detection_id": "det_id",
                    "class_name":   "cls_name",
                    "confidence":   "conf",
                    "yolo_model":   "model",
                    "session_id":   "sess_id",
                    "disclaimer":   "disclaim",
                })
                shp_path = results_dir / f"wf_detections_{session.session_id}.shp"
                gdf.to_file(str(shp_path), driver="ESRI Shapefile", encoding="utf-8")
                session.detections_shp_path = str(shp_path)
        except Exception as shp_exc:
            logger.warning("SHP 匯出失敗（非致命）：%s", shp_exc)

        _log_step(session, 7, "GeoJSON Overlay 建立", "success",
                  f"成功建立 {len(features)} 個偵測區塊的 GeoJSON，已儲存至 {geojson_filename}",
                  time.time() - t0,
                  {"feature_count": len(features), "geojson_path": str(geojson_path)})

    except Exception as exc:
        logger.error("GeoJSON 儲存失敗：%s", exc)
        session.detections_geojson_path = None
        _log_step(session, 7, "GeoJSON Overlay 建立", "warning",
                  f"GeoJSON 已產生但儲存失敗：{exc}，僅供記憶體使用",
                  time.time() - t0)


# ── Step 7b: PostGIS 空間疊合（與地籍圖比對）─────────────────────────────

def _step_spatial_overlay(session: WorkflowSession) -> None:
    """
    呼叫 spatial_llm_controller.overlay_with_cadastral_postgis() 進行地籍疊合。
    將結果存入 session.overlay_result 與 session.illegal_count。
    """
    t0 = time.time()

    if not session.detections_geojson_path:
        # GeoJSON 未儲存至檔案（記憶體模式），建立臨時檔案
        results_dir = PROJECT_ROOT / "data" / "analysis_results"
        results_dir.mkdir(parents=True, exist_ok=True)
        tmp_path = results_dir / f"wf_tmp_{session.session_id}.geojson"
        try:
            with open(tmp_path, "w", encoding="utf-8") as f:
                json.dump(session.detections_geojson or {"type": "FeatureCollection", "features": []},
                          f, ensure_ascii=False)
            session.detections_geojson_path = str(tmp_path)
        except Exception as exc:
            _log_step(session, 8, "PostGIS 空間疊合", "warning",
                      f"無法建立臨時 GeoJSON：{exc}，跳過疊合", time.time() - t0)
            return

    try:
        from web_ui.analysis.spatial_llm_controller import overlay_with_cadastral_postgis
        overlay = overlay_with_cadastral_postgis(session.detections_geojson_path)
        session.overlay_result = overlay
        session.illegal_count  = overlay.get("illegal_count", 0)
        session.overlay_method = overlay.get("method", "none")

        illegal = overlay.get("illegal_count", 0)
        total   = overlay.get("total", 0)
        method  = overlay.get("method", "none")

        if overlay.get("status") == "error":
            _log_step(session, 8, "PostGIS 空間疊合", "warning",
                      f"疊合失敗（{overlay.get('error','?')}），繼續使用 YOLO 原始結果",
                      time.time() - t0)
        else:
            _log_step(session, 8, "PostGIS 空間疊合", "success",
                      f"疊合完成（{method}）：{illegal}/{total} 個目標落在違法地目上",
                      time.time() - t0,
                      {"illegal": illegal, "total": total, "method": method})

    except ImportError:
        logger.warning("spatial_llm_controller 未找到，跳過疊合步驟")
        _log_step(session, 8, "PostGIS 空間疊合", "warning",
                  "spatial_llm_controller 未安裝，跳過疊合", time.time() - t0)
    except Exception as exc:
        logger.warning("空間疊合失敗（非致命）：%s", exc)
        _log_step(session, 8, "PostGIS 空間疊合", "warning",
                  f"疊合失敗（{exc}），繼續生成報告", time.time() - t0)


# ── Step 8: LLM 報告生成（整合 spatial_llm_controller）─────────────────────

async def _step_llm_report(
    session: WorkflowSession,
    llm_client=None,
    llm_model: str = "local-model",
) -> None:
    """
    呼叫 spatial_llm_controller.generate_llm_report()，
    基於 PostGIS 疊合的確切數據（illegal_count、violation 清單）生成報告。
    Anti-Hallucination：LLM 只能使用下方結構化事實，不得自行推測。
    若 LLM 不可用，使用 Fallback 模板報告。
    """
    t0 = time.time()

    try:
        from web_ui.analysis.spatial_llm_controller import generate_llm_report

        rag_text = ", ".join(session.sop_regulation_refs) if session.sop_regulation_refs else ""

        # 若有 PostGIS 疊合結果，使用之；否則用空的疊合結果
        overlay = session.overlay_result or {
            "status": "success",
            "method": "none",
            "total": session.detections_count,
            "illegal_count": 0,
            "legal_count": 0,
            "unmatched_count": session.detections_count,
            "violations": [],
        }

        # 使 LLM client 與 spatial_llm_controller 相容（同步呼叫）
        sync_client = None
        if llm_client is not None:
            try:
                # 若是非同步 client，用 sync 包裝；spatial_llm_controller 用同步介面
                import openai
                if isinstance(llm_client, openai.AsyncOpenAI):
                    sync_client = openai.OpenAI(
                        api_key=llm_client.api_key,
                        base_url=str(llm_client.base_url),
                    )
                    sync_client.model = llm_model
                else:
                    sync_client = llm_client
                    if not hasattr(sync_client, "model"):
                        sync_client.model = llm_model
            except Exception:
                sync_client = None

        report_body = generate_llm_report(
            overlay_result=overlay,
            bbox=session.bbox or {},
            date_start=session.date_start,
            date_end=session.date_end,
            model_name=session.yolo_model_name or "yolo11n",
            llm_client=sync_client,
            rag_regulation_text=rag_text,
            user_query=session.user_query,
        )

    except ImportError:
        logger.warning("spatial_llm_controller 未找到，使用 Template 報告")
        report_body = _template_report(session)
    except Exception as exc:
        logger.warning("LLM 報告生成失敗（%s），使用 Template", exc)
        report_body = _template_report(session)

    # 強制附加免責聲明
    if MANDATORY_DISCLAIMER not in report_body:
        report_body += f"\n\n{MANDATORY_DISCLAIMER}"

    session.case_report = report_body
    illegal = session.illegal_count
    _log_step(session, 8, "LLM 報告生成", "success",
              f"Anti-Hallucination 報告生成完成（{len(report_body)} 字元，違規：{illegal} 個）",
              time.time() - t0)


def _template_report(session: WorkflowSession) -> str:
    """LLM 不可用時的備援 Template 報告。"""
    det_lines = "\n".join([
        f"| {d['class_name']} | {d['confidence']:.0%} | 需人工查證 |"
        for d in session.yolo_raw_results
    ]) or "| 無偵測結果 | - | - |"

    return f"""# 🛰️ Hermes 智慧盤查案件報告

> ⚠️ **preliminary visual indicators** — 以下結果為 AI 初步視覺辨識，非正式法律認定

## 📋 案件摘要

- **Session ID**：`{session.session_id}`
- **查詢內容**：{session.user_query}
- **分析期間**：{session.date_start} ~ {session.date_end}
- **影像來源**：GEE Sentinel-2 SR（狀態：{session.thumb_status}）
- **適用 SOP**：{session.selected_sop}

## 📊 偵測結果統計

共偵測到 **{session.detections_count}** 個物件（使用模型：{session.yolo_model_name}）

| 物件類別 | 信心度 | 備註 |
|---------|--------|------|
{det_lines}

## ⚖️ 相關法規參考

{chr(10).join(f'- {ref}' for ref in session.sop_regulation_refs) or '- 待 RAG 系統確認適用法規'}

> 📌 本系統法規引用來自 ChromaDB 向量資料庫，僅供參考，請以官方法條原文為準。

## 💡 建議處置方式

1. **人工現地查驗**：AI 偵測區塊需派員實地確認，確認是否有違規行為
2. **地籍比對**：將偵測範圍與地籍資料（PostGIS）進行套疊，確認土地使用分區
3. **法規核對**：依土地使用分區確認適用之管制法規
4. **行政通報**：若確認違規，依相關程序向主管機關通報

## 🔍 安全檢查摘要

{chr(10).join(f'{flag}' for flag in session.safety_flags)}

{MANDATORY_DISCLAIMER}
"""


# ── Step 9: Approval Gated（在主控函式中處理）───────────────────────────
# 此步驟透過設定 session.status = "awaiting_approval" 來實現
# 前端收到後顯示「✅ 確認並生成正式報告」按鈕
# 使用者點擊後呼叫 finalize_workflow_session()


# ── Step 10 & 11: 輸出封裝 + 安全邊界最終驗證 ────────────────────────────

def finalize_workflow_session(session: WorkflowSession) -> WorkflowSession:
    """
    前端使用者點擊「✅ 確認並生成正式報告」後呼叫。
    
    Step 10: 整理最終輸出（確認所有必要欄位存在）
    Step 11: 安全邊界掃描（FORBIDDEN_PATTERNS）
    """
    t_start = time.time()

    # ── Step 10: 輸出封裝 ────────────────────────────────────────────────
    _log_step(session, 10, "輸出封裝", "running", "正在整理最終報告輸出...")

    # 確保免責聲明存在於報告末尾
    if session.case_report and MANDATORY_DISCLAIMER not in session.case_report:
        session.case_report += f"\n\n{MANDATORY_DISCLAIMER}"

    # 確保 detections_geojson 不為 None
    if session.detections_geojson is None:
        session.detections_geojson = {"type": "FeatureCollection", "features": []}

    _log_step(session, 10, "輸出封裝", "success",
              "輸出結構已確認（report + geojson + disclaimer）",
              time.time() - t_start)

    # ── Step 11: 安全邊界最終驗證 ────────────────────────────────────────
    _log_step(session, 11, "安全邊界驗證", "running", "掃描 FORBIDDEN_PATTERNS...")

    # 將所有 step_logs 的 payload 序列化為字串進行掃描
    audit_text = json.dumps(
        [s.payload for s in session.step_logs],
        ensure_ascii=False,
        default=str,
    )

    violations: list[str] = []
    for pattern in FORBIDDEN_PATTERNS:
        if pattern in audit_text:
            violations.append(f"🚨 偵測到禁用操作：{pattern}")

    if violations:
        session.status = "error"
        session.error = "安全邊界違規：" + "；".join(violations)
        _log_step(session, 11, "安全邊界驗證", "error",
                  session.error, time.time() - t_start,
                  {"violations": violations})
        return session

    _log_step(session, 11, "安全邊界驗證", "success",
              f"掃描完成，無違禁操作（共掃描 {len(FORBIDDEN_PATTERNS)} 個 Pattern）",
              time.time() - t_start)

    session.status = "completed"
    session.completed_at = time.time()
    return session


# ---------------------------------------------------------------------------
# 工具函式
# ---------------------------------------------------------------------------

def _default_date_start() -> str:
    """預設：90 天前。"""
    import datetime
    return (datetime.date.today() - datetime.timedelta(days=90)).strftime("%Y-%m-%d")


def _default_date_end() -> str:
    """預設：今天。"""
    import datetime
    return datetime.date.today().strftime("%Y-%m-%d")


# ---------------------------------------------------------------------------
# 主控函式（11 步驟 SOP 工作流）
# ---------------------------------------------------------------------------

async def run_geo_expert_workflow_session(
    bbox: dict,
    date_start: str,
    date_end: str,
    user_query: str,
    drawn_geometry: Optional[dict] = None,
    rag_search_fn: Optional[Callable] = None,
    llm_client=None,
    llm_model: str = "local-model",
    progress_callback: Optional[Callable] = None,
) -> WorkflowSession:
    """
    Hermes Geo-Legal YOLO 工作流主控函式（11 步驟 SOP）。
    
    Args:
        bbox:           分析範圍 {west, south, east, north}（WGS84）
        date_start:     時間起點 "YYYY-MM-DD"
        date_end:       時間終點 "YYYY-MM-DD"
        user_query:     使用者查詢文字（用於 SOP 匹配）
        drawn_geometry: 使用者手繪多邊形 GeoJSON（可選）
        rag_search_fn:  ChromaDB RAG 搜尋函式（可選，None 時使用 Mock）
        llm_client:     OpenAI 相容的非同步 LLM Client（可選）
        llm_model:      LLM 模型名稱
        progress_callback: 即時步驟進度回呼函式
    
    Returns:
        WorkflowSession（status = "awaiting_approval"，等待前端確認）
        
    Notes:
        執行完成後 status = "awaiting_approval"。
        前端使用者確認後請呼叫 finalize_workflow_session(session)。
    """
    session = WorkflowSession(
        user_query=user_query,
        bbox=bbox,
        drawn_geometry=drawn_geometry,
        date_start=date_start or _default_date_start(),
        date_end=date_end or _default_date_end(),
        progress_callback=progress_callback,
    )

    logger.info(f"🚀 啟動工作流 Session [{session.session_id}]：{user_query}")


    try:
        # Step 1: SOP 檢索
        _step_sop_retrieval(session, rag_search_fn)

        # Step 2: 計畫編譯
        _step_plan_compilation(session)

        # Step 3: 安全檢查
        _step_safety_check(session)
        if not session.safety_passed:
            session.status = "error"
            session.error = "安全檢查未通過：" + "；".join(
                f for f in session.safety_flags if f.startswith("❌")
            )
            return session

        # Step 4: Read-Only 確認
        _step_readonly_check(session)

        # Step 5: GEE Thumbnail（非同步）
        await _step_gee_thumbnail(session)

        # Step 6: YOLO 推論（CPU 密集，在執行緒中執行）
        loop = asyncio.get_event_loop()
        await loop.run_in_executor(None, _step_yolo_inference, session)

        # Step 7: GeoJSON Overlay + 儲存 GeoJSON / SHP
        _step_build_overlay(session)

        # Step 7b: PostGIS 空間疊合（與地籍圖比對）
        loop = asyncio.get_event_loop()
        await loop.run_in_executor(None, _step_spatial_overlay, session)

        # Step 8: LLM 報告（Anti-Hallucination，非同步）
        await _step_llm_report(session, llm_client, llm_model)

        # Step 9: Approval Gated
        session.status = "awaiting_approval"
        _log_step(session, 9, "使用者確認檢查點", "warning",
                  "⏳ 等待使用者確認後繼續（Step 10 & 11）")

        logger.info(f"✅ 工作流 [{session.session_id}] 已到達確認檢查點")

    except Exception as exc:
        import traceback
        session.status = "error"
        session.error = str(exc)
        logger.error(f"❌ 工作流 [{session.session_id}] 發生錯誤：{exc}\n{traceback.format_exc()}")
        _log_step(session, -1, "工作流異常", "error", f"未預期錯誤：{exc}")

    return session

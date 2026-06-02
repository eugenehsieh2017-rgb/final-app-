"""
analysis/spatial_llm_controller.py
=====================================
模組三：空間疊合與 LLM 報告生成

職責：
  1. 讀取 yolo26_detector 的 GeoJSON 輸出，與 PostGIS cadastral_parcels 進行空間疊合。
  2. 過濾出落在非合法地目（農業區、保育區等）的多邊形，統計違規數量與面積。
  3. 將 geopandas 計算出的「確切數值」餵給 LLM，讓 LLM 基於事實數據生成報告。

Anti-Hallucination 設計原則：
  - LLM 的 Prompt 中只包含由 geopandas / PostGIS 計算出的確切數字
  - 明確禁止 LLM 自行推斷或捏造座標、面積或違規數量
  - 所有座標皆來自 YOLO 輸出 + 地籍疊合，非 LLM 生成

疊合策略（雙重備援）：
  Primary  : PostGIS ST_Intersects()（精確、索引加速）
  Fallback : geopandas overlay()（本地端，不需 DB 連線）
"""

from __future__ import annotations

import json
import logging
import os
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

_PROJECT_ROOT = Path(__file__).resolve().parent.parent

# 不合法地目（zone_type）定義
# 這些地目上的建築物屬違規，需進一步查處
ILLEGAL_ZONE_TYPES = {
    "農業區",
    "農業用地",
    "農地",
    "保育區",
    "保護區",
    "山坡地保育區",
    "特定農業區",
    "一般農業區",
    "水利用地",
    "生態保護區",
    "國家公園",
    # 非都市土地
    "農牧用地",
    "林業用地",
    "養殖用地",
    "水利用地",
}

# LLM 的 Anti-Hallucination Prompt 模板
_REPORT_PROMPT_TEMPLATE = """[系統角色]
你是台灣違章建築查緝法律顧問 AI「Hermes」。

[⚠️ 最高優先：嚴格限制]
你的分析必須且只能基於以下由「YOLO 影像辨識 + PostGIS 空間疊合」產生的確切數據。
絕對不得自行推測、捏造任何數值、座標或地點。
若某數值不在下方提供，請直接說明「資料不足，無法判斷」。

═══════════════════════════════════════════════
📍 分析範圍
───────────────────────────────────────────────
框選 BBox：W={west:.5f}°, S={south:.5f}°, E={east:.5f}°, N={north:.5f}°
影像日期：{date_start} ~ {date_end}
使用模型：{model_name}

📊 YOLO 辨識結果（經地理座標轉換）
───────────────────────────────────────────────
偵測到目標總數：{total_detections} 個

📌 PostGIS 空間疊合結果（與地籍圖 cadastral_parcels 比對）
───────────────────────────────────────────────
落在不合法地目上的目標數量：{illegal_count} 個
落在合法地目上的目標數量：{legal_count} 個
無法匹配地籍的目標數量：{unmatched_count} 個

違規詳細清單：
{violation_table}

{cadaster_summary}
═══════════════════════════════════════════════

[任務] 請基於以上確切數據，依據台灣相關法規撰寫結構化的查處報告，包含：

# 🛰️ Hermes 智慧盤查案件報告

> ⚠️ **法律免責聲明**：本報告所有偵測區塊均為 preliminary visual indicators（初步視覺指標），
> 基於衛星影像自動辨識產生，**不具備正式法律效力**，需進一步人工實地查證。

## 一、案件摘要
（基於上方確切數據撰寫，不得虛構）

## 二、違規事由與法規依據
（依違規地目類型引用具體法條：國土計畫法、農業發展條例、區域計畫法等）

## 三、建議處置方式
（具體可執行的行政程序，包含裁罰建議）

## 四、後續監測計畫
（建議的衛星影像定期監測方案）

## 五、法律免責聲明
（完整版）

請使用繁體中文，語氣專業客觀。"""


# ---------------------------------------------------------------------------
# 主要函式：PostGIS 空間疊合
# ---------------------------------------------------------------------------

def overlay_with_cadastral_postgis(
    geojson_path: str,
    illegal_zone_types: Optional[List[str]] = None,
    limit: int = 500,
) -> Dict[str, Any]:
    """
    使用 PostGIS ST_Intersects() 將 YOLO 輸出的 GeoJSON 與 cadastral_parcels 疊合。

    Parameters
    ----------
    geojson_path     : str          YOLO 輸出的 GeoJSON 路徑
    illegal_zone_types : list[str]  非法地目清單（None = 使用預設 ILLEGAL_ZONE_TYPES）
    limit            : int          PostGIS 查詢結果上限

    Returns
    -------
    dict
        {
            "status"         : "success" | "error",
            "method"         : "postgis" | "geopandas" | "none",
            "total"          : int,       # YOLO 偵測總數
            "illegal_count"  : int,       # 落在違法地目的數量
            "legal_count"    : int,
            "unmatched_count": int,
            "violations"     : list[dict],  # 詳細違規列表
            "error"          : str | None,
        }
    """
    illegal_zones = set(illegal_zone_types) if illegal_zone_types else ILLEGAL_ZONE_TYPES

    # 讀取 GeoJSON
    try:
        with open(geojson_path, "r", encoding="utf-8") as f:
            geojson_obj = json.load(f)
        features = geojson_obj.get("features", [])
    except Exception as exc:
        return {"status": "error", "method": "none", "error": f"無法讀取 GeoJSON：{exc}",
                "total": 0, "illegal_count": 0, "legal_count": 0, "unmatched_count": 0, "violations": []}

    if not features:
        return {"status": "success", "method": "none", "error": None,
                "total": 0, "illegal_count": 0, "legal_count": 0, "unmatched_count": 0, "violations": []}

    # 嘗試 PostGIS
    try:
        result = _overlay_postgis(features, illegal_zones, limit)
        if result["status"] == "success":
            return result
    except Exception as exc:
        logger.warning("PostGIS 疊合失敗，切換到 geopandas fallback：%s", exc)

    # Fallback：geopandas 本地端
    try:
        result = _overlay_geopandas(features, illegal_zones)
        return result
    except Exception as exc:
        logger.error("geopandas 疊合也失敗：%s", exc)
        return {
            "status": "error",
            "method": "none",
            "error": f"PostGIS 和 geopandas 均失敗：{exc}",
            "total": len(features),
            "illegal_count": 0,
            "legal_count": 0,
            "unmatched_count": len(features),
            "violations": [],
        }


def _overlay_postgis(
    features: List[dict],
    illegal_zones: set,
    limit: int,
) -> Dict[str, Any]:
    """PostGIS 版空間疊合。"""
    from sqlalchemy import create_engine, text
    import os

    host     = os.getenv("DB_HOST_OVERRIDE", os.getenv("POSTGRES_HOST", "localhost"))
    user     = os.getenv("POSTGRES_USER", "geouser")
    password = os.getenv("POSTGRES_PASSWORD", "geopassword")
    port     = os.getenv("POSTGRES_PORT", "5433")
    db       = os.getenv("POSTGRES_DB", "geodb")
    url      = f"postgresql+psycopg2://{user}:{password}@{host}:{port}/{db}"

    engine = create_engine(url)

    violations, legal, unmatched = [], [], []

    try:
        with engine.connect() as conn:
            for i, feat in enumerate(features):
                geom_json = json.dumps(feat["geometry"])
                props     = feat.get("properties", {})

                query = text("""
                    SELECT parcel_id, zone_type,
                           ST_Area(ST_Transform(
                               ST_Intersection(geom, ST_SetSRID(ST_GeomFromGeoJSON(:geojson), 4326)),
                               3826
                           )) AS overlap_m2
                    FROM cadastral_parcels
                    WHERE ST_Intersects(geom, ST_SetSRID(ST_GeomFromGeoJSON(:geojson), 4326))
                    ORDER BY overlap_m2 DESC
                    LIMIT :limit
                """)

                rows = conn.execute(query, {
                    "geojson": geom_json,
                    "limit": limit,
                }).mappings().fetchall()

                if not rows:
                    unmatched.append({
                        "detection_id": props.get("detection_id", i + 1),
                        "class_name"  : props.get("class_name", "unknown"),
                        "confidence"  : props.get("confidence", 0),
                        "parcel_id"   : None,
                        "zone_type"   : "未知（無地籍匹配）",
                        "overlap_m2"  : 0,
                        "is_illegal"  : False,
                    })
                    continue

                for row in rows:
                    zone = row["zone_type"] or "未知"
                    entry = {
                        "detection_id": props.get("detection_id", i + 1),
                        "class_name"  : props.get("class_name", "unknown"),
                        "confidence"  : props.get("confidence", 0),
                        "parcel_id"   : row["parcel_id"],
                        "zone_type"   : zone,
                        "overlap_m2"  : round(row["overlap_m2"] or 0, 2),
                        "is_illegal"  : _is_illegal_zone(zone, illegal_zones),
                    }
                    if entry["is_illegal"]:
                        violations.append(entry)
                    else:
                        legal.append(entry)
                    break  # 只取最大交集的第一筆

    finally:
        engine.dispose()

    return {
        "status"         : "success",
        "method"         : "postgis",
        "error"          : None,
        "total"          : len(features),
        "illegal_count"  : len(violations),
        "legal_count"    : len(legal),
        "unmatched_count": len(unmatched),
        "violations"     : violations,
        "legal"          : legal,
        "unmatched"      : unmatched,
    }


def _overlay_geopandas(
    features: List[dict],
    illegal_zones: set,
) -> Dict[str, Any]:
    """
    geopandas 版空間疊合（Fallback，不需 PostGIS）。
    使用 dummy_parcels.geojson 或從 PostGIS dump 的備份。
    """
    import geopandas as gpd
    from shapely.geometry import shape

    # 嘗試找地籍圖資料（優先 PostGIS dump 轉換，否則用 dummy）
    cadastral_path = _find_cadastral_file()
    if cadastral_path is None:
        logger.warning("找不到地籍圖資料，無法進行 geopandas 疊合，回傳未匹配結果")
        return {
            "status"         : "success",
            "method"         : "geopandas_no_cadastral",
            "error"          : "找不到地籍圖資料（cadastral_parcels.geojson / .shp）",
            "total"          : len(features),
            "illegal_count"  : 0,
            "legal_count"    : 0,
            "unmatched_count": len(features),
            "violations"     : [],
            "unmatched"      : [{"detection_id": i+1, "zone_type": "未知（無地籍資料）"}
                                 for i in range(len(features))],
        }

    cadastral_gdf = gpd.read_file(cadastral_path).to_crs("EPSG:4326")

    violations, legal, unmatched = [], [], []

    for i, feat in enumerate(features):
        props = feat.get("properties", {})
        try:
            geom = shape(feat["geometry"])
        except Exception:
            unmatched.append({"detection_id": i+1})
            continue

        # 找交集地籍
        matches = cadastral_gdf[cadastral_gdf.intersects(geom)]

        if matches.empty:
            unmatched.append({
                "detection_id": props.get("detection_id", i+1),
                "class_name"  : props.get("class_name", "unknown"),
                "confidence"  : props.get("confidence", 0),
                "zone_type"   : "未知（無地籍匹配）",
                "is_illegal"  : False,
            })
            continue

        # 取面積最大的交集
        best = None
        best_area = -1
        for _, row in matches.iterrows():
            try:
                overlap = geom.intersection(row.geometry).area
                if overlap > best_area:
                    best_area = overlap
                    best = row
            except Exception:
                continue

        if best is None:
            unmatched.append({"detection_id": i+1})
            continue

        zone = str(best.get("zone_type", "")).strip() or "未知"
        entry = {
            "detection_id": props.get("detection_id", i+1),
            "class_name"  : props.get("class_name", "unknown"),
            "confidence"  : props.get("confidence", 0),
            "parcel_id"   : str(best.get("parcel_id", "N/A")),
            "zone_type"   : zone,
            "overlap_m2"  : round(best_area * 111320 ** 2, 2),  # 近似轉 m²
            "is_illegal"  : _is_illegal_zone(zone, illegal_zones),
        }
        if entry["is_illegal"]:
            violations.append(entry)
        else:
            legal.append(entry)

    return {
        "status"         : "success",
        "method"         : "geopandas",
        "error"          : None,
        "total"          : len(features),
        "illegal_count"  : len(violations),
        "legal_count"    : len(legal),
        "unmatched_count": len(unmatched),
        "violations"     : violations,
        "legal"          : legal,
        "unmatched"      : unmatched,
    }


def _is_illegal_zone(zone_type: str, illegal_zones: set) -> bool:
    """模糊匹配：地目字串包含任何違法關鍵字。"""
    zone_clean = zone_type.strip()
    if zone_clean in illegal_zones:
        return True
    for kw in illegal_zones:
        if kw in zone_clean:
            return True
    return False


def _find_cadastral_file() -> Optional[str]:
    """嘗試找到本機地籍圖資料檔案（GeoJSON 或 SHP）。"""
    candidates = [
        _PROJECT_ROOT / "data" / "cadastral_parcels.geojson",
        _PROJECT_ROOT / "data" / "cadastral_parcels.shp",
        _PROJECT_ROOT / "data" / "dummy_parcels.geojson",
    ]
    for p in candidates:
        if p.exists():
            logger.info("找到地籍圖資料：%s", p)
            return str(p)
    return None


# ---------------------------------------------------------------------------
# LLM 報告生成
# ---------------------------------------------------------------------------

def generate_llm_report(
    overlay_result: Dict[str, Any],
    bbox: Dict[str, float],
    date_start: str,
    date_end: str,
    model_name: str,
    llm_client=None,
    rag_regulation_text: str = "",
    user_query: str = "",
) -> str:
    """
    基於 PostGIS 疊合結果，呼叫 LLM 生成 Anti-Hallucination 查處報告。

    Parameters
    ----------
    overlay_result    : dict     overlay_with_cadastral_postgis() 的回傳值
    bbox              : dict     {"west","south","east","north"}
    date_start/end    : str      "YYYY-MM-DD"
    model_name        : str      使用的 YOLO 模型名稱
    llm_client        : openai.OpenAI | None  LLM 客戶端（None 時使用 Fallback 模板）
    rag_regulation_text : str    從 ChromaDB 搜尋到的相關法規條文
    user_query        : str      使用者原始查詢描述

    Returns
    -------
    str  Markdown 格式報告
    """
    violations = overlay_result.get("violations", [])

    # ── 建立違規清單文字 ────────────────────────────────────────────────────
    if violations:
        vio_lines = []
        for v in violations:
            vio_lines.append(
                f"  - 目標 #{v.get('detection_id','?')} "
                f"[{v.get('class_name','?')} 信心度:{v.get('confidence',0):.0%}] "
                f"→ 地號:{v.get('parcel_id','N/A')} "
                f"地目:{v.get('zone_type','?')} "
                f"交集面積:{v.get('overlap_m2',0):.1f} m²"
            )
        violation_table = "\n".join(vio_lines)
    else:
        violation_table = "  （無違規目標）"

    # ── 地籍資訊摘要 ────────────────────────────────────────────────────────
    method = overlay_result.get("method", "none")
    method_label = {
        "postgis"             : "PostGIS ST_Intersects（精確）",
        "geopandas"           : "geopandas overlay（本地端）",
        "geopandas_no_cadastral": "無地籍資料（未疊合）",
        "none"                : "未執行疊合",
    }.get(method, method)

    cadaster_summary = f"疊合方法：{method_label}"
    if rag_regulation_text:
        cadaster_summary += f"\n\n參考法規（RAG 檢索）：\n{rag_regulation_text[:800]}"

    # ── 填充 Prompt ──────────────────────────────────────────────────────────
    prompt = _REPORT_PROMPT_TEMPLATE.format(
        west=bbox.get("west", 0),
        south=bbox.get("south", 0),
        east=bbox.get("east", 0),
        north=bbox.get("north", 0),
        date_start=date_start,
        date_end=date_end,
        model_name=model_name,
        total_detections=overlay_result.get("total", 0),
        illegal_count=overlay_result.get("illegal_count", 0),
        legal_count=overlay_result.get("legal_count", 0),
        unmatched_count=overlay_result.get("unmatched_count", 0),
        violation_table=violation_table,
        cadaster_summary=cadaster_summary,
    )

    # ── 呼叫 LLM ────────────────────────────────────────────────────────────
    if llm_client is not None:
        try:
            return _call_llm(llm_client, prompt)
        except Exception as exc:
            logger.warning("LLM 呼叫失敗（%s），使用 Fallback 模板報告", exc)

    # Fallback：直接使用模板生成靜態報告
    return _fallback_report(overlay_result, bbox, date_start, date_end, model_name, violations)


def _call_llm(llm_client, prompt: str) -> str:
    """呼叫 LLM API（支援 OpenAI 相容介面）。"""
    response = llm_client.chat.completions.create(
        model=llm_client.model if hasattr(llm_client, "model") else "local-model",
        messages=[
            {"role": "system", "content": "你是 Hermes 違章建築查緝法律顧問 AI，請以繁體中文、Markdown 格式回應。"},
            {"role": "user",   "content": prompt},
        ],
        temperature=0.2,   # 低溫度 = 保守輸出，減少幻覺
        max_tokens=2000,
    )
    return response.choices[0].message.content


def _fallback_report(
    overlay_result: Dict[str, Any],
    bbox: Dict[str, float],
    date_start: str,
    date_end: str,
    model_name: str,
    violations: List[dict],
) -> str:
    """LLM 不可用時，使用確切數據生成結構化靜態報告。"""
    total    = overlay_result.get("total", 0)
    illegal  = overlay_result.get("illegal_count", 0)
    legal    = overlay_result.get("legal_count", 0)
    unmatched= overlay_result.get("unmatched_count", 0)
    method   = overlay_result.get("method", "none")

    vio_md = ""
    if violations:
        rows = []
        for v in violations:
            rows.append(
                f"| #{v.get('detection_id','?')} "
                f"| {v.get('class_name','?')} "
                f"| {v.get('confidence',0):.0%} "
                f"| {v.get('parcel_id','N/A')} "
                f"| {v.get('zone_type','?')} "
                f"| {v.get('overlap_m2',0):.1f} m² |"
            )
        vio_md = (
            "\n| 目標 # | 類別 | 信心度 | 地號 | 地目 | 交集面積 |\n"
            "|--------|------|--------|------|------|----------|\n"
            + "\n".join(rows)
        )

    report_time = time.strftime("%Y-%m-%d %H:%M:%S")

    return f"""# 🛰️ Hermes 智慧盤查案件報告

> ⚠️ **法律免責聲明**：本報告所有偵測區塊均為 preliminary visual indicators（初步視覺指標），
> 基於衛星影像自動辨識產生，**不具備正式法律效力**，需進一步人工實地查證。

---

## 一、案件摘要

- **分析時間**：{report_time}
- **分析範圍**：W={bbox.get('west',0):.5f}°, S={bbox.get('south',0):.5f}°, E={bbox.get('east',0):.5f}°, N={bbox.get('north',0):.5f}°
- **影像時段**：{date_start} ~ {date_end}
- **使用模型**：{model_name}
- **疊合方法**：{method}

## 二、偵測與疊合統計（確切數據）

| 項目 | 數量 |
|------|------|
| YOLO 偵測目標總數 | **{total}** 個 |
| 落在違法地目上 | **{illegal}** 個 ⚠️ |
| 落在合法地目上 | **{legal}** 個 ✅ |
| 無法匹配地籍 | **{unmatched}** 個 |

## 三、違規詳細清單
{vio_md if vio_md else "本次分析未發現落在違法地目上的目標。"}

## 四、相關法規（參考）

- **農業發展條例**第 8 條：農業用地應供農業使用，違者處六萬至三十萬元罰鍰。
- **國土計畫法**第 32 條：違反國土計畫使用管制規定，處六萬至三十萬元罰鍰。
- **區域計畫法**第 21 條：違反區域計畫使用管制，處六萬至三十萬元罰鍰，並限期恢復原狀。
- **建築法**第 86 條：未經申請而建築者，處建築物造價十分之一罰鍰，並限期拆除。

## 五、建議處置方式

1. **立即行動**：針對上述 {illegal} 個落在違法地目的偵測目標，請地政及建管單位派員至現場實地勘查。
2. **蒐證程序**：現場拍照記錄、確認建物是否有合法建築執照。
3. **裁罰依據**：若查證屬實，依農業發展條例及區域計畫法相關條文裁罰。
4. **列管追蹤**：將本次偵測點位納入定期衛星影像變異監測。

## 六、法律免責聲明

本系統所有偵測區塊均為 **preliminary visual indicators（初步視覺指標）**，
基於衛星影像自動辨識產生，**不具備正式法律效力**，
不代表任何行政機關之調查認定或司法裁決。

所有偵測結果**需進一步人工實地查證**，方可作為執法、行政或司法程序之依據。

*Hermes Geo-Legal YOLO Platform — AI 輔助初步視覺辨識系統 v2.0*
"""


# ---------------------------------------------------------------------------
# 一體化入口函式（供 workflow_engine 呼叫）
# ---------------------------------------------------------------------------

def run_spatial_analysis(
    geojson_path: str,
    bbox: Dict[str, float],
    date_start: str,
    date_end: str,
    model_name: str,
    llm_client=None,
    rag_regulation_text: str = "",
    user_query: str = "",
    illegal_zone_types: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """
    一體化入口：PostGIS 疊合 + LLM 報告生成。

    Parameters
    ----------
    geojson_path      : str   yolo26_detector 輸出的 GeoJSON 路徑
    bbox              : dict  {"west","south","east","north"}
    date_start/end    : str   "YYYY-MM-DD"
    model_name        : str   YOLO 模型名稱
    llm_client        : LLM 客戶端（None = 使用 Fallback 報告）
    rag_regulation_text : str  RAG 法規條文
    user_query        : str   使用者查詢
    illegal_zone_types : list 自訂違法地目清單（None = 使用預設）

    Returns
    -------
    dict
        {
            "status"         : "success" | "error",
            "overlay"        : dict,     # 疊合結果
            "report_md"      : str,      # Markdown 報告
            "geojson_path"   : str,
            "illegal_count"  : int,
            "total_detections": int,
            "error"          : str | None,
        }
    """
    t0 = time.time()
    logger.info("run_spatial_analysis | geojson=%s | bbox=%s", geojson_path, bbox)

    # Step 1：空間疊合
    overlay = overlay_with_cadastral_postgis(
        geojson_path=geojson_path,
        illegal_zone_types=illegal_zone_types,
    )

    # Step 2：LLM 報告
    report_md = generate_llm_report(
        overlay_result=overlay,
        bbox=bbox,
        date_start=date_start,
        date_end=date_end,
        model_name=model_name,
        llm_client=llm_client,
        rag_regulation_text=rag_regulation_text,
        user_query=user_query,
    )

    elapsed = time.time() - t0
    logger.info(
        "run_spatial_analysis 完成 | 疊合方法=%s | 違規=%d/%d | elapsed=%.2fs",
        overlay.get("method"),
        overlay.get("illegal_count", 0),
        overlay.get("total", 0),
        elapsed,
    )

    return {
        "status"          : overlay.get("status", "error"),
        "overlay"         : overlay,
        "report_md"       : report_md,
        "geojson_path"    : geojson_path,
        "illegal_count"   : overlay.get("illegal_count", 0),
        "total_detections": overlay.get("total", 0),
        "overlay_method"  : overlay.get("method", "none"),
        "elapsed_sec"     : round(elapsed, 2),
        "error"           : overlay.get("error"),
    }


# ---------------------------------------------------------------------------
# CLI 快速測試
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import argparse
    import sys

    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

    parser = argparse.ArgumentParser(description="spatial_llm_controller CLI 測試")
    parser.add_argument("--geojson", default=None, help="YOLO GeoJSON 路徑")
    parser.add_argument("--west",    type=float, default=120.530)
    parser.add_argument("--south",   type=float, default=23.970)
    parser.add_argument("--east",    type=float, default=120.570)
    parser.add_argument("--north",   type=float, default=24.010)
    args = parser.parse_args()

    # 若無提供，使用最新分析結果
    geojson_path = args.geojson
    if not geojson_path:
        results_dir = _PROJECT_ROOT / "data" / "analysis_results"
        geojsons = sorted(results_dir.glob("yolo_detections_*.geojson"),
                          key=lambda p: p.stat().st_mtime, reverse=True)
        if geojsons:
            geojson_path = str(geojsons[0])
            print(f"自動選取最新 GeoJSON：{geojson_path}")
        else:
            print("❌ 找不到任何 yolo_detections_*.geojson，請先執行 yolo26_detector.py")
            sys.exit(1)

    bbox = {"west": args.west, "south": args.south, "east": args.east, "north": args.north}

    result = run_spatial_analysis(
        geojson_path=geojson_path,
        bbox=bbox,
        date_start="2025-08-01",
        date_end="2025-11-30",
        model_name="yolo11n",
    )

    print("\n" + "=" * 60)
    print("spatial_llm_controller — 結果")
    print("=" * 60)
    print(f"狀態：{result['status']}")
    print(f"疊合方法：{result['overlay_method']}")
    print(f"偵測總數：{result['total_detections']}")
    print(f"違規數量：{result['illegal_count']}")
    print(f"耗時：{result['elapsed_sec']} 秒")
    print()
    print("=== 報告預覽 (前 1000 字) ===")
    print(result["report_md"][:1000])
    print("...")

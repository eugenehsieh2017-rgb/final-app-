"""
analysis/yolo26_detector.py
============================
模組二：YOLO26 辨識與向量化推論

職責：
  1. 提供「可抽換 (Pluggable)」偵測器介面（BaseDetector）。
  2. 實作 Yolo26Detector，底層調用 YOLO11n（yolo11n.pt），
     未來換裝 YOLO26 權重時只需替換模型路徑。
  3. 將 YOLO 輸出的像素 BBox 轉換為 WGS84 地理座標（EPSG:4326）。
  4. 輸出標準格式：GeoJSON + Shapefile，存至 data/analysis_results/。

可抽換介面設計：
  - 繼承 BaseDetector，覆寫 detect() 方法即可替換任何後端模型。
  - 支援 YOLO11n / YOLO11s / YOLO26（未來）/ SAM2（選配）等任意模型。

輸入：(image_path: str, bbox: dict{"west","south","east","north"})
輸出：{
    "status"          : "success" | "error",
    "geojson_path"    : str,   # data/analysis_results/*.geojson
    "shp_path"        : str,   # data/analysis_results/*.shp
    "detections_count": int,
    "features"        : list,  # GeoJSON Feature list
    "model_used"      : str,
    "image_path"      : str,
    "bbox"            : dict,
    "error"           : str | None,
}
"""

from __future__ import annotations

import json
import logging
import os
import time
import uuid
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# 路徑設定
# ---------------------------------------------------------------------------
_PROJECT_ROOT = Path(__file__).resolve().parent.parent
_RESULTS_DIR  = _PROJECT_ROOT / "data" / "analysis_results"
_DEFAULT_MODEL = str(_PROJECT_ROOT / "yolo11n.pt")

# 預設違章建築相關 class 標籤（COCO 或自訓練標籤）
# COCO 預訓練模型中與建物相關的 class id：
#   0=person, 39=bottle, 60=dining table, 41=cup ...
# 若使用自訓練模型，請依 class_names 調整。
# 設為 None 表示偵測所有類別。
_DEFAULT_TARGET_CLASSES: Optional[List[int]] = None  # None = 偵測所有類別


# ---------------------------------------------------------------------------
# 抽象基礎偵測器（Pluggable Interface）
# ---------------------------------------------------------------------------

class BaseDetector(ABC):
    """
    可抽換偵測器的抽象介面。

    子類別必須實作：
      - detect(image_path, **kwargs) → List[DetectionResult]
      - model_name: str  屬性

    設計原則：
      - 輸入永遠是本機 image_path（str）+ 推論參數
      - 輸出永遠是 List[dict]，每個 dict 包含像素 BBox
        {"bbox_px": [x1, y1, x2, y2], "confidence": float, "class_id": int, "class_name": str}
      - 地理座標轉換由外層 Yolo26Orchestrator 統一處理，不由偵測器負責
    """

    @property
    @abstractmethod
    def model_name(self) -> str:
        """模型識別名稱，用於日誌與輸出檔名。"""
        ...

    @abstractmethod
    def detect(
        self,
        image_path: str,
        confidence_threshold: float = 0.25,
        iou_threshold: float = 0.45,
        target_classes: Optional[List[int]] = None,
        **kwargs,
    ) -> List[Dict[str, Any]]:
        """
        執行物件偵測。

        Parameters
        ----------
        image_path : str               本機影像路徑（PNG / JPG / TIFF）
        confidence_threshold : float   信心分數門檻（預設 0.25）
        iou_threshold : float          NMS IoU 門檻（預設 0.45）
        target_classes : list[int] | None  要偵測的 class id 白名單，None = 全部

        Returns
        -------
        list of dict, each:
            {
                "bbox_px"    : [x1, y1, x2, y2],  # 像素座標（左上、右下）
                "confidence" : float,
                "class_id"   : int,
                "class_name" : str,
            }
        """
        ...

    def is_available(self) -> bool:
        """檢查模型是否可用（可選覆寫）。預設回傳 True。"""
        return True


# ---------------------------------------------------------------------------
# YOLO11n / YOLO26 具體實作
# ---------------------------------------------------------------------------

class Yolo26Detector(BaseDetector):
    """
    YOLO 偵測器（目前底層使用 YOLO11n，介面設計為可抽換至 YOLO26）。

    命名說明：
      - 類別名稱保留 Yolo26Detector 以符合專案藍圖
      - 底層模型路徑可在初始化時指定，預設為 yolo11n.pt
      - 未來升級 YOLO26：只需 Yolo26Detector(model_path="yolo26s.pt")

    Usage:
        detector = Yolo26Detector()                      # 使用預設 yolo11n.pt
        detector = Yolo26Detector("path/to/yolo26s.pt")  # 升級至 YOLO26
        results  = detector.detect("image.png")
    """

    def __init__(
        self,
        model_path: str = _DEFAULT_MODEL,
        device: str = "cpu",   # "cpu" | "cuda" | "0" | "mps"
    ) -> None:
        """
        Parameters
        ----------
        model_path : str  模型權重路徑（.pt 檔）
        device     : str  推論裝置（預設 "cpu"）
        """
        self._model_path = model_path
        self._device     = device
        self._model      = None  # 懶載入（Lazy loading）

    @property
    def model_name(self) -> str:
        return Path(self._model_path).stem  # e.g. "yolo11n" or "yolo26s"

    def _load_model(self):
        """懶載入 YOLO 模型（首次呼叫時才載入，減少啟動時間）。"""
        if self._model is None:
            try:
                from ultralytics import YOLO  # type: ignore
            except ImportError:
                raise ImportError(
                    "ultralytics 未安裝，請執行: pip install ultralytics>=8.3.0"
                )

            if not os.path.exists(self._model_path):
                raise FileNotFoundError(
                    f"模型權重不存在：{self._model_path}\n"
                    f"請確認 yolo11n.pt 在專案根目錄，或指定正確路徑。"
                )

            logger.info("載入 YOLO 模型：%s (device=%s)", self._model_path, self._device)
            self._model = YOLO(self._model_path)
            logger.info("✅ 模型載入完成：%s", self.model_name)

        return self._model

    def is_available(self) -> bool:
        """確認模型權重存在且 ultralytics 已安裝。"""
        try:
            from ultralytics import YOLO  # noqa: F401  # type: ignore
            return os.path.exists(self._model_path)
        except ImportError:
            return False

    def detect(
        self,
        image_path: str,
        confidence_threshold: float = 0.25,
        iou_threshold: float = 0.45,
        target_classes: Optional[List[int]] = None,
        imgsz: int = 640,
        **kwargs,
    ) -> List[Dict[str, Any]]:
        """
        使用 YOLO 模型對影像進行推論。

        Parameters
        ----------
        image_path           : str    本機影像路徑
        confidence_threshold : float  信心分數門檻（預設 0.25）
        iou_threshold        : float  NMS IoU（預設 0.45）
        target_classes       : list   要偵測的 class id（None=全部）
        imgsz                : int    推論時輸入尺寸（預設 640）

        Returns
        -------
        list[dict]  包含 bbox_px、confidence、class_id、class_name
        """
        if not os.path.exists(image_path):
            raise FileNotFoundError(f"影像檔案不存在：{image_path}")

        model = self._load_model()

        logger.info(
            "YOLO 推論 | 影像：%s | conf=%.2f | iou=%.2f | classes=%s",
            Path(image_path).name,
            confidence_threshold,
            iou_threshold,
            target_classes if target_classes else "全部",
        )

        results = model.predict(
            source=image_path,
            conf=confidence_threshold,
            iou=iou_threshold,
            classes=target_classes,
            imgsz=imgsz,
            device=self._device,
            verbose=False,
            **kwargs,
        )

        detections: List[Dict[str, Any]] = []

        for result in results:
            if result.boxes is None:
                continue

            boxes     = result.boxes.xyxy.cpu().numpy()    # [N, 4] x1y1x2y2 像素
            confs     = result.boxes.conf.cpu().numpy()    # [N]
            class_ids = result.boxes.cls.cpu().numpy().astype(int)  # [N]
            names     = result.names                       # {id: name}

            for box, conf, cls_id in zip(boxes, confs, class_ids):
                detections.append({
                    "bbox_px"    : [float(box[0]), float(box[1]), float(box[2]), float(box[3])],
                    "confidence" : float(conf),
                    "class_id"   : int(cls_id),
                    "class_name" : names.get(int(cls_id), str(cls_id)),
                })

        logger.info("YOLO 偵測完成：找到 %d 個目標", len(detections))
        return detections


# ---------------------------------------------------------------------------
# Mock 偵測器（GEE 離線 / 單元測試用）
# ---------------------------------------------------------------------------

class MockDetector(BaseDetector):
    """
    Mock 偵測器：不需要模型權重，在測試或 GEE Mock 模式時使用。
    產生 3 個固定的假偵測結果（位於影像中央區域）。
    """

    @property
    def model_name(self) -> str:
        return "mock_detector"

    def detect(self, image_path: str, **kwargs) -> List[Dict[str, Any]]:
        logger.warning("⚠️ 使用 MockDetector，偵測結果為模擬資料")
        # 產生 3 個假 bbox（相對於 1024x1024 影像）
        return [
            {"bbox_px": [200, 200, 380, 350], "confidence": 0.85, "class_id": 0, "class_name": "building_mock"},
            {"bbox_px": [500, 400, 700, 600], "confidence": 0.73, "class_id": 0, "class_name": "building_mock"},
            {"bbox_px": [100, 600, 300, 800], "confidence": 0.61, "class_id": 0, "class_name": "building_mock"},
        ]


# ---------------------------------------------------------------------------
# 地理座標轉換工具
# ---------------------------------------------------------------------------

def pixel_bbox_to_geo_polygon(
    bbox_px: List[float],
    image_width: int,
    image_height: int,
    geo_bbox: Dict[str, float],
) -> Dict[str, Any]:
    """
    將像素 BBox [x1, y1, x2, y2] 轉換為 WGS84 地理座標 Polygon GeoJSON。

    轉換原理（線性插值）：
      geo_lon = west + (px_x / img_width)  * (east  - west)
      geo_lat = north - (px_y / img_height) * (north - south)
      注意：圖片 Y 軸由上到下，地理座標 lat 由北到南，需反轉。

    Parameters
    ----------
    bbox_px      : [x1, y1, x2, y2]  像素座標（左上 + 右下）
    image_width  : int                 影像寬度（px）
    image_height : int                 影像高度（px）
    geo_bbox     : dict                {"west","south","east","north"} WGS84

    Returns
    -------
    dict  GeoJSON Geometry（type=Polygon），座標為 [lon, lat]
    """
    x1, y1, x2, y2 = bbox_px

    west  = geo_bbox["west"]
    south = geo_bbox["south"]
    east  = geo_bbox["east"]
    north = geo_bbox["north"]

    lon_range = east  - west
    lat_range = north - south

    # 四個角點（順時針：左上 → 右上 → 右下 → 左下 → 閉合）
    def to_lon(px_x: float) -> float:
        return west + (px_x / image_width) * lon_range

    def to_lat(px_y: float) -> float:
        # Y 軸反轉：圖片頂部 = 北方
        return north - (px_y / image_height) * lat_range

    tl = [to_lon(x1), to_lat(y1)]  # 左上
    tr = [to_lon(x2), to_lat(y1)]  # 右上
    br = [to_lon(x2), to_lat(y2)]  # 右下
    bl = [to_lon(x1), to_lat(y2)]  # 左下

    return {
        "type": "Polygon",
        "coordinates": [[tl, tr, br, bl, tl]],  # 閉合環
    }


def get_image_dimensions(image_path: str) -> Tuple[int, int]:
    """
    取得影像的寬度與高度（px）。
    優先使用 PIL，降級使用 numpy。

    Returns (width, height)
    """
    try:
        from PIL import Image
        with Image.open(image_path) as img:
            return img.width, img.height
    except ImportError:
        pass

    try:
        img_arr = np.array(__import__("imageio").imread(image_path))
        h, w = img_arr.shape[:2]
        return w, h
    except Exception:
        pass

    # 最終降級：回傳 1024x1024（gee_tools 預設尺寸）
    logger.warning("無法讀取影像尺寸，使用預設值 1024x1024")
    return 1024, 1024


# ---------------------------------------------------------------------------
# 主要 Orchestrator
# ---------------------------------------------------------------------------

class Yolo26Orchestrator:
    """
    YOLO26 分析協調器：串接偵測 → 座標轉換 → GeoJSON/SHP 輸出。

    設計為無狀態函式包裝，方便 LLM Agent 作為 Tool 呼叫。
    """

    def __init__(
        self,
        detector: Optional[BaseDetector] = None,
        results_dir: str = str(_RESULTS_DIR),
    ) -> None:
        """
        Parameters
        ----------
        detector    : BaseDetector  偵測器實例（預設建立 Yolo26Detector）
        results_dir : str           輸出目錄
        """
        self._detector    = detector or Yolo26Detector()
        self._results_dir = Path(results_dir)
        self._results_dir.mkdir(parents=True, exist_ok=True)

    # ──────────────────────────────────────────────────────────────────────
    # 主要入口
    # ──────────────────────────────────────────────────────────────────────

    def run_detection(
        self,
        image_path: str,
        geo_bbox: Dict[str, float],
        confidence_threshold: float = 0.25,
        iou_threshold: float = 0.45,
        target_classes: Optional[List[int]] = _DEFAULT_TARGET_CLASSES,
        session_id: Optional[str] = None,
        export_shp: bool = True,
    ) -> Dict[str, Any]:
        """
        執行完整分析流程：YOLO 推論 → 地理座標轉換 → GeoJSON + SHP 輸出。

        Parameters
        ----------
        image_path           : str   本機影像路徑（gee_dynamic_fetcher 的輸出）
        geo_bbox             : dict  {"west","south","east","north"} WGS84
        confidence_threshold : float 信心分數門檻
        iou_threshold        : float NMS IoU 門檻
        target_classes       : list  目標 class id 白名單（None=全部）
        session_id           : str   唯一識別碼（用於輸出檔名，None=自動產生）
        export_shp           : bool  是否同時匯出 SHP（預設 True）

        Returns
        -------
        dict
            {
                "status"          : "success" | "error",
                "geojson_path"    : str,
                "shp_path"        : str | None,
                "detections_count": int,
                "features"        : list,    # GeoJSON Feature list
                "model_used"      : str,
                "image_path"      : str,
                "bbox"            : dict,
                "error"           : str | None,
            }
        """
        session_id = session_id or f"{int(time.time())}_{uuid.uuid4().hex[:6]}"

        logger.info(
            "Yolo26Orchestrator.run_detection | session=%s | model=%s | image=%s",
            session_id,
            self._detector.model_name,
            Path(image_path).name,
        )

        # ── Step 1：YOLO 推論 ────────────────────────────────────────────
        try:
            raw_detections = self._detector.detect(
                image_path=image_path,
                confidence_threshold=confidence_threshold,
                iou_threshold=iou_threshold,
                target_classes=target_classes,
            )
        except Exception as exc:
            logger.error("YOLO 推論失敗：%s", exc)
            return self._error_result(str(exc), image_path, geo_bbox)

        if not raw_detections:
            logger.info("YOLO 未偵測到任何目標")
            return self._empty_result(image_path, geo_bbox, session_id)

        # ── Step 2：取得影像尺寸 ─────────────────────────────────────────
        img_w, img_h = get_image_dimensions(image_path)
        logger.info("影像尺寸：%d × %d px", img_w, img_h)

        # ── Step 3：像素座標 → 地理座標 ────────────────────────────────
        features: List[Dict[str, Any]] = []

        for i, det in enumerate(raw_detections):
            geo_polygon = pixel_bbox_to_geo_polygon(
                bbox_px=det["bbox_px"],
                image_width=img_w,
                image_height=img_h,
                geo_bbox=geo_bbox,
            )

            feature = {
                "type": "Feature",
                "geometry": geo_polygon,
                "properties": {
                    "detection_id" : i + 1,
                    "session_id"   : session_id,
                    "model"        : self._detector.model_name,
                    "class_id"     : det["class_id"],
                    "class_name"   : det["class_name"],
                    "confidence"   : round(det["confidence"], 4),
                    "bbox_px_x1"   : det["bbox_px"][0],
                    "bbox_px_y1"   : det["bbox_px"][1],
                    "bbox_px_x2"   : det["bbox_px"][2],
                    "bbox_px_y2"   : det["bbox_px"][3],
                    "source_image" : str(image_path),
                    "geo_bbox_west"  : geo_bbox["west"],
                    "geo_bbox_south" : geo_bbox["south"],
                    "geo_bbox_east"  : geo_bbox["east"],
                    "geo_bbox_north" : geo_bbox["north"],
                },
            }
            features.append(feature)

        # ── Step 4：輸出 GeoJSON ─────────────────────────────────────────
        geojson_obj = {
            "type": "FeatureCollection",
            "features": features,
            "properties": {
                "session_id"   : session_id,
                "model"        : self._detector.model_name,
                "source_image" : str(image_path),
                "geo_bbox"     : geo_bbox,
                "created_at"   : time.strftime("%Y-%m-%dT%H:%M:%S+08:00"),
            },
        }

        geojson_filename = f"yolo_detections_{session_id}.geojson"
        geojson_path = self._results_dir / geojson_filename

        with open(geojson_path, "w", encoding="utf-8") as f:
            json.dump(geojson_obj, f, ensure_ascii=False, indent=2)

        logger.info("✅ GeoJSON 儲存：%s（%d 個 Feature）", geojson_path, len(features))

        # ── Step 5：輸出 SHP（選配）──────────────────────────────────────
        shp_path: Optional[str] = None
        if export_shp:
            shp_path = self._export_shapefile(geojson_obj, session_id)

        return {
            "status"          : "success",
            "geojson_path"    : str(geojson_path),
            "shp_path"        : shp_path,
            "detections_count": len(features),
            "features"        : features,
            "model_used"      : self._detector.model_name,
            "image_path"      : str(image_path),
            "bbox"            : geo_bbox,
            "error"           : None,
        }

    # ──────────────────────────────────────────────────────────────────────
    # SHP 匯出
    # ──────────────────────────────────────────────────────────────────────

    def _export_shapefile(
        self,
        geojson_obj: Dict[str, Any],
        session_id: str,
    ) -> Optional[str]:
        """
        將 GeoJSON FeatureCollection 匯出為 Shapefile (.shp)。

        輸出路徑：data/analysis_results/yolo_detections_{session_id}.shp
        （及同名的 .dbf / .shx / .prj 副檔名）

        Returns
        -------
        str | None  SHP 路徑（成功）或 None（失敗）
        """
        try:
            import geopandas as gpd
            from shapely.geometry import shape

            rows = []
            for feat in geojson_obj.get("features", []):
                geom = shape(feat["geometry"])
                props = feat.get("properties", {}).copy()
                props["geometry"] = geom
                rows.append(props)

            if not rows:
                logger.warning("無 Feature 可匯出為 SHP")
                return None

            gdf = gpd.GeoDataFrame(rows, geometry="geometry", crs="EPSG:4326")

            # 截斷過長欄位名稱（SHP dbf 欄位名最長 10 字元）
            rename_map = {
                "detection_id"   : "det_id",
                "session_id"     : "sess_id",
                "class_name"     : "cls_name",
                "confidence"     : "conf",
                "bbox_px_x1"     : "px_x1",
                "bbox_px_y1"     : "px_y1",
                "bbox_px_x2"     : "px_x2",
                "bbox_px_y2"     : "px_y2",
                "source_image"   : "src_img",
                "geo_bbox_west"  : "bb_west",
                "geo_bbox_south" : "bb_south",
                "geo_bbox_east"  : "bb_east",
                "geo_bbox_north" : "bb_north",
            }
            gdf = gdf.rename(columns=rename_map)

            shp_filename = f"yolo_detections_{session_id}.shp"
            shp_path = self._results_dir / shp_filename
            gdf.to_file(str(shp_path), driver="ESRI Shapefile", encoding="utf-8")

            logger.info("✅ SHP 儲存：%s", shp_path)
            return str(shp_path)

        except ImportError:
            logger.error("geopandas 未安裝，無法匯出 SHP：pip install geopandas")
            return None
        except Exception as exc:
            logger.error("SHP 匯出失敗：%s", exc)
            return None

    # ──────────────────────────────────────────────────────────────────────
    # 輔助方法
    # ──────────────────────────────────────────────────────────────────────

    @staticmethod
    def _error_result(
        error_msg: str,
        image_path: str,
        geo_bbox: Dict[str, float],
    ) -> Dict[str, Any]:
        return {
            "status"          : "error",
            "geojson_path"    : None,
            "shp_path"        : None,
            "detections_count": 0,
            "features"        : [],
            "model_used"      : "unknown",
            "image_path"      : str(image_path),
            "bbox"            : geo_bbox,
            "error"           : error_msg,
        }

    def _empty_result(
        self,
        image_path: str,
        geo_bbox: Dict[str, float],
        session_id: str,
    ) -> Dict[str, Any]:
        """YOLO 未偵測到目標時，仍輸出空的 GeoJSON，避免下游工具出錯。"""
        empty_geojson = {
            "type": "FeatureCollection",
            "features": [],
            "properties": {
                "session_id"   : session_id,
                "model"        : self._detector.model_name,
                "source_image" : str(image_path),
                "geo_bbox"     : geo_bbox,
                "created_at"   : time.strftime("%Y-%m-%dT%H:%M:%S+08:00"),
                "note"         : "YOLO 未偵測到任何目標",
            },
        }
        geojson_path = self._results_dir / f"yolo_detections_{session_id}.geojson"
        with open(geojson_path, "w", encoding="utf-8") as f:
            json.dump(empty_geojson, f, ensure_ascii=False, indent=2)

        return {
            "status"          : "success",
            "geojson_path"    : str(geojson_path),
            "shp_path"        : None,
            "detections_count": 0,
            "features"        : [],
            "model_used"      : self._detector.model_name,
            "image_path"      : str(image_path),
            "bbox"            : geo_bbox,
            "error"           : None,
        }


# ---------------------------------------------------------------------------
# 便捷函式（供 LLM Agent Tool 和 app.py 直接呼叫）
# ---------------------------------------------------------------------------

def yolo_detect_buildings(
    image_path: str,
    geo_bbox: Dict[str, float],
    model_path: str = _DEFAULT_MODEL,
    confidence_threshold: float = 0.25,
    iou_threshold: float = 0.45,
    target_classes: Optional[List[int]] = _DEFAULT_TARGET_CLASSES,
    export_shp: bool = True,
    use_mock: bool = False,
) -> Dict[str, Any]:
    """
    單一入口函式：執行 YOLO 建物偵測並輸出 GeoJSON + SHP。

    此函式設計為 LLM Agent 的 Tool 呼叫目標，也可被 app.py Tab5 直接 import。

    Parameters
    ----------
    image_path           : str   本機影像路徑（通常為 gee_dynamic_fetcher 的輸出）
    geo_bbox             : dict  {"west","south","east","north"}（WGS84）
    model_path           : str   YOLO 模型路徑（預設 yolo11n.pt，可換 yolo26s.pt）
    confidence_threshold : float 信心分數門檻（預設 0.25）
    iou_threshold        : float NMS IoU 門檻（預設 0.45）
    target_classes       : list  class id 白名單（None=全部）
    export_shp           : bool  是否同時輸出 SHP（預設 True）
    use_mock             : bool  強制使用 Mock 偵測器（測試用，預設 False）

    Returns
    -------
    dict  同 Yolo26Orchestrator.run_detection() 回傳格式
    """
    if use_mock:
        detector = MockDetector()
        logger.info("使用 MockDetector（use_mock=True）")
    else:
        detector = Yolo26Detector(model_path=model_path)

    orchestrator = Yolo26Orchestrator(detector=detector)

    return orchestrator.run_detection(
        image_path=image_path,
        geo_bbox=geo_bbox,
        confidence_threshold=confidence_threshold,
        iou_threshold=iou_threshold,
        target_classes=target_classes,
        export_shp=export_shp,
    )


# ---------------------------------------------------------------------------
# CLI 快速測試
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import argparse
    import sys

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s"
    )

    parser = argparse.ArgumentParser(description="YOLO26 Detector CLI 測試")
    parser.add_argument("--image",  default=None,          help="影像路徑")
    parser.add_argument("--model",  default=_DEFAULT_MODEL, help="模型路徑")
    parser.add_argument("--mock",   action="store_true",   help="使用 Mock 偵測器")
    parser.add_argument("--conf",   type=float, default=0.25, help="信心門檻")
    parser.add_argument("--no-shp", action="store_true",   help="不匯出 SHP")
    args = parser.parse_args()

    # 測試 bbox（彰化縣大村鄉）
    test_bbox = {
        "west":  120.530,
        "south":  23.970,
        "east":  120.570,
        "north":  24.010,
    }

    # 若沒提供影像，先嘗試從 eo_cache 找最新檔案
    test_image = args.image
    if not test_image:
        cache_dir = _PROJECT_ROOT / "data" / "eo_cache"
        if cache_dir.exists():
            pngs = sorted(cache_dir.glob("*.png"), key=lambda p: p.stat().st_mtime, reverse=True)
            if pngs:
                test_image = str(pngs[0])
                print(f"自動選取最新快取影像：{test_image}")

    if not test_image or not os.path.exists(test_image):
        print("⚠️  找不到測試影像，強制使用 MockDetector")
        args.mock = True
        # 建立一張空白測試影像
        try:
            from PIL import Image as PILImage
            dummy_path = str(_RESULTS_DIR / "test_dummy.png")
            _RESULTS_DIR.mkdir(parents=True, exist_ok=True)
            PILImage.new("RGB", (1024, 1024), color=(30, 30, 30)).save(dummy_path)
            test_image = dummy_path
            print(f"建立測試用空白影像：{dummy_path}")
        except ImportError:
            print("❌ 無法建立測試影像（PIL 未安裝），請提供 --image 參數")
            sys.exit(1)

    print("\n" + "=" * 60)
    print("yolo26_detector.py — CLI 測試")
    print("=" * 60)
    print(f"影像：{test_image}")
    print(f"模型：{args.model if not args.mock else 'MockDetector'}")
    print(f"BBox：{json.dumps(test_bbox)}")
    print()

    result = yolo_detect_buildings(
        image_path=test_image,
        geo_bbox=test_bbox,
        model_path=args.model,
        confidence_threshold=args.conf,
        export_shp=not args.no_shp,
        use_mock=args.mock,
    )

    print("\n結果：")
    for k, v in result.items():
        if k == "features":
            print(f"  features: [{len(v)} 個 Feature]")
        else:
            print(f"  {k}: {v}")

    if result["status"] == "success":
        print(f"\n✅ 成功！偵測到 {result['detections_count']} 個目標")
        print(f"   GeoJSON → {result['geojson_path']}")
        if result.get("shp_path"):
            print(f"   SHP     → {result['shp_path']}")
    else:
        print(f"\n❌ 失敗：{result['error']}")

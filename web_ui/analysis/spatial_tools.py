"""
analysis/spatial_tools.py
=========================
Phase 2.1 — Spatial Vector Analysis Engine

Responsibilities:
  1. Provide standalone PostGIS-backed vector analysis tools.
  2. Implement standard GIS operations: Buffer, Proximity, Overlay, and Dissolve.
  3. Ensure compatibility with LangChain Agents for automatic tool calling.
"""

import json
import logging
import os
from pathlib import Path
from typing import Any, Dict, List

from dotenv import load_dotenv
from sqlalchemy import create_engine, text

# ---------------------------------------------------------------------------
# Setup
# ---------------------------------------------------------------------------
PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger(__name__)

def _get_engine():
    """Return a SQLAlchemy engine connected to the spatial database."""
    host = os.getenv("DB_HOST_OVERRIDE", os.getenv("POSTGRES_HOST", "localhost"))
    user = os.getenv("POSTGRES_USER", "geouser")
    password = os.getenv("POSTGRES_PASSWORD", "geopassword")
    port = os.getenv("POSTGRES_PORT", "5433")
    db = os.getenv("POSTGRES_DB", "geodb")
    
    url = f"postgresql+psycopg2://{user}:{password}@{host}:{port}/{db}"
    return create_engine(url)

def _geojson_to_wkt(geojson_dict: Dict[str, Any]) -> str:
    """Helper: Convert GeoJSON Polygon dict to WKT Polygon string."""
    # Note: In a production environment, it's safer to let PostGIS parse the GeoJSON natively
    # using ST_GeomFromGeoJSON(json_string). We will use that approach in the SQL queries directly.
    return json.dumps(geojson_dict)

# ---------------------------------------------------------------------------
# 1. Buffer Analysis
# ---------------------------------------------------------------------------
def analyze_buffer(geojson_polygon: Dict[str, Any], distance_m: float) -> Dict[str, Any]:
    """
    GIS Tool: Buffer Analysis (緩衝區分析)
    
    針對輸入的幾何圖形 (GeoJSON)，建立指定距離的緩衝區。
    正值為向外擴張，負值為向內退縮 (Setback)。

    Parameters
    ----------
    geojson_polygon : dict
        The input geometry in GeoJSON format (SRID: 4326).
    distance_m : float
        Buffer distance in meters.

    Returns
    -------
    dict
        A dictionary containing the buffered GeoJSON (SRID 4326) and its new area in square meters.
    """
    engine = _get_engine()
    geom_json = json.dumps(geojson_polygon)
    
    query = text("""
        WITH input_geom AS (
            SELECT ST_SetSRID(ST_GeomFromGeoJSON(:geojson), 4326) AS geom_4326
        ),
        transformed_geom AS (
            SELECT ST_Transform(geom_4326, 3826) AS geom_3826 FROM input_geom
        ),
        buffered_geom AS (
            SELECT ST_Buffer(geom_3826, :distance_m) AS buf_geom_3826 FROM transformed_geom
        )
        SELECT 
            ST_Area(buf_geom_3826) AS buffer_area_m2,
            ST_AsGeoJSON(ST_Transform(buf_geom_3826, 4326))::json AS buffer_geojson
        FROM buffered_geom;
    """)
    
    try:
        with engine.connect() as conn:
            result = conn.execute(query, {
                "geojson": geom_json, 
                "distance_m": distance_m
            }).mappings().fetchone()
            
            if not result or not result["buffer_geojson"]:
                return {"error": "Buffer resulted in an empty geometry (e.g., negative buffer too large)."}
                
            return {
                "action": "Buffer Analysis",
                "distance_m": distance_m,
                "area_m2": round(result["buffer_area_m2"], 2),
                "geojson": result["buffer_geojson"]
            }
    except Exception as e:
        log.error("analyze_buffer failed: %s", e)
        return {"error": str(e)}

# ---------------------------------------------------------------------------
# 2. Proximity / Near Analysis
# ---------------------------------------------------------------------------
def analyze_proximity(geojson_polygon: Dict[str, Any], target_table: str, max_distance_m: float, limit_n: int = 10) -> Dict[str, Any]:
    """
    GIS Tool: Proximity / Near Analysis (鄰近性與路網分析)
    
    尋找距離輸入幾何最近的 N 個目標設施或地塊，具備空間範圍過濾與 KNN 排序。

    Parameters
    ----------
    geojson_polygon : dict
        The input geometry in GeoJSON format (SRID: 4326).
    target_table : str
        The PostGIS table to search against (e.g., 'cadastral_parcels').
    max_distance_m : float
        The maximum search radius in meters.
    limit_n : int
        Maximum number of results to return.

    Returns
    -------
    dict
        A dictionary containing the nearest features and their distances in meters.
    """
    engine = _get_engine()
    geom_json = json.dumps(geojson_polygon)
    
    # Using format for table name since parameterized table names are not supported by SQL parameters.
    # CAUTION: Ensure target_table is validated in production to prevent SQL injection.
    safe_tables = ["cadastral_parcels", "spatial_metadata"]  # Whitelist of tables
    if target_table not in safe_tables:
        return {"error": f"Invalid target_table. Must be one of {safe_tables}."}
    
    query = text(f"""
        WITH input_geom AS (
            SELECT ST_Transform(ST_SetSRID(ST_GeomFromGeoJSON(:geojson), 4326), 3826) AS geom_3826
        )
        SELECT 
            t.parcel_id,
            t.zone_type,
            ST_Distance(t.geom_3826, i.geom_3826) AS distance_m,
            ST_AsGeoJSON(ST_Transform(t.geom_3826, 4326))::json AS geojson
        FROM {target_table} t, input_geom i
        WHERE ST_DWithin(t.geom_3826, i.geom_3826, :max_distance_m)
        ORDER BY t.geom_3826 <-> i.geom_3826
        LIMIT :limit_n;
    """)
    
    try:
        with engine.connect() as conn:
            results = conn.execute(query, {
                "geojson": geom_json, 
                "max_distance_m": max_distance_m,
                "limit_n": limit_n
            }).mappings().fetchall()
            
            nearby_features = []
            for row in results:
                nearby_features.append({
                    "id": row.get("parcel_id", "unknown"),
                    "zone_type": row.get("zone_type", "unknown"),
                    "distance_m": round(row["distance_m"], 2),
                    "geojson": row["geojson"]
                })
                
            return {
                "action": "Proximity Analysis",
                "target_table": target_table,
                "max_distance_m": max_distance_m,
                "found_count": len(nearby_features),
                "features": nearby_features
            }
    except Exception as e:
        log.error("analyze_proximity failed: %s", e)
        return {"error": str(e)}

# ---------------------------------------------------------------------------
# 3. Overlay / Intersect Analysis
# ---------------------------------------------------------------------------
def calculate_overlay_intersection(target_table: str, geojson_polygon: Dict[str, Any] = None, geojson_file: str = None) -> Dict[str, Any]:
    """
    GIS Tool: Overlay / Intersect Analysis (多圖層疊合與交集運算)
    
    將輸入的地塊與目標圖層進行疊合，計算交集區域的面積與涵蓋比例 (%)。

    Parameters
    ----------
    target_table : str
        The PostGIS table to intersect with.
    geojson_polygon : dict, optional
        The input geometry in GeoJSON format (SRID: 4326).
    geojson_file : str, optional
        Path to a GeoJSON file containing the input geometry.


    Returns
    -------
    dict
        A dictionary containing intersection results, overlapped areas, and percentages.
    """
    engine = _get_engine()
    
    if geojson_file and os.path.exists(geojson_file):
        with open(geojson_file, 'r', encoding='utf-8') as f:
            data = json.load(f)
            # If FeatureCollection, try to use the first feature's geometry
            if data.get("type") == "FeatureCollection" and data.get("features"):
                geojson_polygon = data["features"][0]["geometry"]
            elif data.get("type") == "Feature":
                geojson_polygon = data["geometry"]
            else:
                geojson_polygon = data
                
    if not geojson_polygon:
        return {"error": "Must provide either geojson_polygon or a valid geojson_file."}

    geom_json = json.dumps(geojson_polygon)

    
    safe_tables = ["cadastral_parcels", "conservation_zones", "slopeland_conservation", "legal_buildings"] 
    if target_table not in safe_tables:
        return {"error": f"Invalid target_table. Must be one of {safe_tables}."}
        
    id_col = "t.parcel_id" if target_table == "cadastral_parcels" else "t.id AS parcel_id"

    query = text(f"""
        WITH input_geom AS (
            SELECT ST_Transform(ST_SetSRID(ST_GeomFromGeoJSON(:geojson), 4326), 3826) AS geom_3826
        ),
        input_area AS (
            SELECT ST_Area(geom_3826) AS total_area FROM input_geom
        ),
        intersections AS (
            SELECT 
                {id_col},
                t.zone_type,
                ST_Intersection(t.geom_3826, i.geom_3826) AS int_geom_3826
            FROM {target_table} t, input_geom i
            WHERE ST_Intersects(t.geom_3826, i.geom_3826)
        )
        SELECT 
            x.parcel_id,
            x.zone_type,
            ST_Area(x.int_geom_3826) AS intersect_area_m2,
            (ST_Area(x.int_geom_3826) / a.total_area) * 100 AS coverage_pct,
            ST_AsGeoJSON(ST_Transform(x.int_geom_3826, 4326))::json AS intersect_geojson
        FROM intersections x, input_area a
        WHERE ST_Area(x.int_geom_3826) > 0;
    """)
    
    try:
        with engine.connect() as conn:
            results = conn.execute(query, {"geojson": geom_json}).mappings().fetchall()
            
            overlapped_features = []
            total_intersect_area = 0.0
            
            for row in results:
                overlapped_features.append({
                    "id": row.get("parcel_id", "unknown"),
                    "zone_type": row.get("zone_type", "unknown"),
                    "intersect_area_m2": round(row["intersect_area_m2"], 2),
                    "coverage_pct": round(row["coverage_pct"], 2),
                    "geojson": row["intersect_geojson"]
                })
                total_intersect_area += row["intersect_area_m2"]
                
            return {
                "action": "Overlay Analysis",
                "target_table": target_table,
                "total_intersect_area_m2": round(total_intersect_area, 2),
                "features_intersected": len(overlapped_features),
                "details": overlapped_features
            }
    except Exception as e:
        log.error("calculate_overlay_intersection failed: %s", e)
        return {"error": str(e)}

# ---------------------------------------------------------------------------
# 4. Dissolve / Union Analysis
# ---------------------------------------------------------------------------
def analyze_dissolve_union(parcel_ids_list: List[str]) -> Dict[str, Any]:
    """
    GIS Tool: Dissolve / Union Analysis (街廓與地塊合併)
    
    傳入多個地號 (Parcel IDs)，將其邊界消除並合併為單一多邊形，重新計算總面積。

    Parameters
    ----------
    parcel_ids_list : list of str
        A list of parcel IDs to dissolve.

    Returns
    -------
    dict
        A dictionary containing the unified GeoJSON (SRID 4326) and total merged area.
    """
    if not parcel_ids_list:
        return {"error": "parcel_ids_list cannot be empty."}
        
    engine = _get_engine()
    
    query = text("""
        WITH target_parcels AS (
            SELECT geom_3826 
            FROM cadastral_parcels 
            WHERE parcel_id = ANY(:parcel_ids)
        ),
        unioned AS (
            SELECT ST_Union(geom_3826) AS merged_geom_3826
            FROM target_parcels
        )
        SELECT 
            ST_Area(merged_geom_3826) AS total_area_m2,
            ST_AsGeoJSON(ST_Transform(merged_geom_3826, 4326))::json AS merged_geojson
        FROM unioned;
    """)
    
    try:
        with engine.connect() as conn:
            result = conn.execute(query, {
                "parcel_ids": parcel_ids_list
            }).mappings().fetchone()
            
            if not result or not result["merged_geojson"]:
                return {"error": "Failed to dissolve geometry. Check if parcel IDs exist."}
                
            return {
                "action": "Dissolve Union Analysis",
                "parcels_merged_count": len(parcel_ids_list),
                "total_area_m2": round(result["total_area_m2"], 2),
                "geojson": result["merged_geojson"]
            }
    except Exception as e:
        log.error("analyze_dissolve_union failed: %s", e)
        return {"error": str(e)}

# ---------------------------------------------------------------------------
# CLI Test Stub
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    print("spatial_tools module loaded successfully with 4 core vector analysis tools.")

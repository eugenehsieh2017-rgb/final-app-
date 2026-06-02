from fastapi import APIRouter
from pydantic import BaseModel
import logging
from shapely.geometry import shape
from pyproj import Geod

router = APIRouter()
logger = logging.getLogger(__name__)

class AreaRequest(BaseModel):
    geojson: dict

@router.post("/calculate_area")
async def calculate_area(request: AreaRequest):
    """Calculate area from GeoJSON using Shapely and PyProj (WGS84 ellipsoid)."""
    try:
        geom_dict = request.geojson
        if geom_dict.get("type") == "Feature":
            geom_dict = geom_dict.get("geometry", {})
            
        geom = shape(geom_dict)
        
        # Calculate area using WGS84 ellipsoid (returns area, perimeter)
        geod = Geod(ellps="WGS84")
        area, _ = geod.geometry_area_perimeter(geom)
        area_sqm = abs(area)
        
        return {"area_sqm": round(area_sqm, 2), "status": "success"}
    except Exception as e:
        logger.error(f"Error calculating area: {e}")
        return {"area_sqm": 0, "status": "error", "message": str(e)}

@router.get("/eo_data/{date_str}")
async def get_eo_data(date_str: str):
    """Get Earth Observation data (NDVI, etc) for a specific date."""
    # Mocks the time series data for the frontend chart
    return {
        "date": date_str,
        "average_ndvi": 0.62,
        "trend": "+12%",
        "status": "良好",
        "chart_data": [0.4, 0.45, 0.5, 0.55, 0.6, 0.52, 0.62, 0.65]
    }

import os
import json

@router.get("/scenarios")
async def get_scenarios():
    """Fetch the predefined satellite packs (scenarios) for the frontend."""
    packs_path = os.path.join(
        os.path.dirname(os.path.dirname(os.path.dirname(__file__))), 
        "plugins", "geo_expert", "data", "satellite_packs", "packs.json"
    )
    
    try:
        if os.path.exists(packs_path):
            with open(packs_path, "r", encoding="utf-8") as f:
                data = json.load(f)
                # packs.json has structure: {"packs": [...]}
                raw_packs = data.get("packs", data) if isinstance(data, dict) else data
                if isinstance(raw_packs, list):
                    # Array of pack objects — use pack_id as id
                    scenarios = [{"id": p.get("pack_id", str(i)), "name": p.get("title_zh") or p.get("title", ""), "icon": p.get("icon", ""), "report_structure": p.get("report_sections", [])} for i, p in enumerate(raw_packs)]
                else:
                    # Dict of dicts fallback
                    scenarios = [{"id": k, "name": v.get("title_zh") or v.get("title", k), "icon": v.get("icon", ""), "report_structure": v.get("report_sections", [])} for k, v in raw_packs.items()]
                return {"status": "success", "scenarios": scenarios}
        else:
            logger.warning(f"packs.json not found at {packs_path}")
            return {"status": "success", "scenarios": [], "message": "packs.json not found"}
    except Exception as e:
        logger.error(f"Error reading scenarios: {e}")
        return {"status": "success", "scenarios": [], "message": str(e)}

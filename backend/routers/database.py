import os
from fastapi import APIRouter, UploadFile, File, HTTPException
from fastapi.responses import JSONResponse
import json
import logging
from sqlalchemy import create_engine, text
from pydantic import BaseModel

router = APIRouter()
logger = logging.getLogger(__name__)

def get_engine():
    user = os.getenv("POSTGRES_USER", "geouser")
    password = os.getenv("POSTGRES_PASSWORD", "geopassword")
    host = os.getenv("POSTGRES_HOST", "localhost")
    port = os.getenv("POSTGRES_PORT", "5433")
    db = os.getenv("POSTGRES_DB", "geodb")
    url = f"postgresql+psycopg2://{user}:{password}@{host}:{port}/{db}"
    return create_engine(url, pool_pre_ping=True)

class BBoxQuery(BaseModel):
    west: float
    south: float
    east: float
    north: float
    layer: str = "cadastral_parcels"

@router.post("/query_bbox")
async def query_bbox(query: BBoxQuery):
    """
    Fetch optimized features within a bounding box using PostGIS.
    """
    try:
        import geopandas as gpd
        engine = get_engine()
        
        # We use ST_Simplify to reduce payload size to the mobile app
        sql = f"""
            SELECT parcel_id, COALESCE(source_file, 'Unknown') as source_file, ST_Simplify(geom, 0.00005) as geom
            FROM {query.layer}
            WHERE ST_Intersects(geom, ST_MakeEnvelope({query.west}, {query.south}, {query.east}, {query.north}, 4326))
            LIMIT 1000;
        """
        gdf = gpd.read_postgis(sql, engine, geom_col="geom")
        engine.dispose()
        
        # Convert to GeoJSON directly
        if gdf.empty:
            return {"type": "FeatureCollection", "features": []}
            
        return json.loads(gdf.to_json())
    except Exception as e:
        logger.error(f"Error querying PostGIS: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@router.post("/upload")
async def upload_layer(file: UploadFile = File(...), target_layer: str = "cadastral_parcels"):
    """
    Upload a GeoJSON or ZIP SHP file to PostGIS.
    """
    try:
        import tempfile
        import shutil
        import sys
        
        # We reuse the legacy code directly for maximum compatibility
        legacy_path = os.path.abspath(os.path.join(os.path.dirname(__file__), '../../web_ui'))
        if legacy_path not in sys.path:
            sys.path.append(legacy_path)
            
        from database.init_postgis import import_geojson
        
        ext = os.path.splitext(file.filename)[1].lower()
        with tempfile.NamedTemporaryFile(delete=False, suffix=ext) as tmp:
            shutil.copyfileobj(file.file, tmp)
            tmp_path = tmp.name
            
        engine = get_engine()
        
        if ext in ['.zip', '.7z']:
            # Simplified ZIP handling
            import glob
            import zipfile
            extract_dir = tempfile.mkdtemp()
            with zipfile.ZipFile(tmp_path, 'r') as z:
                z.extractall(path=extract_dir)
            shp_files = glob.glob(os.path.join(extract_dir, '**', '*.shp'), recursive=True)
            if not shp_files:
                raise Exception("No .shp files found in the archive.")
                
            total_rows = 0
            for shp_path in shp_files:
                original_name = f"{file.filename} -> {os.path.basename(shp_path)}"
                rows = import_geojson(
                    filepath=shp_path,
                    engine=engine,
                    source=f"APP_Upload: {original_name}",
                    original_filename=original_name,
                    layer_name=target_layer
                )
                total_rows += rows
            
            shutil.rmtree(extract_dir)
        else:
            total_rows = import_geojson(
                filepath=tmp_path,
                engine=engine,
                source=f"APP_Upload: {file.filename}",
                original_filename=file.filename,
                layer_name=target_layer
            )
            
        os.unlink(tmp_path)
        engine.dispose()
        
        return JSONResponse({"status": "success", "message": f"Successfully inserted {total_rows} features into {target_layer}."})
        
    except Exception as e:
        logger.error(f"Error uploading file: {e}")
        raise HTTPException(status_code=500, detail=str(e))

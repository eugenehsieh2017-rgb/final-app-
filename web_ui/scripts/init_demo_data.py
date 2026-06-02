"""
scripts/init_demo_data.py
=========================
Initialize PostGIS database with mock data for "conservation_zones" and "legal_buildings"
to support the Hermes Agent spatial analysis logic for the final demo (e.g., Dacun Township).
"""

import os
import json
import logging
from pathlib import Path
from sqlalchemy import create_engine, text
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger(__name__)

def get_engine():
    host = os.getenv("DB_HOST_OVERRIDE", os.getenv("POSTGRES_HOST", "localhost"))
    user = os.getenv("POSTGRES_USER", "geouser")
    password = os.getenv("POSTGRES_PASSWORD", "geopassword")
    port = os.getenv("POSTGRES_PORT", "5433")
    db = os.getenv("POSTGRES_DB", "geodb")
    
    url = f"postgresql+psycopg2://{user}:{password}@{host}:{port}/{db}"
    return create_engine(url)

def init_mock_data():
    engine = get_engine()
    
    # Mock data geometries (roughly around Dacun Township area)
    # 1. Conservation Zone (農業區/山坡地保育區)
    conservation_geojson = {
        "type": "Polygon",
        "coordinates": [
            [[120.53, 23.98], [120.55, 23.98], [120.55, 24.00], [120.53, 24.00], [120.53, 23.98]]
        ]
    }
    
    # 2. Legal Buildings (合法建物)
    legal_buildings_geojson = {
        "type": "Polygon",
        "coordinates": [
            [[120.535, 23.985], [120.536, 23.985], [120.536, 23.986], [120.535, 23.986], [120.535, 23.985]]
        ]
    }
    
    with engine.begin() as conn:
        log.info("Creating tables for conservation_zones and legal_buildings if they do not exist...")
        
        # Enable PostGIS if not enabled
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS postgis;"))
        
        # 1. Conservation Zones
        conn.execute(text("""
            CREATE TABLE IF NOT EXISTS conservation_zones (
                id SERIAL PRIMARY KEY,
                parcel_id VARCHAR(50),
                zone_type VARCHAR(50),
                geom_3826 geometry(Polygon, 3826)
            );
        """))
        
        # Check if empty, insert mock data
        res = conn.execute(text("SELECT count(*) FROM conservation_zones")).scalar()
        if res == 0:
            log.info("Inserting mock conservation zone (大村鄉南勢村農業區/保育區)...")
            conn.execute(text("""
                INSERT INTO conservation_zones (parcel_id, zone_type, geom_3826)
                VALUES ('C_001', 'Agriculture Zone', ST_Transform(ST_SetSRID(ST_GeomFromGeoJSON(:geojson), 4326), 3826))
            """), {"geojson": json.dumps(conservation_geojson)})
        
        # 2. Legal Buildings
        conn.execute(text("""
            CREATE TABLE IF NOT EXISTS legal_buildings (
                id SERIAL PRIMARY KEY,
                parcel_id VARCHAR(50),
                zone_type VARCHAR(50),
                geom_3826 geometry(Polygon, 3826)
            );
        """))
        
        # Check if empty, insert mock data
        res = conn.execute(text("SELECT count(*) FROM legal_buildings")).scalar()
        if res == 0:
            log.info("Inserting mock legal building (大村鄉南勢村合法農舍)...")
            conn.execute(text("""
                INSERT INTO legal_buildings (parcel_id, zone_type, geom_3826)
                VALUES ('B_001', 'Legal Building', ST_Transform(ST_SetSRID(ST_GeomFromGeoJSON(:geojson), 4326), 3826))
            """), {"geojson": json.dumps(legal_buildings_geojson)})
            
        log.info("Mock data initialization completed successfully!")

if __name__ == "__main__":
    init_mock_data()

"""
database/init_postgis.py
========================
Phase 1.2 — PostGIS Initialization & GeoJSON Ingestion

Responsibilities:
  1. Ensure the PostGIS extension is enabled on the target database.
  2. Create the `cadastral_parcels` table with DUAL geometry columns:
       - geom      : WGS-84  (SRID 4326) — standard web/GeoJSON CRS
       - geom_3826 : TWD97 / TM2 zone 121 (SRID 3826) — Taiwan official CRS
  3. area_m2 is computed server-side via ST_Area(geom_3826) so it uses
     Taiwan's official metric projection (far more accurate than EPSG:6933
     for Taiwan parcels).
  4. Two convenience SQL Views let callers switch CRS without touching the table:
       - v_parcels_wgs84  → exposes `geometry` as SRID 4326
       - v_parcels_twd97  → exposes `geometry` as SRID 3826
  5. Expose `import_geojson(filepath)` to bulk-load a GeoJSON file.

Usage (CLI):
  python database/init_postgis.py                              # init only
  python database/init_postgis.py --geojson path/to.geojson   # init + import

Environment variables (loaded from .env):
  POSTGRES_USER, POSTGRES_PASSWORD, POSTGRES_DB, POSTGRES_HOST, POSTGRES_PORT
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path

import geopandas as gpd
from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

# ---------------------------------------------------------------------------
# Bootstrap — locate and load the project-root .env
# ---------------------------------------------------------------------------
PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Database connection
# ---------------------------------------------------------------------------

def _get_connection_string() -> str:
    """Build a SQLAlchemy connection URL from environment variables."""
    user     = os.getenv("POSTGRES_USER",     "geouser")
    password = os.getenv("POSTGRES_PASSWORD", "geopassword")
    host     = os.getenv("POSTGRES_HOST",     "localhost")
    port     = os.getenv("POSTGRES_PORT",     "5433")   # user mapped to 5433
    db       = os.getenv("POSTGRES_DB",       "geodb")
    return f"postgresql+psycopg2://{user}:{password}@{host}:{port}/{db}"


def get_engine() -> Engine:
    """Return a SQLAlchemy engine; raises on connection failure."""
    url = _get_connection_string()
    engine = create_engine(url, pool_pre_ping=True)
    # Verify connectivity immediately so callers get a clear error.
    with engine.connect() as conn:
        conn.execute(text("SELECT 1"))
    log.info("Connected to PostGIS at %s:%s/%s",
             os.getenv("POSTGRES_HOST", "localhost"),
             os.getenv("POSTGRES_PORT", "5433"),
             os.getenv("POSTGRES_DB",   "geodb"))
    return engine


# ---------------------------------------------------------------------------
# Schema helpers
# ---------------------------------------------------------------------------

_DDL_POSTGIS_EXTENSION = "CREATE EXTENSION IF NOT EXISTS postgis;"

_DDL_CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS cadastral_parcels (
    parcel_id              TEXT PRIMARY KEY,
    zone_type              TEXT,
    land_use               TEXT,

    -- [Point 3] Urban planning regulation attributes
    -- Pre-populated with statutory defaults; Agents can read these directly
    -- without querying ChromaDB for every request, improving response speed.
    max_coverage_ratio     NUMERIC(5,2),   -- 建蔽率 %, e.g. 60.00
    max_floor_area_ratio   NUMERIC(6,2),   -- 容積率 %, e.g. 240.00
    height_limit           NUMERIC(6,2),   -- 高度限制 m, e.g. 21.00

    -- [Point 4] area_m2: computed server-side via ST_Area(geom_3826).
    -- TWD97/TM2 zone 121 (SRID 3826) is a Transverse Mercator projection
    -- with a central meridian at 121°E and a scale factor of 0.9999.
    -- For Taiwan cadastral parcels (<100 km from CM), the distortion is
    -- <1 ppm, making ST_Area(geom_3826) effectively equal to true area.
    area_m2                DOUBLE PRECISION,

    -- Primary geometry: WGS-84 (SRID 4326) for web maps and GeoJSON
    geom                   GEOMETRY(GEOMETRY, 4326) NOT NULL,

    -- Secondary geometry: TWD97/TM2 zone 121 (SRID 3826) for metric analysis
    geom_3826              GEOMETRY(GEOMETRY, 3826),
    
    source_file            TEXT,           -- Tracks which file this row came from

    created_at             TIMESTAMPTZ DEFAULT NOW()
);
"""

# [Point 4] Descriptive column comment stored in the DB catalogue

_DDL_CREATE_SLOPELAND = """
CREATE TABLE IF NOT EXISTS slopeland_conservation (
    id                     SERIAL PRIMARY KEY,
    zone_type              TEXT,
    area_m2                DOUBLE PRECISION,
    geom                   GEOMETRY(GEOMETRY, 4326) NOT NULL,
    geom_3826              GEOMETRY(GEOMETRY, 3826),
    source_file            TEXT,
    created_at             TIMESTAMPTZ DEFAULT NOW()
);
"""

_DDL_CREATE_RIVER = """
CREATE TABLE IF NOT EXISTS river_zones (
    id                     SERIAL PRIMARY KEY,
    zone_type              TEXT,
    area_m2                DOUBLE PRECISION,
    geom                   GEOMETRY(GEOMETRY, 4326) NOT NULL,
    geom_3826              GEOMETRY(GEOMETRY, 3826),
    source_file            TEXT,
    created_at             TIMESTAMPTZ DEFAULT NOW()
);
"""

_DDL_COMMENT_AREA = """
COMMENT ON COLUMN cadastral_parcels.area_m2 IS
    'Parcel area in square metres. Computed server-side as '
    'ST_Area(ST_Transform(geom, 3826)) using TWD97/TM2 zone 121 (EPSG:3826). '
    'Scale factor k0=0.9999; distortion <1 ppm for Taiwan cadastral parcels. '
    'Do NOT recompute from geom (SRID 4326) — geographic CRS returns degrees².';
"""

# [Point 2] Import history table — tracks data provenance for LLM attribution
_DDL_METADATA_TABLE = """
CREATE TABLE IF NOT EXISTS spatial_metadata (
    id            SERIAL PRIMARY KEY,
    layer_name    TEXT NOT NULL,          -- e.g. 'cadastral_parcels'
    source        TEXT,                  -- e.g. '內政部地政司 NLSC'
    data_date     DATE,                  -- version date of the source data
    import_file   TEXT,                  -- filename imported
    row_count     INTEGER,               -- features inserted
    valid_count   INTEGER,               -- geometries that passed ST_IsValid
    repaired_count INTEGER DEFAULT 0,    -- geometries repaired by ST_MakeValid
    imported_at   TIMESTAMPTZ DEFAULT NOW(),
    notes         TEXT
);
"""

# Migration guards — idempotent ALTER for tables created before this version
_DDL_ALTER_MIGRATIONS = """
DO $$
DECLARE
    _t TEXT := 'cadastral_parcels';
BEGIN
    -- geom_3826 (Phase 1.2)
    IF NOT EXISTS (SELECT 1 FROM information_schema.columns
                   WHERE table_name=_t AND column_name='geom_3826')
    THEN ALTER TABLE cadastral_parcels ADD COLUMN geom_3826 GEOMETRY(GEOMETRY, 3826); END IF;

    -- [Point 3] Urban planning regulation columns
    IF NOT EXISTS (SELECT 1 FROM information_schema.columns
                   WHERE table_name=_t AND column_name='max_coverage_ratio')
    THEN ALTER TABLE cadastral_parcels ADD COLUMN max_coverage_ratio NUMERIC(5,2); END IF;

    IF NOT EXISTS (SELECT 1 FROM information_schema.columns
                   WHERE table_name=_t AND column_name='max_floor_area_ratio')
    THEN ALTER TABLE cadastral_parcels ADD COLUMN max_floor_area_ratio NUMERIC(6,2); END IF;

    IF NOT EXISTS (SELECT 1 FROM information_schema.columns
                   WHERE table_name=_t AND column_name='height_limit')
    THEN ALTER TABLE cadastral_parcels ADD COLUMN height_limit NUMERIC(6,2); END IF;
    
    IF NOT EXISTS (SELECT 1 FROM information_schema.columns
                   WHERE table_name=_t AND column_name='source_file')
    THEN ALTER TABLE cadastral_parcels ADD COLUMN source_file TEXT; END IF;
END
$$;
"""

_DDL_SPATIAL_INDEX_4326 = """
CREATE INDEX IF NOT EXISTS idx_cadastral_geom
    ON cadastral_parcels USING GIST (geom);
"""

_DDL_SPATIAL_INDEX_3826 = """
CREATE INDEX IF NOT EXISTS idx_cadastral_geom_3826
    ON cadastral_parcels USING GIST (geom_3826);
"""

_DDL_PARCEL_INDEX = """
CREATE INDEX IF NOT EXISTS idx_cadastral_parcel_id
    ON cadastral_parcels (parcel_id);
"""

# ---------------------------------------------------------------------------
# SQL Views — easy CRS switching without touching the base table
# ---------------------------------------------------------------------------

# v_parcels_wgs84 : exposes geom (SRID 4326) as the `geometry` column
#   Use for: web maps, Folium, GeoJSON download, Streamlit-Folium
_DDL_VIEW_WGS84 = """
CREATE OR REPLACE VIEW v_parcels_wgs84 AS
SELECT
    parcel_id,
    zone_type,
    land_use,
    area_m2,
    geom          AS geometry,   -- SRID 4326
    created_at
FROM cadastral_parcels;
"""

# v_parcels_twd97 : exposes geom_3826 (SRID 3826) as the `geometry` column
#   Use for: setback / buffer analysis, ST_Area, metric overlay in PostGIS
_DDL_VIEW_TWD97 = """
CREATE OR REPLACE VIEW v_parcels_twd97 AS
SELECT
    parcel_id,
    zone_type,
    land_use,
    area_m2,
    geom_3826     AS geometry,   -- SRID 3826 (TWD97 / TM2 zone 121)
    created_at
FROM cadastral_parcels;
"""


def initialize_schema(engine: Engine) -> None:
    """
    Enable PostGIS and create / migrate all tables. Idempotent — safe to re-run.
    """
    with engine.begin() as conn:
        log.info("Ensuring PostGIS extension …")
        conn.execute(text(_DDL_POSTGIS_EXTENSION))

        log.info("Creating table `cadastral_parcels` (if not exists) …")
        conn.execute(text(_DDL_CREATE_TABLE))

        log.info("Creating table `slopeland_conservation` (if not exists) …")
        conn.execute(text(_DDL_CREATE_SLOPELAND))

        log.info("Creating table `river_zones` (if not exists) …")
        conn.execute(text(_DDL_CREATE_RIVER))

        log.info("Running migration guards (new columns) …")
        conn.execute(text(_DDL_ALTER_MIGRATIONS))

        log.info("Applying column comments …")
        conn.execute(text(_DDL_COMMENT_AREA))

        log.info("Creating spatial indexes (if not exists) …")
        conn.execute(text(_DDL_SPATIAL_INDEX_4326))
        conn.execute(text(_DDL_SPATIAL_INDEX_3826))
        conn.execute(text(_DDL_PARCEL_INDEX))

        log.info("Creating / refreshing CRS convenience views …")
        conn.execute(text(_DDL_VIEW_WGS84))
        conn.execute(text(_DDL_VIEW_TWD97))

        # [Point 2] Import history table
        log.info("Creating `spatial_metadata` table (if not exists) …")
        conn.execute(text(_DDL_METADATA_TABLE))

    log.info(
        "Schema initialisation complete. "
        "Tables: cadastral_parcels, spatial_metadata. "
        "Views: v_parcels_wgs84 (4326), v_parcels_twd97 (3826)."
    )


# ---------------------------------------------------------------------------
# [Point 1] Spatial Validation & Auto-Repair
# ---------------------------------------------------------------------------

def validate_and_repair_geometries(
    gdf: gpd.GeoDataFrame,
) -> tuple[gpd.GeoDataFrame, int, int]:
    """
    Check every geometry with Shapely is_valid; repair invalid ones with
    make_valid (equivalent to PostGIS ST_MakeValid).

    Returns
    -------
    (repaired_gdf, valid_count, repaired_count)
    """
    from shapely.validation import make_valid  # shapely >= 1.8

    total = len(gdf)
    invalid_mask = ~gdf.geometry.is_valid
    invalid_count = int(invalid_mask.sum())
    valid_count = total - invalid_count

    if invalid_count == 0:
        log.info("Geometry validation: all %d features are valid.", total)
        return gdf, valid_count, 0

    log.warning(
        "Geometry validation: %d / %d features are INVALID. "
        "Applying make_valid (ST_MakeValid equivalent) …",
        invalid_count, total,
    )
    gdf = gdf.copy()
    gdf.loc[invalid_mask, gdf.geometry.name] = (
        gdf.loc[invalid_mask, gdf.geometry.name].apply(make_valid)
    )
    # Verify repair succeeded
    still_invalid = int((~gdf.geometry.is_valid).sum())
    repaired = invalid_count - still_invalid
    if still_invalid:
        log.error("%d geometries could NOT be repaired — they will be skipped.", still_invalid)
        gdf = gdf[gdf.geometry.is_valid].copy()
    log.info("Repaired %d geometries; %d skipped.", repaired, still_invalid)
    return gdf, valid_count, repaired


# ---------------------------------------------------------------------------
# GeoJSON import
# ---------------------------------------------------------------------------

def import_geojson(
    filepath: str | Path,
    engine: Engine,
    *,
    layer_name: str = "cadastral_parcels",
    parcel_id_field: str = "parcel_id",
    zone_type_field: str = "zone_type",
    land_use_field:  str = "land_use",
    if_exists: str = "append",       # 'append' | 'replace'
    # [Point 2] Provenance metadata written to spatial_metadata table
    source: str = "",                # e.g. '內政部地政司 NLSC'
    data_date: str = "",             # e.g. '2026-01-01'
    notes: str = "",
    original_filename: str = None,   # Keep track of original uploaded filename
) -> int:
    """
    Load a GeoJSON file into the `cadastral_parcels` table.

    Parameters
    ----------
    filepath        : Path to the .geojson file.
    engine          : SQLAlchemy engine (from get_engine()).
    parcel_id_field : Name of the GeoJSON property to use as parcel_id.
                      If the field is missing, a sequential index is used.
    zone_type_field : GeoJSON property mapped to zone_type column.
    land_use_field  : GeoJSON property mapped to land_use column.
    if_exists       : 'append' (default) to add rows; 'replace' to truncate first.

    Returns
    -------
    Number of rows inserted.
    """
    filepath = Path(filepath)
    if not filepath.exists():
        raise FileNotFoundError(f"GeoJSON not found: {filepath}")

    import fiona
    fiona.drvsupport.supported_drivers['KML'] = 'rw'

    log.info("Reading Spatial Data: %s", filepath)
    gdf: gpd.GeoDataFrame = gpd.read_file(filepath)

    if gdf.empty:
        log.warning("Spatial file is empty — nothing to import.")
        return 0

    # ---- Normalise CRS → WGS-84 ------------------------------------------
    if gdf.crs is None:
        log.warning("GeoJSON has no CRS; assuming EPSG:4326.")
        gdf = gdf.set_crs(epsg=4326)
    elif gdf.crs.to_epsg() != 4326:
        log.info("Reprojecting from %s → EPSG:4326 …", gdf.crs.to_string())
        gdf = gdf.to_crs(epsg=4326)

    # ---- [Point 1] Validate & auto-repair geometries ----------------------
    gdf, valid_count, repaired_count = validate_and_repair_geometries(gdf)

    # ---- Build the target DataFrame ----------------------------------------
    def _safe_col(df: gpd.GeoDataFrame, col: str) -> gpd.GeoSeries | None:
        return df[col] if col in df.columns else None

    import pandas as pd  # local import to keep top-level fast

    result = pd.DataFrame()

    # parcel_id: use specified field or fall back to row index
    if parcel_id_field in gdf.columns:
        result["parcel_id"] = gdf[parcel_id_field].astype(str)
    else:
        import uuid
        short_id = uuid.uuid4().hex[:6]
        log.warning(
            "Field '%s' not found in GeoJSON; using sequential index with prefix as parcel_id.",
            parcel_id_field,
        )
        result["parcel_id"] = [f"parcel_{short_id}_{i:06d}" for i in range(len(gdf))]

    result["zone_type"] = _safe_col(gdf, zone_type_field)
    result["land_use"]  = _safe_col(gdf, land_use_field)
    result["source_file"] = original_filename if original_filename else filepath.name

    # area_m2 placeholder — will be overwritten server-side via ST_Area(geom_3826)
    # We set 0.0 now so the column is present for to_postgis(); PostGIS will update it.
    result["area_m2"] = 0.0

    # Only insert the 4326 geometry via GeoPandas (geom_3826 is set by PostGIS below)
    result_gdf = gpd.GeoDataFrame(result, geometry=gdf.geometry, crs="EPSG:4326")
    result_gdf = result_gdf.rename_geometry('geom')

    # ---- Write to PostGIS (geom column = SRID 4326) -------------------------
    if if_exists == "replace":
        log.info("Truncating existing rows before import (if_exists='replace') …")
        with engine.begin() as conn:
            conn.execute(text(f"TRUNCATE TABLE {layer_name} RESTART IDENTITY;"))

    log.info("Writing %d features to `%s` (geom 4326) …", len(result_gdf), layer_name)
    result_gdf.to_postgis(
        name=layer_name,
        con=engine,
        if_exists="append",   # table already exists; always append here
        index=False,
        dtype=None,
        chunksize=5000,
    )

    # ---- Server-side ST_Transform: populate geom_3826 + recalculate area ---
    #
    # WHY server-side?
    #   • ST_Transform uses PostGIS's bundled PROJ library — the same authority
    #     that defined SRID 3826, guaranteeing datum accuracy.
    #   • ST_Area(geom_3826) computes area in the TWD97/TM2 projection (metres),
    #     which is the most accurate method for Taiwan cadastral parcels.
    #   • A single UPDATE is far faster than round-tripping geometry through Python.
    #
    _SQL_TRANSFORM = f"""
        UPDATE {layer_name}
        SET
            geom_3826 = ST_Transform(geom, 3826),
            area_m2   = ROUND(
                            ST_Area(ST_Transform(geom, 3826))::NUMERIC,
                            4
                        )
        WHERE geom_3826 IS NULL
           OR area_m2 = 0;
    """
    log.info(
        "Running ST_Transform(geom, 3826) + ST_Area server-side "
        "to populate geom_3826 and recalculate area_m2 …"
    )
    with engine.begin() as conn:
        conn.execute(text(_SQL_TRANSFORM))

    # ---- [Point 2] Write import audit record to spatial_metadata -----------
    import pandas as pd  # already imported above but safe to re-import
    _meta_sql = text("""
        INSERT INTO spatial_metadata
            (layer_name, source, data_date, import_file,
             row_count, valid_count, repaired_count, notes)
        VALUES
            (:layer, :source, :data_date, :import_file,
             :row_count, :valid_count, :repaired_count, :notes)
    """)
    with engine.begin() as conn:
        conn.execute(_meta_sql, {
            "layer":          layer_name,
            "source":         source or "",
            "data_date":      data_date or None,
            "import_file":    filepath.name,
            "row_count":      len(result_gdf),
            "valid_count":    valid_count,
            "repaired_count": repaired_count,
            "notes":          notes or "",
        })
    log.info(
        "Audit record written to spatial_metadata. "
        "Import complete: %d rows inserted. "
        "geom_3826 and area_m2 populated via PostGIS.",
        len(result_gdf),
    )
    return len(result_gdf)


# ---------------------------------------------------------------------------
# Quick verification query
# ---------------------------------------------------------------------------

def verify_table(engine: Engine) -> None:
    """Print row count, extent, and area stats for both CRS — sanity check."""
    sql = """
        SELECT
            COUNT(*)                                    AS total_parcels,
            -- Bounding box in WGS-84 (degrees)
            ST_AsText(ST_Extent(geom))                  AS extent_4326,
            -- Bounding box in TWD97/TM2 (metres)
            ST_AsText(ST_Extent(geom_3826))             AS extent_3826,
            -- Area stats computed from the SRID 3826 column
            ROUND(MIN(area_m2)::NUMERIC,   2)           AS min_area_m2,
            ROUND(AVG(area_m2)::NUMERIC,   2)           AS avg_area_m2,
            ROUND(MAX(area_m2)::NUMERIC,   2)           AS max_area_m2,
            -- Confirm geom_3826 is populated
            COUNT(geom_3826)                            AS rows_with_3826
        FROM cadastral_parcels;
    """
    with engine.connect() as conn:
        row = conn.execute(text(sql)).mappings().fetchone()

    if row:
        log.info("Table verification:")
        log.info("  Total parcels       : %s", row["total_parcels"])
        log.info("  Extent (SRID 4326)  : %s", row["extent_4326"])
        log.info("  Extent (SRID 3826)  : %s", row["extent_3826"])
        log.info("  Area min/avg/max m² : %s / %s / %s",
                 row["min_area_m2"], row["avg_area_m2"], row["max_area_m2"])
        log.info("  Rows with geom_3826 : %s / %s",
                 row["rows_with_3826"], row["total_parcels"])
    else:
        log.warning("Table appears empty after import.")


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------

def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Initialise PostGIS schema and (optionally) import a GeoJSON."
    )
    parser.add_argument(
        "--geojson",
        type=str,
        default=None,
        help="Path to a GeoJSON file to import into cadastral_parcels.",
    )
    parser.add_argument(
        "--layer",
        type=str,
        default="cadastral_parcels",
        help="Target PostGIS table (cadastral_parcels, slopeland_conservation, river_zones).",
    )
    parser.add_argument(
        "--parcel-id-field",
        type=str,
        default="parcel_id",
        help="GeoJSON property name to use as parcel_id (default: 'parcel_id').",
    )
    parser.add_argument(
        "--zone-type-field",
        type=str,
        default="zone_type",
        help="GeoJSON property name to map to zone_type (default: 'zone_type').",
    )
    parser.add_argument(
        "--land-use-field",
        type=str,
        default="land_use",
        help="GeoJSON property name to map to land_use (default: 'land_use').",
    )
    parser.add_argument(
        "--replace",
        action="store_true",
        help="Truncate the table before importing (default: append).",
    )
    return parser.parse_args()


def main() -> None:
    args = _parse_args()

    try:
        engine = get_engine()
    except Exception as exc:
        log.error("Cannot connect to PostGIS: %s", exc)
        sys.exit(1)

    initialize_schema(engine)

    if args.geojson:
        import_geojson(
            filepath=args.geojson,
            engine=engine,
            layer_name=args.layer,
            parcel_id_field=args.parcel_id_field,
            zone_type_field=args.zone_type_field,
            land_use_field=args.land_use_field,
            if_exists="replace" if args.replace else "append",
        )
        verify_table(engine)
    else:
        log.info("No --geojson supplied. Schema is ready. "
                 "Run with --geojson <path> to import data.")


if __name__ == "__main__":
    main()

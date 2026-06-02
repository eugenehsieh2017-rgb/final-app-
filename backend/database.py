import sqlite3
from pathlib import Path
from datetime import datetime
import json

DB_PATH = Path(__file__).parent / "terramind.db"

def init_db():
    """Initialize the SQLite database for TerraMind."""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    # Create projects table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS projects (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            area_sqm REAL,
            features_count INTEGER,
            thumbnail_url TEXT,
            status TEXT,
            is_starred BOOLEAN DEFAULT 0,
            geojson_data TEXT,
            score INTEGER
        )
    ''')
    
    conn.commit()
    conn.close()

def get_db_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

# Initialize DB on import
init_db()

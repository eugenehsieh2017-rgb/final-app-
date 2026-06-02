import sys
import os
import json

# Setup path
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), 'backend')))

from utils.spatial_tools import detect_yolo_objects, calculate_intersection

print("=== Testing Tool Calling APIs ===")

# Simulated GeoJSON polygon
geojson_str = json.dumps({
    "type": "Polygon",
    "coordinates": [[[120.95, 24.8], [120.96, 24.8], [120.96, 24.81], [120.95, 24.81], [120.95, 24.8]]]
})

print("\n1. Testing detect_yolo_objects (Phase C: Fallback Network + Edge-Cloud EO):")
try:
    res1 = detect_yolo_objects(geojson_str)
    print(res1)
except Exception as e:
    print(f"FAILED: {e}")

print("\n2. Testing calculate_intersection (Phase B: PostGIS SQL Connection):")
try:
    # Since PostGIS is required, if it's not running this will fail gracefully with a connection error.
    res2 = calculate_intersection(geojson_str)
    print(res2)
except Exception as e:
    print(f"FAILED: {e}")

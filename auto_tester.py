import sys
import os
import json
import asyncio
import httpx

# Setup path explicitly to backend to avoid ModuleNotFoundError
backend_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), 'backend'))
sys.path.insert(0, backend_dir)

from utils.spatial_tools import detect_yolo_objects, calculate_intersection

print("\n" + "="*50)
print(" Test 1: Phase C Remote Sensing and Fallback")
print("="*50)
geojson_str = json.dumps({
    "type": "Polygon",
    "coordinates": [[[120.95, 24.8], [120.96, 24.8], [120.96, 24.81], [120.95, 24.81], [120.95, 24.8]]]
})

try:
    res1 = detect_yolo_objects(geojson_str)
    print("SUCCESS (detect_yolo_objects):")
    print(json.dumps(json.loads(res1), indent=2, ensure_ascii=False))
except Exception as e:
    print(f"FAILED (detect_yolo_objects): {e}")

print("\n" + "="*50)
print(" Test 2: Phase B PostGIS Intersection")
print("="*50)
try:
    res2 = calculate_intersection(geojson_str)
    print("SUCCESS (calculate_intersection):")
    print(json.dumps(json.loads(res2), indent=2, ensure_ascii=False))
except Exception as e:
    print(f"FAILED (calculate_intersection): {e}")

async def test_fastapi():
    print("\n" + "="*50)
    print(" Test 3: Phase A FastAPI BBOX Endpoint")
    print("="*50)
    try:
        async with httpx.AsyncClient() as client:
            resp = await client.post("http://localhost:8000/api/db/query_bbox", json={
                "west": 120.95,
                "south": 24.8,
                "east": 120.96,
                "north": 24.81,
                "layer": "cadastral_parcels"
            })
            if resp.status_code == 200:
                print("SUCCESS: FastAPI /api/db/query_bbox returned 200 OK")
                data = resp.json()
                print(f"   Features Count: {len(data.get('features', []))} features")
            else:
                print(f"FAILED: FastAPI responded with {resp.status_code} - {resp.text}")
    except Exception as e:
        print(f"FAILED: FastAPI connection error: {e}")

asyncio.run(test_fastapi())
print("\nAll automated tests completed!")

import sys
import os
import asyncio

sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from utils.spatial_tools import calculate_intersection, detect_yolo_objects
from routers.rag import retrieve_context_text

def test_rag():
    print("Testing RAG (retrieve_context_text)...")
    try:
        context = retrieve_context_text("七期重劃區的容積率是多少？")
        print("✅ RAG Success. Context extracted snippet:", context[:100], "...")
    except Exception as e:
        print("❌ RAG Failed:", e)

def test_tools():
    print("\nTesting Spatial Tools...")
    dummy_geojson = '{"type":"Feature","geometry":{"type":"Polygon","coordinates":[[[120.6736,24.1477],[120.6746,24.1477],[120.6746,24.1487],[120.6736,24.1487],[120.6736,24.1477]]]}}'
    
    print("\n--- calculate_intersection ---")
    try:
        res1 = calculate_intersection(dummy_geojson)
        print("✅ calculate_intersection Success:", res1)
    except Exception as e:
        print("❌ calculate_intersection Failed:", e)
        
    print("\n--- detect_yolo_objects ---")
    try:
        res2 = detect_yolo_objects(dummy_geojson)
        print("✅ detect_yolo_objects Success:", res2)
    except Exception as e:
        print("❌ detect_yolo_objects Failed:", e)

if __name__ == "__main__":
    test_rag()
    test_tools()
    print("\n✅ All synchronous tests completed.")

import asyncio
import aiohttp
import time
import json
import urllib.parse

BASE_URL = "http://localhost:8000"

async def fetch_area(session, i):
    start = time.time()
    try:
        payload = {"geojson": {"type": "Polygon", "coordinates": [[[0,0], [0,1], [1,1], [1,0], [0,0]]]}}
        async with session.post(f"{BASE_URL}/api/analysis/calculate_area", json=payload) as resp:
            status = resp.status
            await resp.text()
            return status, time.time() - start
    except Exception as e:
        return str(e), time.time() - start

async def test_analysis_endpoint():
    print("--- 測試基礎 API (Calculate Area) 50 人並發 ---")
    async with aiohttp.ClientSession() as session:
        tasks = [fetch_area(session, i) for i in range(50)]
        results = await asyncio.gather(*tasks)
        
        successes = [r for r in results if r[0] == 200]
        avg_time = sum(r[1] for r in results) / len(results)
        print(f"成功: {len(successes)}/50, 平均延遲: {avg_time:.3f} 秒")

async def fetch_rag(session, i):
    start = time.time()
    try:
        query = urllib.parse.quote(f"測試查詢 {i}")
        async with session.get(f"{BASE_URL}/api/rag/search?query={query}") as resp:
            status = resp.status
            await resp.text()
            return status, time.time() - start
    except Exception as e:
        return str(e), time.time() - start

async def test_rag_endpoint():
    print("--- 測試 Geo-RAG 20 人並發 ---")
    async with aiohttp.ClientSession() as session:
        tasks = [fetch_rag(session, i) for i in range(20)]
        results = await asyncio.gather(*tasks)
        
        successes = [r for r in results if r[0] == 200]
        avg_time = sum(r[1] for r in results) / len(results)
        print(f"成功: {len(successes)}/20, 平均延遲: {avg_time:.3f} 秒")

async def fetch_chat(session, i):
    start = time.time()
    try:
        query = urllib.parse.quote("幫我評估台中這塊地")
        async with session.get(f"{BASE_URL}/api/chat/stream?q={query}") as resp:
            status = resp.status
            # 讀取串流直到結束
            async for line in resp.content:
                pass
            return status, time.time() - start
    except Exception as e:
        return str(e), time.time() - start

async def test_chat_stream():
    print("--- 測試 LLM 串流 3 人並發 ---")
    async with aiohttp.ClientSession() as session:
        tasks = [fetch_chat(session, i) for i in range(3)]
        results = await asyncio.gather(*tasks)
        
        successes = [r for r in results if r[0] == 200]
        avg_time = sum(r[1] for r in results) / len(results)
        print(f"成功: {len(successes)}/3, 平均延遲: {avg_time:.3f} 秒")

async def main():
    print("=== TerraMind 壓力測試開始 ===")
    await test_analysis_endpoint()
    print("\n")
    await test_rag_endpoint()
    print("\n")
    await test_chat_stream()
    print("=== 測試完成 ===")

if __name__ == "__main__":
    asyncio.run(main())

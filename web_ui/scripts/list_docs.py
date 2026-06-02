# -*- coding: utf-8 -*-
import os, sys
sys.stdout.reconfigure(encoding='utf-8')
from pathlib import Path
from dotenv import load_dotenv
import chromadb
from chromadb.config import Settings

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

host = os.getenv("CHROMA_HOST", "localhost")
port = int(os.getenv("CHROMA_PORT", "8000"))
collection_name = os.getenv("CHROMA_COLLECTION_REGULATIONS", "urban_regulations")

print(f"連線到 ChromaDB: {host}:{port}")
client = chromadb.HttpClient(host=host, port=port, settings=Settings(anonymized_telemetry=False))
collection = client.get_collection(name=collection_name)
count = collection.count()
print(f"Collection: {collection_name}")
print(f"總 chunks 數: {count}\n")

results = collection.get(limit=count, include=["metadatas"])

sources = {}
for meta in results["metadatas"]:
    src = meta.get("source", meta.get("file_name", meta.get("filename", "(unknown)")))
    sources[src] = sources.get(src, 0) + 1

print(f"共 {len(sources)} 個來源文件：\n")
for i, (src, cnt) in enumerate(sorted(sources.items()), 1):
    print(f"  {i:>3}. {src}  ({cnt} chunks)")

if results["metadatas"]:
    print(f"\nMetadata 欄位: {list(results['metadatas'][0].keys())}")

"""
scripts/view_chroma.py
======================
A simple utility to view the contents of the ChromaDB collections.
"""

import os
import sys
import json
from pathlib import Path
from dotenv import load_dotenv
import chromadb
from chromadb.config import Settings

# Fix Windows UnicodeEncodeError for emojis
if sys.platform == 'win32':
    sys.stdout.reconfigure(encoding='utf-8')

# Load environment variables
PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")

def main():
    host = os.getenv("CHROMA_HOST", "localhost")
    port = int(os.getenv("CHROMA_PORT", "8000"))
    collection_name = os.getenv("CHROMA_COLLECTION_REGULATIONS", "urban_regulations")

    print(f"Connecting to ChromaDB at {host}:{port} ...")
    client = chromadb.HttpClient(
        host=host,
        port=port,
        settings=Settings(anonymized_telemetry=False)
    )

    try:
        collection = client.get_collection(name=collection_name)
    except Exception as e:
        print(f"Error: Could not find collection '{collection_name}'. Make sure you have ingested data.")
        return

    count = collection.count()
    print(f"\n✅ Collection '{collection_name}' found.")
    print(f"📊 Total documents (chunks) inside: {count}\n")

    if count == 0:
        print("The collection is empty.")
        return

    print("--- Peek at the first 3 chunks ---")
    # Fetch a few items
    results = collection.get(limit=3, include=["documents", "metadatas"])
    
    for i in range(len(results['ids'])):
        print(f"\n🔹 Chunk ID: {results['ids'][i]}")
        
        # Format metadata nicely
        meta = results['metadatas'][i]
        meta_str = " | ".join([f"{k}: {v}" for k, v in meta.items()])
        print(f"📄 Metadata: {meta_str}")
        
        # Show a snippet of the text
        doc = results['documents'][i]
        snippet = doc.replace("\n", " ")[:150] + ("..." if len(doc) > 150 else "")
        print(f"📝 Text: {snippet}")

    print("\n-----------------------------------")
    print("💡 Want to do a semantic search instead? You can modify this script to use collection.query()")

if __name__ == "__main__":
    main()

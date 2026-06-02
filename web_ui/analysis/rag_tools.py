"""
analysis/rag_tools.py
=====================
Phase 1 & 2 Optimization — RAG Retrieval Tools

Responsibilities:
  1. Provide a clean interface for Agents to query ChromaDB.
  2. Implement metadata filtering to reduce hallucinations.
  3. Support 3 collections: geo_map_data, geo_regulations, geo_workflows.
"""

import logging
import os
import sys
import json
from pathlib import Path
from typing import Any, Dict, List, Optional

from dotenv import load_dotenv

# ---------------------------------------------------------------------------
# Setup
# ---------------------------------------------------------------------------
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.append(str(PROJECT_ROOT))
load_dotenv(PROJECT_ROOT / ".env")

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger(__name__)

# Re-use the embedding function from our ingestion script
from web_ui.database.ingest_expert_db import get_embedding_function

def _get_chroma_collection(collection_name: str):
    import chromadb
    from chromadb.config import Settings
    
    host = os.getenv("CHROMA_HOST", "localhost")
    port = int(os.getenv("CHROMA_PORT", "8000"))
    
    client = chromadb.HttpClient(
        host=host,
        port=port,
        settings=Settings(anonymized_telemetry=False)
    )
    return client.get_collection(name=collection_name)

# ---------------------------------------------------------------------------
# Base Search Function
# ---------------------------------------------------------------------------
def _base_search(
    collection_name: str,
    query: str, 
    where_clause: Optional[Dict] = None, 
    top_k: int = 5
) -> Dict[str, Any]:
    """Helper function to perform similarity search."""
    try:
        collection = _get_chroma_collection(collection_name)
        embed_fn = get_embedding_function()
        
        query_embedding = embed_fn.embed_query(query)
        
        log.info(f"Querying ChromaDB [{collection_name}] for '{query}' with filter: {where_clause}")
        
        results = collection.query(
            query_embeddings=[query_embedding],
            n_results=top_k,
            where=where_clause,
            include=["documents", "metadatas", "distances"]
        )
        
        formatted_results = []
        if results and results['ids'] and len(results['ids'][0]) > 0:
            for i in range(len(results['ids'][0])):
                formatted_results.append({
                    "chunk_id": results['ids'][0][i],
                    "text": results['documents'][0][i],
                    "metadata": results['metadatas'][0][i],
                    "distance": results['distances'][0][i]  # Lower is more similar
                })
                
        return {
            "status": "success",
            "query": query,
            "collection": collection_name,
            "matches_found": len(formatted_results),
            "results": formatted_results
        }
        
    except Exception as e:
        log.error("Failed to query %s: %s", collection_name, e)
        return {"status": "error", "error": str(e)}

# ---------------------------------------------------------------------------
# Exposed RAG Tools for LLM Agents
# ---------------------------------------------------------------------------

def search_map_metadata(query: str, top_k: int = 3) -> Dict[str, Any]:
    """
    Search the Map Metadata database.
    Use this to understand what map layers and satellite imagery are available
    in the system (e.g. "地籍圖", "山坡地", "河川").
    """
    return _base_search("geo_map_data", query, top_k=top_k)

def search_regulations(query: str, source_filter: Optional[str] = None, top_k: int = 5) -> Dict[str, Any]:
    """
    Search the Urban Regulations database.
    Use this to check legal limits, coverage ratios, and zoning rules.
    """
    where_clause = {"source": source_filter} if source_filter else None
    return _base_search("geo_regulations", query, where_clause=where_clause, top_k=top_k)

def search_workflows(query: str, top_k: int = 2) -> Dict[str, Any]:
    """
    Search the Expert Workflows database.
    Use this to retrieve Standard Operating Procedures (SOPs) for handling
    specific scenarios (e.g. "農地違章", "淹水", "崩塌").
    Returns the exact steps and tools required to accomplish the task.
    """
    return _base_search("geo_workflows", query, top_k=top_k)

# ---------------------------------------------------------------------------
# CLI Test
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    print("Testing Map Metadata search...")
    res_map = search_map_metadata("哪裡有山坡地可以查？", top_k=1)
    print(json.dumps(res_map, indent=2, ensure_ascii=False))
    
    print("\nTesting Regulations search...")
    res_reg = search_regulations("農業區建蔽率", top_k=1)
    print(json.dumps(res_reg, indent=2, ensure_ascii=False)[:300] + "...\n")

    print("\nTesting Workflows search...")
    res_wf = search_workflows("有違章工廠怎麼辦？", top_k=1)
    print(json.dumps(res_wf, indent=2, ensure_ascii=False))

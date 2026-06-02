"""
database/ingest_expert_db.py
============================
Unified ingestion script for Geo-Orchestrator's Expert RAG databases.

This script parses text/json documents and creates vector embeddings
using the `all-MiniLM-L6-v2` model, storing them in ChromaDB.

Usage:
  python database/ingest_expert_db.py --type all
  python database/ingest_expert_db.py --type maps
  python database/ingest_expert_db.py --type regs
  python database/ingest_expert_db.py --type workflows
"""

import argparse
import json
import logging
import os
import sys
from pathlib import Path
from typing import List, Dict, Any

from dotenv import load_dotenv
import chromadb
from chromadb.config import Settings
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_chroma import Chroma
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_core.documents import Document

# ---------------------------------------------------------------------------
# Config & Setup
# ---------------------------------------------------------------------------
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.append(str(PROJECT_ROOT))
load_dotenv(PROJECT_ROOT / ".env")

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger(__name__)

# Paths
DATA_DIR = PROJECT_ROOT / "data"
MAP_META_DIR = DATA_DIR / "map_metadata"
REGS_DIR = DATA_DIR / "regulations"
WORKFLOW_DB = DATA_DIR / "workflow_db" / "expert_workflows.json"

# Chroma Config
CHROMA_HOST = os.getenv("CHROMA_HOST", "localhost")
CHROMA_PORT = int(os.getenv("CHROMA_PORT", "8000"))


def get_embedding_function() -> HuggingFaceEmbeddings:
    """Uses a lightweight, fast, local embedding model."""
    return HuggingFaceEmbeddings(model_name="all-MiniLM-L6-v2")


def get_chroma_client() -> chromadb.HttpClient:
    return chromadb.HttpClient(
        host=CHROMA_HOST,
        port=CHROMA_PORT,
        settings=Settings(anonymized_telemetry=False)
    )

# ---------------------------------------------------------------------------
# Ingestion Functions
# ---------------------------------------------------------------------------

def ingest_maps(client: chromadb.HttpClient, embed_fn: HuggingFaceEmbeddings):
    """Ingests Map Metadata (*.md) into `geo_map_data`."""
    collection_name = "geo_map_data"
    log.info(f"Ingesting Map Metadata to collection: {collection_name}")
    
    # Recreate collection to ensure freshness
    try:
        client.delete_collection(name=collection_name)
        log.info(f"Deleted existing collection {collection_name}")
    except Exception:
        pass

    collection = client.create_collection(name=collection_name)
    
    if not MAP_META_DIR.exists():
        log.warning(f"Map metadata directory not found: {MAP_META_DIR}")
        return

    docs = []
    ids = []
    metadatas = []
    
    for i, md_file in enumerate(MAP_META_DIR.glob("*.md")):
        with open(md_file, "r", encoding="utf-8") as f:
            content = f.read()
        docs.append(content)
        ids.append(f"map_meta_{i}")
        metadatas.append({"source": md_file.name, "type": "map_metadata"})

    if docs:
        collection.add(
            documents=docs,
            ids=ids,
            metadatas=metadatas
        )
        log.info(f"Successfully ingested {len(docs)} map metadata files.")
    else:
        log.warning("No map metadata files found to ingest.")


def ingest_regs(client: chromadb.HttpClient, embed_fn: HuggingFaceEmbeddings):
    """Ingests Regulation texts (*.txt) into `geo_regulations`."""
    collection_name = "geo_regulations"
    log.info(f"Ingesting Regulations to collection: {collection_name}")
    
    try:
        client.delete_collection(name=collection_name)
    except Exception:
        pass
        
    collection = client.create_collection(name=collection_name)

    if not REGS_DIR.exists():
        log.warning(f"Regulations directory not found: {REGS_DIR}")
        return

    text_splitter = RecursiveCharacterTextSplitter(
        chunk_size=1000,
        chunk_overlap=200,
        separators=["\n\n", "\n", "。", " ", ""]
    )

    docs = []
    ids = []
    metadatas = []
    
    chunk_idx = 0
    for txt_file in REGS_DIR.glob("*.txt"):
        with open(txt_file, "r", encoding="utf-8") as f:
            content = f.read()
            
        chunks = text_splitter.split_text(content)
        for chunk in chunks:
            docs.append(chunk)
            ids.append(f"reg_{chunk_idx}")
            metadatas.append({"source": txt_file.name, "type": "regulation"})
            chunk_idx += 1

    if docs:
        collection.add(documents=docs, ids=ids, metadatas=metadatas)
        log.info(f"Successfully ingested {len(docs)} regulation chunks from {len(list(REGS_DIR.glob('*.txt')))} files.")
    else:
        log.warning("No regulation chunks generated.")


def ingest_workflows(client: chromadb.HttpClient, embed_fn: HuggingFaceEmbeddings):
    """Ingests workflows from expert_workflows.json into `geo_workflows`."""
    collection_name = "geo_workflows"
    log.info(f"Ingesting Workflows to collection: {collection_name}")
    
    try:
        client.delete_collection(name=collection_name)
    except Exception:
        pass
        
    collection = client.create_collection(name=collection_name)

    if not WORKFLOW_DB.exists():
        log.warning(f"Workflow DB file not found: {WORKFLOW_DB}")
        return

    with open(WORKFLOW_DB, "r", encoding="utf-8") as f:
        workflows = json.load(f)

    docs = []
    ids = []
    metadatas = []
    
    for wf in workflows:
        # Create a rich text representation for semantic search
        wf_id = wf.get("id", "Unknown")
        wf_title = wf.get("title", "")
        wf_desc = wf.get("description", "")
        wf_keywords = ", ".join(wf.get("trigger_keywords", []))
        
        # Serialize steps as JSON string for the Agent to easily parse later
        steps_json = json.dumps(wf.get("steps", []), ensure_ascii=False)
        required_tools = ", ".join(wf.get("required_tools", []))
        
        text_content = (
            f"Workflow ID: {wf_id}\n"
            f"Title: {wf_title}\n"
            f"Description: {wf_desc}\n"
            f"Keywords: {wf_keywords}\n"
            f"Required Tools: {required_tools}\n"
        )
        
        docs.append(text_content)
        ids.append(wf_id)
        metadatas.append({
            "id": wf_id,
            "title": wf_title,
            "steps": steps_json,
            "required_tools": required_tools
        })

    if docs:
        collection.add(documents=docs, ids=ids, metadatas=metadatas)
        log.info(f"Successfully ingested {len(docs)} workflows.")
    else:
        log.warning("No workflows found in JSON.")


# ---------------------------------------------------------------------------
# CLI Entry Point
# ---------------------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser(description="Ingest Knowledge into Geo-Orchestrator RAG")
    parser.add_argument(
        "--type", 
        type=str, 
        choices=["maps", "regs", "workflows", "all"],
        default="all",
        help="Type of data to ingest"
    )
    args = parser.parse_args()

    client = get_chroma_client()
    embed_fn = get_embedding_function()

    if args.type in ["maps", "all"]:
        ingest_maps(client, embed_fn)
    if args.type in ["regs", "all"]:
        ingest_regs(client, embed_fn)
    if args.type in ["workflows", "all"]:
        ingest_workflows(client, embed_fn)

if __name__ == "__main__":
    main()

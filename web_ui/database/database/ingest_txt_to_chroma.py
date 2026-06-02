"""
database/ingest_txt_to_chroma.py
=================================
Phase 1.3 — Regulation Document Ingestion into ChromaDB (Geo-RAG)

Responsibilities:
  1. Scan data/regulations/ for .txt and .md regulation files.
  2. Split documents with LangChain splitters:
       - .md  → MarkdownHeaderTextSplitter (preserves section hierarchy)
                then RecursiveCharacterTextSplitter (size cap)
       - .txt → RecursiveCharacterTextSplitter
       - .pdf → PyPDFLoader then RecursiveCharacterTextSplitter
  3. Embed chunks with OpenAI text-embedding-3-large.
  4. Upsert into ChromaDB collection (deterministic IDs → idempotent).
  5. Log ingestion stats to PostGIS spatial_metadata table.

Usage (CLI):
  python database/ingest_txt_to_chroma.py               # ingest all files
  python database/ingest_txt_to_chroma.py --file <path> # ingest one file
  python database/ingest_txt_to_chroma.py --reset       # drop & recreate collection first

Environment variables (from .env):
  OPENAI_API_KEY, CHROMA_HOST, CHROMA_PORT,
  CHROMA_COLLECTION_REGULATIONS, POSTGRES_* (for audit log)
"""

from __future__ import annotations

import argparse
import hashlib
import logging
import os
import sys
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

# ---------------------------------------------------------------------------
# Bootstrap
# ---------------------------------------------------------------------------
PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger(__name__)

REGULATIONS_DIR = PROJECT_ROOT / "data" / "regulations"

# ---------------------------------------------------------------------------
# ChromaDB client
# ---------------------------------------------------------------------------

def get_chroma_collection(reset: bool = False):
    """
    Connect to the running ChromaDB container and return (or create) the
    regulations collection. Uses cosine distance for similarity search.
    """
    import chromadb
    from chromadb.config import Settings

    host = os.getenv("CHROMA_HOST", "localhost")
    port = int(os.getenv("CHROMA_PORT", "8000"))
    collection_name = os.getenv("CHROMA_COLLECTION_REGULATIONS", "urban_regulations")

    log.info("Connecting to ChromaDB at %s:%s …", host, port)
    client = chromadb.HttpClient(
        host=host,
        port=port,
        settings=Settings(anonymized_telemetry=False),
    )
    # Verify connectivity
    client.heartbeat()
    log.info("ChromaDB heartbeat OK.")

    if reset:
        try:
            client.delete_collection(collection_name)
            log.info("Existing collection '%s' deleted (--reset).", collection_name)
        except Exception:
            pass

    collection = client.get_or_create_collection(
        name=collection_name,
        metadata={"hnsw:space": "cosine"},   # cosine similarity for RAG
    )
    log.info(
        "Collection '%s' ready — current doc count: %d.",
        collection_name, collection.count(),
    )
    return collection


# ---------------------------------------------------------------------------
# Embedding function (OpenAI text-embedding-3-large)
# ---------------------------------------------------------------------------

def get_embedding_function():
    """
    Returns an embedding function based on EMBEDDING_PROVIDER env var.

    Providers:
      google (default) — GoogleGenerativeAIEmbeddings, text-embedding-004
                         768-dim, generous free tier on Google AI Studio.
      local            — sentence-transformers, fully offline, no API key needed.
                         Default model: BAAI/bge-m3 (supports Traditional Chinese).
                         Set LOCAL_EMBEDDING_MODEL in .env to override.
      openai           — OpenAIEmbeddings, model set by OPENAI_EMBEDDING_MODEL
                         Requires billing credits.
    """
    provider = os.getenv("EMBEDDING_PROVIDER", "google").lower()

    if provider == "google":
        api_key = os.getenv("GOOGLE_API_KEY")
        if not api_key:
            raise EnvironmentError("GOOGLE_API_KEY is not set in .env")
        model = os.getenv("GOOGLE_EMBEDDING_MODEL", "models/gemini-embedding-001")
        log.info("Embedding provider: Google Gemini (%s)", model)

        # Use google.genai (new SDK, replaces deprecated google.generativeai)
        import google.genai as genai
        from google.genai import types as genai_types

        client = genai.Client(api_key=api_key)

        class _GeminiEmbedder:
            """Minimal LangChain-compatible embedder using google.genai."""
            def __init__(self, model_name: str):
                self.model_name = model_name
                self._client = client

            def embed_documents(self, texts: list[str]) -> list[list[float]]:
                result = self._client.models.embed_content(
                    model=self.model_name,
                    contents=texts,
                    config=genai_types.EmbedContentConfig(task_type="RETRIEVAL_DOCUMENT"),
                )
                return [e.values for e in result.embeddings]

            def embed_query(self, text: str) -> list[float]:
                result = self._client.models.embed_content(
                    model=self.model_name,
                    contents=[text],
                    config=genai_types.EmbedContentConfig(task_type="RETRIEVAL_QUERY"),
                )
                return result.embeddings[0].values


        return _GeminiEmbedder(model)

    # --- Local sentence-transformers (no API key, fully offline) ---
    if provider == "local":
        try:
            from sentence_transformers import SentenceTransformer
        except ImportError:
            raise EnvironmentError(
                "sentence-transformers is not installed. "
                "Run: pip install sentence-transformers"
            )
        model_name = os.getenv("LOCAL_EMBEDDING_MODEL", "BAAI/bge-m3")
        log.info("Embedding provider: Local sentence-transformers (%s)", model_name)
        log.info("  First run will download the model (~570 MB). Subsequent runs use cache.")

        _model = SentenceTransformer(model_name)

        class _LocalEmbedder:
            """Minimal LangChain-compatible embedder using sentence-transformers."""
            def embed_documents(self, texts: list[str]) -> list[list[float]]:
                embeddings = _model.encode(
                    texts,
                    normalize_embeddings=True,
                    show_progress_bar=True,
                )
                return embeddings.tolist()

            def embed_query(self, text: str) -> list[float]:
                embedding = _model.encode(
                    [text],
                    normalize_embeddings=True,
                )
                return embedding[0].tolist()

        return _LocalEmbedder()

    # --- OpenAI fallback ---
    from langchain_openai import OpenAIEmbeddings
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise EnvironmentError("OPENAI_API_KEY is not set in .env")
    model = os.getenv("OPENAI_EMBEDDING_MODEL", "text-embedding-3-small")
    log.info("Embedding provider: OpenAI (%s)", model)
    return OpenAIEmbeddings(
        model=model,
        openai_api_key=api_key,
    )


# ---------------------------------------------------------------------------
# Document splitters
# ---------------------------------------------------------------------------

_CHUNK_SIZE    = 800   # characters — balances context and retrieval precision
_CHUNK_OVERLAP = 120   # overlap prevents context loss at chunk boundaries

def _split_markdown(text: str, source_name: str) -> list[dict[str, Any]]:
    """
    Split a Markdown regulation document.
    Strategy:
      1. MarkdownHeaderTextSplitter: preserve H1/H2/H3 as metadata.
      2. RecursiveCharacterTextSplitter: cap individual chunks at _CHUNK_SIZE.
    """
    from langchain_text_splitters import (
        MarkdownHeaderTextSplitter,
        RecursiveCharacterTextSplitter,
    )

    headers_to_split = [
        ("#",   "h1"),
        ("##",  "h2"),
        ("###", "h3"),
    ]
    header_splitter = MarkdownHeaderTextSplitter(
        headers_to_split_on=headers_to_split,
        strip_headers=False,
    )
    size_splitter = RecursiveCharacterTextSplitter(
        chunk_size=_CHUNK_SIZE,
        chunk_overlap=_CHUNK_OVERLAP,
        separators=["\n\n", "\n", "。", "；", " ", ""],
    )

    header_docs  = header_splitter.split_text(text)
    final_chunks = size_splitter.split_documents(header_docs)

    results = []
    for i, doc in enumerate(final_chunks):
        meta = {
            "source":    source_name,
            "file_type": "md",
            "chunk_idx": i,
        }
        # Carry forward Markdown header metadata (h1, h2, h3)
        meta.update({k: v for k, v in doc.metadata.items() if k in ("h1", "h2", "h3")})
        results.append({"text": doc.page_content, "metadata": meta})
    return results


def _split_text(text: str, source_name: str) -> list[dict[str, Any]]:
    """
    Split a plain-text regulation document using RecursiveCharacterTextSplitter.
    Separators are ordered for Traditional Chinese legal text conventions.
    """
    from langchain_text_splitters import RecursiveCharacterTextSplitter

    splitter = RecursiveCharacterTextSplitter(
        chunk_size=_CHUNK_SIZE,
        chunk_overlap=_CHUNK_OVERLAP,
        separators=["\n\n", "\n", "。", "；", "，", " ", ""],
    )
    chunks = splitter.split_text(text)
    return [
        {
            "text": chunk,
            "metadata": {
                "source":    source_name,
                "file_type": "txt",
                "chunk_idx": i,
            },
        }
        for i, chunk in enumerate(chunks)
    ]


def _split_pdf(filepath: Path, source_name: str) -> list[dict[str, Any]]:
    """
    Parse and split a PDF document using PyPDFLoader.
    Extracts text page by page, then chunks it while preserving the page number.
    """
    from langchain_community.document_loaders import PyPDFLoader
    from langchain_text_splitters import RecursiveCharacterTextSplitter

    loader = PyPDFLoader(str(filepath))
    docs = loader.load()

    splitter = RecursiveCharacterTextSplitter(
        chunk_size=_CHUNK_SIZE,
        chunk_overlap=_CHUNK_OVERLAP,
        separators=["\n\n", "\n", "。", "；", "，", " ", ""],
    )
    
    final_chunks = splitter.split_documents(docs)

    results = []
    for i, doc in enumerate(final_chunks):
        meta = {
            "source":    source_name,
            "file_type": "pdf",
            "chunk_idx": i,
            "page":      doc.metadata.get("page", 0)
        }
        results.append({"text": doc.page_content, "metadata": meta})
    return results


def split_document(filepath: Path) -> list[dict[str, Any]]:
    """Route to the correct splitter based on file extension."""
    source_name = filepath.stem   # e.g. 'taipei_zoning_regulations'
    
    if filepath.suffix.lower() == ".pdf":
        return _split_pdf(filepath, source_name)

    # For text-based formats
    text = filepath.read_text(encoding="utf-8")
    if not text.strip():
        log.warning("File is empty, skipping: %s", filepath.name)
        return []

    if filepath.suffix.lower() == ".md":
        return _split_markdown(text, source_name)
    return _split_text(text, source_name)


# ---------------------------------------------------------------------------
# Deterministic chunk ID
# ---------------------------------------------------------------------------

def _chunk_id(source_stem: str, chunk_idx: int, text: str) -> str:
    """
    Build a stable, unique ID for a chunk so that re-running the script
    performs an upsert (update existing) rather than inserting duplicates.
    Format: <stem>_<4-digit-idx>_<8-char-hash>
    """
    content_hash = hashlib.md5(text.encode()).hexdigest()[:8]
    return f"{source_stem}_{chunk_idx:04d}_{content_hash}"


# ---------------------------------------------------------------------------
# Ingestion pipeline
# ---------------------------------------------------------------------------

def ingest_file(
    filepath: Path,
    collection,
    embed_fn,
    *,
    batch_size: int = 50,
) -> int:
    """
    Split → embed → upsert one regulation file into ChromaDB.

    Returns the number of chunks upserted.
    """
    log.info("Processing: %s", filepath.name)
    chunks = split_document(filepath)
    if not chunks:
        return 0

    log.info("  Split into %d chunks. Embedding …", len(chunks))

    # Process in batches to avoid hitting OpenAI rate limits
    total_upserted = 0
    for batch_start in range(0, len(chunks), batch_size):
        batch = chunks[batch_start: batch_start + batch_size]

        texts     = [c["text"]     for c in batch]
        metadatas = [c["metadata"] for c in batch]
        ids       = [
            _chunk_id(
                c["metadata"]["source"],
                c["metadata"]["chunk_idx"],
                c["text"],
            )
            for c in batch
        ]

        # Embed via OpenAI (returns list[list[float]])
        embeddings = embed_fn.embed_documents(texts)

        collection.upsert(
            ids=ids,
            documents=texts,
            embeddings=embeddings,
            metadatas=metadatas,
        )
        total_upserted += len(batch)
        log.info(
            "  Upserted batch %d–%d (%d/%d chunks).",
            batch_start + 1,
            batch_start + len(batch),
            total_upserted,
            len(chunks),
        )

        # To respect free-tier API rate limits (e.g. Gemini 15 RPM)
        import time
        if os.getenv("EMBEDDING_PROVIDER", "google").lower() == "google":
            time.sleep(4)  # 4 seconds sleep = max 15 requests per minute

    log.info("  ✓ %s — %d chunks upserted.", filepath.name, total_upserted)
    return total_upserted


# ---------------------------------------------------------------------------
# Audit log → PostGIS spatial_metadata
# ---------------------------------------------------------------------------

def _log_to_spatial_metadata(
    filepath: Path,
    chunk_count: int,
    collection_name: str,
) -> None:
    """Write a RAG ingestion audit record to the PostGIS spatial_metadata table."""
    try:
        from sqlalchemy import create_engine, text as sqla_text

        user     = os.getenv("POSTGRES_USER",     "geouser")
        password = os.getenv("POSTGRES_PASSWORD", "geopassword")
        host     = os.getenv("POSTGRES_HOST",     "localhost")
        port     = os.getenv("POSTGRES_PORT",     "5433")
        db       = os.getenv("POSTGRES_DB",       "geodb")
        url      = f"postgresql+psycopg2://{user}:{password}@{host}:{port}/{db}"

        engine = create_engine(url, pool_pre_ping=True)
        with engine.begin() as conn:
            conn.execute(
                sqla_text("""
                    INSERT INTO spatial_metadata
                        (layer_name, source, import_file, row_count, notes)
                    VALUES
                        (:layer, :source, :import_file, :row_count, :notes)
                """),
                {
                    "layer":       "chroma_rag",
                    "source":      f"ChromaDB collection: {collection_name}",
                    "import_file": filepath.name,
                    "row_count":   chunk_count,
                    "notes":       f"{os.getenv('EMBEDDING_PROVIDER','google')}:{os.getenv('GOOGLE_EMBEDDING_MODEL','models/text-embedding-004')} | chunk_size={_CHUNK_SIZE}",
                },
            )
        log.info("Audit record written to spatial_metadata.")
    except Exception as exc:
        # Non-fatal: ChromaDB ingestion succeeded; just warn about audit log
        log.warning("Could not write to spatial_metadata (non-fatal): %s", exc)


# ---------------------------------------------------------------------------
# Entry points
# ---------------------------------------------------------------------------

def ingest_all(
    regulations_dir: Path,
    collection,
    embed_fn,
    collection_name: str,
) -> None:
    """Discover and ingest every .txt, .md, and .pdf file in the regulations directory."""
    files = sorted(
        list(regulations_dir.glob("*.txt")) +
        list(regulations_dir.glob("*.md")) +
        list(regulations_dir.glob("*.pdf"))
    )
    if not files:
        log.warning(
            "No .txt or .md files found in %s. "
            "Place your regulation documents there and re-run.",
            regulations_dir,
        )
        return

    log.info("Found %d regulation file(s) to ingest.", len(files))
    total_chunks = 0
    for fp in files:
        n = ingest_file(fp, collection, embed_fn)
        _log_to_spatial_metadata(fp, n, collection_name)
        total_chunks += n

    log.info(
        "All done. %d file(s) ingested, %d total chunks in ChromaDB.",
        len(files), total_chunks,
    )
    log.info("Final collection size: %d documents.", collection.count())


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Ingest urban regulation .txt/.md/.pdf files into ChromaDB for Geo-RAG."
    )
    parser.add_argument(
        "--file",
        type=str,
        default=None,
        help="Path to a single file to ingest (default: ingest all in data/regulations/).",
    )
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Drop and recreate the ChromaDB collection before ingesting.",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=50,
        help="Number of chunks per OpenAI embedding API call (default: 50).",
    )
    return parser.parse_args()


def main() -> None:
    args = _parse_args()

    try:
        collection = get_chroma_collection(reset=args.reset)
    except Exception as exc:
        log.error("Cannot connect to ChromaDB: %s", exc)
        sys.exit(1)

    try:
        embed_fn = get_embedding_function()
    except EnvironmentError as exc:
        log.error("%s", exc)
        sys.exit(1)

    collection_name = os.getenv("CHROMA_COLLECTION_REGULATIONS", "urban_regulations")

    if args.file:
        fp = Path(args.file)
        if not fp.exists():
            log.error("File not found: %s", fp)
            sys.exit(1)
        n = ingest_file(fp, collection, embed_fn, batch_size=args.batch_size)
        _log_to_spatial_metadata(fp, n, collection_name)
    else:
        REGULATIONS_DIR.mkdir(parents=True, exist_ok=True)
        ingest_all(REGULATIONS_DIR, collection, embed_fn, collection_name)


if __name__ == "__main__":
    main()

import os
import docx
import chromadb
from chromadb.utils import embedding_functions
from fastapi import APIRouter
import logging

router = APIRouter()
logger = logging.getLogger(__name__)

DB_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "chroma_db")
DOCX_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "專家資料庫.docx")

# Initialize ChromaDB client
client = chromadb.PersistentClient(path=DB_DIR)

# Use sentence-transformers for local embeddings
try:
    sentence_transformer_ef = embedding_functions.SentenceTransformerEmbeddingFunction(model_name="paraphrase-multilingual-MiniLM-L12-v2")
    collection = client.get_or_create_collection(name="regulations", embedding_function=sentence_transformer_ef)
    
    # Initialize data if empty
    if collection.count() == 0 and os.path.exists(DOCX_PATH):
        logger.info(f"Initializing ChromaDB from {DOCX_PATH}...")
        doc = docx.Document(DOCX_PATH)
        documents = []
        metadatas = []
        ids = []
        
        current_chunk = ""
        chunk_idx = 0
        for p in doc.paragraphs:
            text = p.text.strip()
            if not text:
                continue
            current_chunk += text + "\n"
            if len(current_chunk) > 300:
                documents.append(current_chunk)
                metadatas.append({"source": "專家資料庫.docx"})
                ids.append(f"chunk_{chunk_idx}")
                chunk_idx += 1
                current_chunk = ""
                
        if current_chunk:
            documents.append(current_chunk)
            metadatas.append({"source": "專家資料庫.docx"})
            ids.append(f"chunk_{chunk_idx}")
            
        if documents:
            collection.add(documents=documents, metadatas=metadatas, ids=ids)
            logger.info(f"Added {len(documents)} chunks to ChromaDB.")
except Exception as e:
    logger.error(f"Error initializing ChromaDB: {e}")
    collection = None

def retrieve_context_text(query: str, top_k: int = 3) -> str:
    """Retrieve top_k chunks for the given query."""
    if not collection:
        return "無法連線至法規知識庫。"
    
    try:
        results = collection.query(
            query_texts=[query],
            n_results=top_k
        )
        if results and results['documents'] and results['documents'][0]:
            return "\n\n".join(results['documents'][0])
        return "查無相關法規。"
    except Exception as e:
        logger.error(f"RAG Error: {e}")
        return "檢索法規時發生錯誤。"

@router.get("/search")
async def search_regulations(query: str):
    """API endpoint for UI to test RAG manually."""
    context = retrieve_context_text(query)
    return {
        "results": [{"title": "檢索結果", "snippet": context[:100] + "...", "tag": "專家資料庫"}],
        "summary": context
    }

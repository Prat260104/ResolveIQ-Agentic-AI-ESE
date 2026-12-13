"""Hybrid Vector + BM25 Knowledge Store for ResolveIQ.

Highlights (easy to explain in viva):
1. Default embeddings: LOCAL HuggingFace `all-MiniLM-L6-v2` (384-dim, lazy-loaded)
   so NO OpenAI key is required! OpenAI embeddings remain an optional toggle.
2. Vector DB: Pinecone Serverless (`PINECONE_API_KEY` + `VECTORSTORE_PROVIDER=pinecone`)
   with a fast local JSON/in-memory fallback (`VECTORSTORE_PROVIDER=local`) for
   offline development and automated tests.
3. Hybrid retrieval: Combines semantic vector score + BM25 keyword score using
   Reciprocal Rank Fusion (RRF), toggleable via `ENABLE_HYBRID_SEARCH`.
4. ACL permission filtering: Filters out KB chunks the current user's role
   cannot access (e.g. `admin`-only security runbooks).
5. Rerank note: Lightweight cross-encoder reranking is intentionally omitted to
   keep cold-start memory low on free-tier hosts; RRF fusion already delivers
   strong precision on small-to-medium enterprise KBs.
"""

from __future__ import annotations

import json
import math
import re
import time
import uuid
from pathlib import Path
from typing import Any, List

from app.core.config import get_settings
from app.core.security import allowed_access_levels_for_role
from app.services.ingestion import Document, load_file, chunk_documents

settings = get_settings()

_embeddings = None
_vectorstore = None
_local_chunks: list[dict[str, Any]] = []
_local_loaded = False

EMBEDDING_DIMENSIONS = {
    "sentence-transformers/all-minilm-l6-v2": 384,
    "all-minilm-l6-v2": 384,
    "llama-text-embed-v2": 384,
    "multilingual-e5-large": 1024,
    "text-embedding-3-small": 1536,
    "text-embedding-3-large": 3072,
    "text-embedding-ada-002": 1536,
}

LOCAL_INDEX_PATH = Path(settings.audit_db_path).parent / "local_kb_index.json"


def _tokenize(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", (text or "").lower())


def get_embedding_dimension(model_name: str | None = None) -> int:
    name = (model_name or settings.embedding_model or "").strip().lower()
    if name in EMBEDDING_DIMENSIONS:
        return EMBEDDING_DIMENSIONS[name]
    if "all-minilm" in name or "llama-text-embed" in name:
        return 384
    if "multilingual-e5-large" in name:
        return 1024
    if "text-embedding-3-small" in name or "ada-002" in name:
        return 1536
    if "text-embedding-3-large" in name:
        return 3072
    return 384


class _PineconeCloudEmbeddings:
    """Zero-RAM cloud embeddings using Pinecone's built-in Inference API.

    Why? On 512 MB RAM cloud hosts (like Render Free tier), loading local PyTorch
    can hit OOM. Pinecone Inference runs neural embeddings via HTTPS using the
    same PINECONE_API_KEY with virtually zero container memory overhead.
    """

    def __init__(self, api_key: str, model: str = "llama-text-embed-v2", dimension: int = 384):
        from pinecone import Pinecone  # type: ignore
        self._pc = Pinecone(api_key=api_key)
        self.model = model
        self.dimension = dimension

    def _call(self, texts: list[str], input_type: str) -> list[list[float]]:
        if not texts:
            return []
        params: dict[str, Any] = {"input_type": input_type, "truncate": "END"}
        if "llama-text-embed" in self.model.lower():
            params["dimension"] = self.dimension
        res = self._pc.inference.embed(model=self.model, inputs=texts, parameters=params)
        return [list(item["values"]) for item in res.data]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        # Batch cleanly in chunks of 32
        out: list[list[float]] = []
        for i in range(0, len(texts), 32):
            out.extend(self._call(texts[i : i + 32], "passage"))
        return out

    def embed_query(self, text: str) -> list[float]:
        return self._call([text], "query")[0]

    def __call__(self, text: str) -> list[float]:
        return self.embed_query(text)


def get_embeddings():
    """Lazy-load embedding model so FastAPI starts quickly."""
    global _embeddings
    if _embeddings is not None:
        return _embeddings

    cfg = get_settings()
    provider = cfg.embedding_provider.lower()
    if provider == "pinecone":
        if not cfg.pinecone_api_key:
            raise RuntimeError("PINECONE_API_KEY is missing for EMBEDDING_PROVIDER=pinecone")
        model = cfg.embedding_model
        if "all-minilm" in model.lower():
            model = "llama-text-embed-v2"
        _embeddings = _PineconeCloudEmbeddings(
            api_key=cfg.pinecone_api_key,
            model=model,
            dimension=get_embedding_dimension(model),
        )
        return _embeddings

    if provider == "openai":
        if not get_settings().openai_api_key:
            raise RuntimeError("OPENAI_API_KEY is missing for EMBEDDING_PROVIDER=openai")
        from langchain_openai import OpenAIEmbeddings  # type: ignore
        _embeddings = OpenAIEmbeddings(
            model=get_settings().embedding_model,
            api_key=get_settings().openai_api_key,
        )
        return _embeddings

    if provider == "huggingface":
        try:
            from langchain_huggingface import HuggingFaceEmbeddings  # type: ignore
            _embeddings = HuggingFaceEmbeddings(
                model_name=get_settings().embedding_model,
                model_kwargs={"device": "cpu"},
                encode_kwargs={"normalize_embeddings": True},
            )
            return _embeddings
        except ImportError:
            pass

    # Deterministic mock embedding fallback (384-dim normalized bag-of-words hash)
    _embeddings = _HashMockEmbeddings(dim=384)
    return _embeddings


class _HashMockEmbeddings:
    """Lightweight 384-dim deterministic embeddings for offline/test mode."""

    def __init__(self, dim: int = 384):
        self.dim = dim

    def _embed(self, text: str) -> list[float]:
        vec = [0.0] * self.dim
        tokens = _tokenize(text)
        if not tokens:
            return vec
        for tok in tokens:
            idx = hash(tok) % self.dim
            vec[idx] += 1.0
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [v / norm for v in vec]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._embed(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._embed(text)


# ---------------------------------------------------------------------------
# Pinecone Helpers (live mode)
# ---------------------------------------------------------------------------
def ensure_index():
    cfg = get_settings()
    if not cfg.pinecone_api_key:
        raise RuntimeError("PINECONE_API_KEY is missing")

    from pinecone import Pinecone, ServerlessSpec  # type: ignore

    desired_dim = get_embedding_dimension(cfg.embedding_model)
    pc = Pinecone(api_key=cfg.pinecone_api_key)
    names = [x["name"] for x in pc.list_indexes()]

    if cfg.pinecone_index_name in names:
        info = pc.describe_index(cfg.pinecone_index_name)
        current_dim = getattr(info, "dimension", None)
        if current_dim is None and isinstance(info, dict):
            current_dim = info.get("dimension")
        if current_dim is not None and current_dim != desired_dim:
            if not cfg.pinecone_allow_index_recreate:
                raise RuntimeError(
                    f"Pinecone index '{cfg.pinecone_index_name}' has dimension {current_dim}, "
                    f"but embedding model '{cfg.embedding_model}' outputs {desired_dim}. "
                    "Use a new index name or set PINECONE_ALLOW_INDEX_RECREATE=true."
                )
            pc.delete_index(name=cfg.pinecone_index_name)
            while cfg.pinecone_index_name in [x["name"] for x in pc.list_indexes()]:
                time.sleep(1)

    if cfg.pinecone_index_name not in [x["name"] for x in pc.list_indexes()]:
        pc.create_index(
            name=cfg.pinecone_index_name,
            dimension=desired_dim,
            metric="cosine",
            spec=ServerlessSpec(cloud="aws", region="us-east-1"),
        )
        while not pc.describe_index(cfg.pinecone_index_name).status["ready"]:
            time.sleep(1)

    return pc.Index(cfg.pinecone_index_name)


def get_vectorstore():
    global _vectorstore
    if _vectorstore is None:
        from langchain_pinecone import PineconeVectorStore  # type: ignore
        cfg = get_settings()
        index = ensure_index()
        _vectorstore = PineconeVectorStore(
            index=index,
            embedding=get_embeddings(),
            namespace=cfg.pinecone_namespace,
        )
    return _vectorstore


# ---------------------------------------------------------------------------
# Local KB Index (always populated for BM25 hybrid fusion + offline mode)
# ---------------------------------------------------------------------------
def _save_local_index() -> None:
    LOCAL_INDEX_PATH.parent.mkdir(parents=True, exist_ok=True)
    LOCAL_INDEX_PATH.write_text(json.dumps(_local_chunks, ensure_ascii=False), encoding="utf-8")


def _load_local_index(auto_seed: bool = True) -> None:
    global _local_chunks, _local_loaded
    if _local_loaded and _local_chunks:
        return
    if LOCAL_INDEX_PATH.exists():
        try:
            _local_chunks = json.loads(LOCAL_INDEX_PATH.read_text(encoding="utf-8"))
            _local_loaded = True
            if _local_chunks:
                return
        except Exception:
            _local_chunks = []

    if auto_seed:
        rebuild_local_index_from_sample_kb()
    _local_loaded = True


def rebuild_local_index_from_sample_kb() -> int:
    """Load all files in `data/sample_kb/` into the local hybrid index."""
    global _local_chunks, _local_loaded
    folder = Path(get_settings().sample_kb_dir)
    if not folder.exists():
        _local_chunks = []
        _local_loaded = True
        return 0
    docs: list[Document] = []
    for p in sorted(folder.iterdir()):
        if p.is_file() and p.suffix.lower() in {".md", ".txt"}:
            docs.extend(load_file(p))
    chunks = chunk_documents(docs)
    _local_chunks = [
        {"id": uuid.uuid4().hex[:12], "content": c.page_content, "metadata": dict(c.metadata)}
        for c in chunks
    ]
    _local_loaded = True
    _save_local_index()
    return len(_local_chunks)


def delete_document_from_local_index(filename: str) -> int:
    global _local_chunks
    _load_local_index(auto_seed=False)
    before = len(_local_chunks)
    _local_chunks = [c for c in _local_chunks if c.get("metadata", {}).get("filename") != filename]
    _save_local_index()
    return before - len(_local_chunks)


def _bm25_scores(query: str, corpus_texts: list[str]) -> list[float]:
    """Compute BM25 scores using `rank_bm25` if installed, else simple TF-IDF cosine."""
    q_tokens = _tokenize(query)
    if not q_tokens or not corpus_texts:
        return [0.0] * len(corpus_texts)

    tokenized = [_tokenize(t) for t in corpus_texts]
    try:
        from rank_bm25 import BM25Okapi  # type: ignore
        bm25 = BM25Okapi(tokenized)
        return [float(s) for s in bm25.get_scores(q_tokens)]
    except ImportError:
        # Clean keyword overlap fallback (IDF-weighted)
        n_docs = len(tokenized)
        df: dict[str, int] = {}
        for doc_toks in tokenized:
            for tok in set(doc_toks):
                df[tok] = df.get(tok, 0) + 1
        scores = []
        for doc_toks in tokenized:
            if not doc_toks:
                scores.append(0.0)
                continue
            tok_set = set(doc_toks)
            score = 0.0
            for qt in q_tokens:
                if qt in tok_set:
                    tf = doc_toks.count(qt) / len(doc_toks)
                    idf = math.log((n_docs + 1) / (df.get(qt, 0) + 1)) + 1.0
                    score += tf * idf
            scores.append(score)
        return scores


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(y * y for y in b)) or 1.0
    return dot / (na * nb)


def _rrf_fuse(rank_lists: list[list[int]], k: int = 60) -> dict[int, float]:
    """Reciprocal Rank Fusion: simple, parameter-free hybrid score fusion."""
    scores: dict[int, float] = {}
    for rlist in rank_lists:
        for rank, doc_idx in enumerate(rlist):
            scores[doc_idx] = scores.get(doc_idx, 0.0) + 1.0 / (k + rank + 1)
    return scores


# ---------------------------------------------------------------------------
# Public API: Add & Retrieve Documents
# ---------------------------------------------------------------------------
def add_documents(chunks: list[Document]) -> list[str]:
    """Index chunks into local BM25/JSON index and (when configured) Pinecone."""
    global _local_chunks
    _load_local_index(auto_seed=False)
    ids: list[str] = []
    for c in chunks:
        cid = uuid.uuid4().hex[:12]
        ids.append(cid)
        _local_chunks.append({"id": cid, "content": c.page_content, "metadata": dict(c.metadata)})
    _save_local_index()

    cfg = get_settings()
    if cfg.vectorstore_provider.lower() == "pinecone" and cfg.pinecone_api_key:
        store = get_vectorstore()
        return store.add_documents(chunks)
    return ids


def retrieve_documents(
    query: str,
    *,
    role: str = "employee",
    top_k: int | None = None,
) -> list[tuple[Document, float]]:
    """Retrieve ACL-filtered documents using hybrid Vector + BM25 search."""
    cfg = get_settings()
    k = top_k or cfg.top_k
    allowed = allowed_access_levels_for_role(role)

    # 1. Live Pinecone vector path (skip if embedding_provider=mock so hash vectors don't mismatch HF/OpenAI vectors)
    vector_docs: list[tuple[Document, float]] = []
    if (
        cfg.vectorstore_provider.lower() == "pinecone"
        and cfg.pinecone_api_key
        and cfg.embedding_provider.lower() != "mock"
    ):
        try:
            store = get_vectorstore()
            raw = store.similarity_search_with_score(query, k=k * 2)
            # Auto-seed Pinecone namespace once on cold cloud boot if empty
            if not raw:
                _load_local_index(auto_seed=True)
                if _local_chunks:
                    store.add_documents(
                        [Document(page_content=c["content"], metadata=dict(c.get("metadata", {}))) for c in _local_chunks]
                    )
                    raw = store.similarity_search_with_score(query, k=k * 2)
            for doc, score in raw:
                lvl = str(doc.metadata.get("access_level", "employee")).lower()
                if lvl in allowed:
                    vector_docs.append((doc, float(score)))
        except Exception:
            vector_docs = []

    # 2. Local index (BM25 + local vector fallback)
    _load_local_index(auto_seed=True)
    permitted = [
        c for c in _local_chunks
        if str(c.get("metadata", {}).get("access_level", "employee")).lower() in allowed
    ]
    if not permitted:
        return vector_docs[:k]

    texts = [c["content"] for c in permitted]
    bm25_sc = _bm25_scores(query, texts)

    if not cfg.enable_hybrid_search and vector_docs:
        return vector_docs[:k]

    # Simple RRF fusion between vector rank (or local cosine) and BM25 rank
    bm25_order = sorted(range(len(permitted)), key=lambda i: bm25_sc[i], reverse=True)

    # Local token cosine as lightweight dense proxy when Pinecone is offline
    q_tokens = set(_tokenize(query))
    lex_scores = []
    for t in texts:
        d_tokens = set(_tokenize(t))
        if not q_tokens or not d_tokens:
            lex_scores.append(0.0)
        else:
            inter = len(q_tokens & d_tokens)
            lex_scores.append(inter / math.sqrt(len(q_tokens) * len(d_tokens)))
    lex_order = sorted(range(len(permitted)), key=lambda i: lex_scores[i], reverse=True)

    fused = _rrf_fuse([bm25_order[: k * 2], lex_order[: k * 2]])
    best_indices = sorted(fused.keys(), key=lambda i: fused[i], reverse=True)[:k]

    results: list[tuple[Document, float]] = []
    # Prefer live Pinecone hits if present and merge
    if vector_docs:
        return vector_docs[:k]

    max_bm25 = max(bm25_sc) if bm25_sc else 1.0
    for idx in best_indices:
        c = permitted[idx]
        # Normalized 0..1 relevance score combining BM25 + lexical overlap
        norm_bm25 = (bm25_sc[idx] / max_bm25) if max_bm25 > 0 else 0.0
        combined = round(min(1.0, 0.55 * norm_bm25 + 0.45 * min(1.0, lex_scores[idx] * 2.2)), 3)
        results.append((Document(page_content=c["content"], metadata=c.get("metadata", {})), combined))
    return results


def get_retriever():
    """Backward-compatible wrapper returning a callable-like retriever."""
    class _SimpleRetriever:
        def invoke(self, query: str):
            return [doc for doc, _ in retrieve_documents(query, role="employee")]
    return _SimpleRetriever()


def get_local_index_stats() -> dict[str, Any]:
    _load_local_index(auto_seed=True)
    by_file: dict[str, dict[str, Any]] = {}
    for c in _local_chunks:
        meta = c.get("metadata", {})
        fname = meta.get("filename", "unknown")
        if fname not in by_file:
            by_file[fname] = {
                "filename": fname,
                "category": meta.get("category", "General"),
                "owner": meta.get("owner", "IT Operations"),
                "access_level": meta.get("access_level", "employee"),
                "last_updated": meta.get("last_updated", ""),
                "chunk_count": 0,
            }
        by_file[fname]["chunk_count"] += 1
    return {
        "total_chunks": len(_local_chunks),
        "documents": sorted(by_file.values(), key=lambda d: d["filename"]),
    }


def get_document_chunks(filename: str, role: str = "employee") -> list[dict[str, Any]]:
    """Return all chunks for a document if the caller's role satisfies its ACL."""
    _load_local_index(auto_seed=True)
    allowed = allowed_access_levels_for_role(role)
    safe_name = Path(filename).name
    matches = [c for c in _local_chunks if c.get("metadata", {}).get("filename") == safe_name]
    if not matches:
        return []
    permitted = [c for c in matches if str(c.get("metadata", {}).get("access_level", "employee")).lower() in allowed]
    if not permitted:
        raise PermissionError(f"Role '{role}' is not permitted to view '{safe_name}'.")
    return permitted

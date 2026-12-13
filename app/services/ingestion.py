"""Document ingestion with YAML-style metadata extraction and recursive chunking."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Iterable

from app.core.config import get_settings

SUPPORTED = {".pdf", ".txt", ".md", ".docx"}

try:
    from langchain_core.documents import Document  # type: ignore
except ImportError:  # pragma: no cover - lightweight fallback when langchain is not installed
    class Document:  # type: ignore
        def __init__(self, page_content: str, metadata: dict | None = None):
            self.page_content = page_content
            self.metadata = metadata or {}


def _parse_frontmatter(text: str) -> tuple[dict, str]:
    """Parse optional YAML frontmatter (`--- ... ---`) from Markdown/TXT KB files."""
    if not text.startswith("---"):
        return {}, text
    parts = text.split("---", 2)
    if len(parts) < 3:
        return {}, text
    meta: dict[str, str] = {}
    for line in parts[1].splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            meta[k.strip().lower()] = v.strip().strip('"').strip("'")
    return meta, parts[2].lstrip()


def _detect_section(chunk_text: str) -> str:
    """Grab the first markdown heading inside a chunk for cleaner citations."""
    for line in chunk_text.splitlines():
        m = re.match(r"^#{1,3}\s+(.+)$", line.strip())
        if m:
            return m.group(1).strip()[:80]
    return "General"


def load_file(path: Path, extra_metadata: dict | None = None) -> list[Document]:
    suffix = path.suffix.lower()
    extra = extra_metadata or {}
    docs: list[Document] = []

    if suffix == ".pdf":
        from langchain_community.document_loaders import PyPDFLoader  # type: ignore
        docs = PyPDFLoader(str(path)).load()
    elif suffix in {".txt", ".md"}:
        raw = path.read_text(encoding="utf-8", errors="ignore")
        fm, body = _parse_frontmatter(raw)
        meta = {
            "source": str(path),
            "filename": path.name,
            "category": fm.get("category", extra.get("category", "General")),
            "owner": fm.get("owner", extra.get("owner", "IT Operations")),
            "last_updated": fm.get("last_updated", extra.get("last_updated", "2026-01-01")),
            "access_level": fm.get("access_level", extra.get("access_level", "employee")),
            **extra,
        }
        docs = [Document(page_content=body, metadata=meta)]
    elif suffix == ".docx":
        from docx import Document as DocxDocument  # type: ignore
        doc = DocxDocument(str(path))
        text = "\n".join(p.text for p in doc.paragraphs if p.text.strip())
        docs = [Document(page_content=text, metadata={"source": str(path), "filename": path.name, **extra})]
    else:
        raise ValueError(f"Unsupported file type: {suffix}")

    for d in docs:
        d.metadata.setdefault("filename", path.name)
        d.metadata.setdefault("category", extra.get("category", "General"))
        d.metadata.setdefault("owner", extra.get("owner", "IT Operations"))
        d.metadata.setdefault("access_level", extra.get("access_level", "employee"))
    return docs


def chunk_documents(docs: Iterable[Document]) -> list[Document]:
    settings = get_settings()
    doc_list = list(docs)
    try:
        from langchain_text_splitters import RecursiveCharacterTextSplitter  # type: ignore
        splitter = RecursiveCharacterTextSplitter(
            chunk_size=settings.chunk_size,
            chunk_overlap=settings.chunk_overlap,
            add_start_index=True,
        )
        chunks = splitter.split_documents(doc_list)
    except ImportError:
        # Clean stdlib paragraph/window splitter fallback (zero external deps)
        chunks = []
        size = settings.chunk_size
        overlap = settings.chunk_overlap
        for d in doc_list:
            text = d.page_content
            start = 0
            while start < len(text):
                end = start + size
                slice_text = text[start:end].strip()
                if slice_text:
                    meta = dict(d.metadata)
                    meta["start_index"] = start
                    chunks.append(Document(page_content=slice_text, metadata=meta))
                if end >= len(text):
                    break
                start = max(end - overlap, start + 1)

    for idx, ch in enumerate(chunks):
        ch.metadata.setdefault("chunk_index", idx)
        ch.metadata["section"] = _detect_section(ch.page_content)
    return chunks

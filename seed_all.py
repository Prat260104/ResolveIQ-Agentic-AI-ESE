"""One-command setup script for ResolveIQ.

Run: `python seed_all.py`
Sets up:
  1. SQLite database schema
  2. Demo users (employee, it_agent, admin)
  3. 10 realistic enterprise IT tickets
  4. Sample KB indexed into local BM25/JSON index (and Pinecone if configured)
"""

from pathlib import Path
from app.core.config import get_settings
from app.db.database import init_db, seed_default_users
from app.rag.vectorstore import add_documents, rebuild_local_index_from_sample_kb
from app.services.ingestion import chunk_documents, load_file
from app.services.tickets import seed_default_tickets


def main() -> None:
    cfg = get_settings()
    print(f"=== Seeding {cfg.app_name} ===")

    init_db()
    seed_default_users()
    seed_default_tickets()
    print("[OK] SQLite tables, 3 demo users, and 10 seed tickets ready.")

    local_chunks = rebuild_local_index_from_sample_kb()
    print(f"[OK] Local hybrid KB index built: {local_chunks} chunks from {cfg.sample_kb_dir}.")

    if cfg.vectorstore_provider.lower() == "pinecone" and cfg.pinecone_api_key:
        folder = Path(cfg.sample_kb_dir)
        docs = []
        for p in sorted(folder.iterdir()):
            if p.is_file() and p.suffix.lower() in {".md", ".txt"}:
                docs.extend(load_file(p))
        chunks = chunk_documents(docs)
        ids = add_documents(chunks)
        print(f"[OK] Pinecone index updated: {len(ids)} vectors.")
    else:
        print("[SKIP] Pinecone not configured; running on local hybrid index (BM25 + vector fallback).")

    print("\nDemo accounts:")
    print("  - employee : alex.employee / demo123")
    print("  - it_agent : priya.agent   / agent123")
    print("  - admin    : admin.sam     / admin123")
    print(f"\nStart server: python run.py  ->  http://127.0.0.1:{cfg.port}")


if __name__ == "__main__":
    main()

"""Central application configuration loaded from environment / .env file.

Why pydantic-settings?
- Gives typed defaults, validation, and automatic .env loading in one place.
- Every module imports `get_settings()` instead of reading `os.getenv` directly,
  which makes configuration easy to inspect and explain during the viva.
"""

from functools import lru_cache
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    # Branding & runtime
    app_name: str = "ResolveIQ"
    app_tagline: str = "Grounded answers. Governed actions. Faster resolution."
    app_env: str = "development"
    port: int = 8080

    # Provider toggles (makes offline dev, testing, and viva demos reliable)
    llm_provider: str = "groq"  # groq | openai | mock
    embedding_provider: str = "huggingface"  # huggingface | openai | mock
    vectorstore_provider: str = "pinecone"  # pinecone | local
    enable_hybrid_search: bool = True
    enable_web_search: bool = True

    # LLM API keys & models
    groq_api_key: str = ""
    groq_model: str = "openai/gpt-oss-20b"
    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"

    # Web search
    tavily_api_key: str = ""

    # Vector DB (Pinecone)
    pinecone_api_key: str = ""
    pinecone_index_name: str = "resolveiq-it-kb"
    pinecone_namespace: str = "company-it-kb"
    # Safety: never silently delete a populated index unless explicitly allowed
    pinecone_allow_index_recreate: bool = False

    # Embeddings: default to local HuggingFace 384-dim so no OpenAI key is needed
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"

    # RAG tuning
    top_k: int = 4
    max_retries: int = 1
    confidence_threshold: float = 0.55
    chunk_size: int = 900
    chunk_overlap: int = 120

    # Security & Auth
    jwt_secret: str = "dev-only-change-jwt-secret-in-production"
    jwt_expire_hours: int = 24
    admin_api_key: str = "change-me-in-production"
    rate_limit_per_minute: int = 30
    max_input_length: int = 3000
    max_upload_mb: int = 10

    # Local paths
    audit_db_path: str = str(BASE_DIR / "data" / "resolveiq.db")
    upload_dir: str = str(BASE_DIR / "uploads")
    sample_kb_dir: str = str(BASE_DIR / "data" / "sample_kb")

    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    """Return a cached singleton Settings object."""
    return Settings()

"""Pytest configuration: force deterministic offline mock/local providers during unit tests."""

import os

os.environ["LLM_PROVIDER"] = "mock"
os.environ["EMBEDDING_PROVIDER"] = "mock"
os.environ["VECTORSTORE_PROVIDER"] = "local"

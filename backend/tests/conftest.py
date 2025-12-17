"""Test fixtures and configuration."""

import os
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import app


@pytest.fixture
def test_settings():
    """Create test settings."""
    return Settings(
        HF_API_TOKEN="test_token",
        HF_LLM_MODEL="test/model",
        HF_EMBEDDING_MODEL="test/embedding",
        QDRANT_URL="http://localhost:6333",
        JWT_SECRET="test_secret_key_for_testing",
        UPLOAD_DIR="./test_uploads",
        DEBUG=True,
    )


@pytest.fixture
def client():
    """Create test client."""
    with TestClient(app) as c:
        yield c


@pytest.fixture
def mock_embedding_service(test_settings):
    """Create mock embedding service."""
    from app.services.embeddings import EmbeddingService
    
    service = MagicMock(spec=EmbeddingService)
    service.vector_size = 384
    service.embed_text = MagicMock(return_value=[0.1] * 384)
    service.embed_batch = MagicMock(return_value=[[0.1] * 384, [0.2] * 384])
    
    return service


@pytest.fixture
def mock_vectordb_service(test_settings, mock_embedding_service):
    """Create mock vector DB service."""
    from app.services.vectordb import VectorDBService
    from app.models import SearchResult
    
    service = MagicMock(spec=VectorDBService)
    service.create_collection = MagicMock(return_value=True)
    service.add_documents = MagicMock(return_value=["doc1", "doc2"])
    service.search = MagicMock(return_value=[
        SearchResult(
            id="doc1",
            score=0.9,
            text="Test document 1",
            metadata={"filename": "test.txt"},
        )
    ])
    
    return service


@pytest.fixture
def mock_llm_service(test_settings):
    """Create mock LLM service."""
    from app.services.llm import LLMService
    
    async def mock_generate(*args, **kwargs):
        yield 'data: {"chunk": "Test response"}\n\n'
        yield 'data: {"done": true}\n\n'
    
    service = MagicMock(spec=LLMService)
    service.generate_response = mock_generate
    
    return service


@pytest.fixture
def mock_ingestion_service(test_settings, mock_embedding_service, mock_vectordb_service):
    """Create mock ingestion service."""
    from app.services.ingestion import IngestionService
    
    service = MagicMock(spec=IngestionService)
    service.extract_text_from_file = MagicMock(return_value="Test content")
    service.chunk_text = MagicMock(return_value=["chunk1", "chunk2"])
    service.process_document = MagicMock(return_value=2)
    
    return service


@pytest.fixture(autouse=True)
def cleanup_test_files():
    """Clean up test files after each test."""
    yield
    
    # Clean up test uploads directory
    import shutil
    if os.path.exists("./test_uploads"):
        shutil.rmtree("./test_uploads")

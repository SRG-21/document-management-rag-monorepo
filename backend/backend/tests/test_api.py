"""Tests for API endpoints."""

import io
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import chat, upload
from app.config import get_settings
from app.main import app as main_app


class TestHealthEndpoints:
    """Test health check endpoints."""

    def test_root_health(self, client):
        """Test root endpoint."""
        response = client.get("/")
        
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "healthy"
        assert "version" in data

    def test_health_endpoint(self, client):
        """Test /health endpoint."""
        response = client.get("/health")
        
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "healthy"

    def test_upload_health(self, client):
        """Test upload health endpoint."""
        response = client.get("/api/upload/health")
        
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "healthy"

    def test_chat_health(self, client):
        """Test chat health endpoint."""
        response = client.get("/api/chat/health")
        
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "healthy"


class TestUploadEndpoint:
    """Test upload endpoint."""

    @patch("app.api.upload.IngestionService")
    async def test_upload_file_success(self, mock_ingestion_class, client):
        """Test successful file upload."""
        # Mock the ingestion service
        mock_service = AsyncMock()
        mock_service.process_document = AsyncMock(return_value=5)
        mock_ingestion_class.return_value = mock_service
        
        # Create test file
        test_file = io.BytesIO(b"Test file content")
        
        response = client.post(
            "/api/upload/",
            files={"file": ("test.txt", test_file, "text/plain")},
        )
        
        assert response.status_code == 200
        data = response.json()
        assert data["filename"] == "test.txt"
        assert data["status"] in ["completed", "processing"]

    def test_upload_invalid_extension(self, client):
        """Test upload with invalid file extension."""
        test_file = io.BytesIO(b"Test content")
        
        response = client.post(
            "/api/upload/",
            files={"file": ("test.exe", test_file, "application/octet-stream")},
        )
        
        assert response.status_code == 400
        assert "not allowed" in response.json()["detail"]

    def test_upload_no_filename(self, client):
        """Test upload without filename."""
        test_file = io.BytesIO(b"Test content")
        
        response = client.post(
            "/api/upload/",
            files={"file": ("", test_file, "text/plain")},
        )
        
        assert response.status_code == 400


class TestChatEndpoint:
    """Test chat endpoint."""

    @patch("app.api.chat.LLMService")
    @patch("app.api.chat.VectorDBService")
    @patch("app.api.chat.EmbeddingService")
    async def test_chat_with_context(
        self, 
        mock_embed_class,
        mock_vectordb_class,
        mock_llm_class,
        client
    ):
        """Test chat with context retrieval."""
        # Mock services
        mock_embed = AsyncMock()
        mock_embed.embed_text = AsyncMock(return_value=[0.1] * 384)
        mock_embed_class.return_value = mock_embed
        
        from app.models import SearchResult
        mock_vectordb = MagicMock()
        mock_vectordb.search = MagicMock(return_value=[
            SearchResult(
                id="doc1",
                score=0.9,
                text="Context document",
                metadata={},
            )
        ])
        mock_vectordb_class.return_value = mock_vectordb
        
        async def mock_generate(*args, **kwargs):
            yield 'data: {"chunk": "Response"}\n\n'
            yield 'data: {"done": true}\n\n'
        
        mock_llm = MagicMock()
        mock_llm.generate_response = mock_generate
        mock_llm_class.return_value = mock_llm
        
        # Make request
        response = client.post(
            "/api/chat/",
            json={
                "query": "Test query",
                "use_context": True,
                "max_tokens": 512,
            },
        )
        
        assert response.status_code == 200

    def test_chat_missing_query(self, client):
        """Test chat without query."""
        response = client.post(
            "/api/chat/",
            json={},
        )
        
        assert response.status_code == 422  # Validation error

    def test_chat_empty_query(self, client):
        """Test chat with empty query."""
        response = client.post(
            "/api/chat/",
            json={"query": ""},
        )
        
        assert response.status_code == 422  # Validation error

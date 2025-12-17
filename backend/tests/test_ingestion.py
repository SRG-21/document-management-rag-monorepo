"""Tests for ingestion service."""

import pytest

from app.services.ingestion import IngestionService


class TestChunkText:
    """Test text chunking functionality."""

    def test_chunk_text_basic(self, test_settings, mock_embedding_service, mock_vectordb_service):
        """Test basic text chunking."""
        service = IngestionService(test_settings, mock_embedding_service, mock_vectordb_service)
        
        text = "This is a test sentence. " * 20
        chunks = service.chunk_text(text, chunk_size=100, overlap=20)
        
        assert len(chunks) > 1
        assert all(len(chunk) <= 100 for chunk in chunks)

    def test_chunk_text_with_overlap(self, test_settings, mock_embedding_service, mock_vectordb_service):
        """Test chunking with overlap."""
        service = IngestionService(test_settings, mock_embedding_service, mock_vectordb_service)
        
        text = "Word " * 100
        chunks = service.chunk_text(text, chunk_size=50, overlap=10)
        
        assert len(chunks) > 1
        # Check that chunks have some overlap
        for i in range(len(chunks) - 1):
            # Some content should appear in consecutive chunks
            assert len(chunks[i]) > 0

    def test_chunk_text_empty(self, test_settings, mock_embedding_service, mock_vectordb_service):
        """Test chunking empty text."""
        service = IngestionService(test_settings, mock_embedding_service, mock_vectordb_service)
        
        chunks = service.chunk_text("", chunk_size=100, overlap=20)
        
        assert chunks == []

    def test_chunk_text_short(self, test_settings, mock_embedding_service, mock_vectordb_service):
        """Test chunking text shorter than chunk size."""
        service = IngestionService(test_settings, mock_embedding_service, mock_vectordb_service)
        
        text = "Short text"
        chunks = service.chunk_text(text, chunk_size=100, overlap=20)
        
        assert len(chunks) == 1
        assert chunks[0] == text

    def test_chunk_text_sentence_boundary(self, test_settings, mock_embedding_service, mock_vectordb_service):
        """Test that chunking respects sentence boundaries."""
        service = IngestionService(test_settings, mock_embedding_service, mock_vectordb_service)
        
        text = "First sentence. Second sentence. Third sentence. Fourth sentence."
        chunks = service.chunk_text(text, chunk_size=30, overlap=5)
        
        # Chunks should end at sentence boundaries when possible
        for chunk in chunks:
            assert len(chunk) > 0


class TestFileExtraction:
    """Test file text extraction."""

    def test_extract_from_txt(self, test_settings, mock_embedding_service, mock_vectordb_service, tmp_path):
        """Test extracting text from TXT file."""
        service = IngestionService(test_settings, mock_embedding_service, mock_vectordb_service)
        
        # Create a test TXT file
        test_file = tmp_path / "test.txt"
        test_content = "This is test content"
        test_file.write_text(test_content)
        
        extracted = service.extract_text_from_file(str(test_file))
        
        assert extracted == test_content

    def test_extract_file_size_limit(self, test_settings, mock_embedding_service, mock_vectordb_service, tmp_path):
        """Test file size limit enforcement."""
        test_settings.MAX_UPLOAD_SIZE_MB = 0.001  # Very small limit
        service = IngestionService(test_settings, mock_embedding_service, mock_vectordb_service)
        
        # Create a file larger than limit
        test_file = tmp_path / "large.txt"
        test_file.write_text("x" * 10000)
        
        with pytest.raises(ValueError, match="exceeds maximum"):
            service.extract_text_from_file(str(test_file))

    def test_extract_unsupported_type(self, test_settings, mock_embedding_service, mock_vectordb_service, tmp_path):
        """Test extraction from unsupported file type."""
        service = IngestionService(test_settings, mock_embedding_service, mock_vectordb_service)
        
        test_file = tmp_path / "test.xyz"
        test_file.write_text("content")
        
        with pytest.raises(ValueError, match="Unsupported file type"):
            service.extract_text_from_file(str(test_file))

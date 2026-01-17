"""Tests for embedding service."""

import pytest

from app.services.embeddings import EmbeddingService


class TestEmbeddingService:
    """Test embedding service functionality."""

    @pytest.mark.asyncio
    async def test_cache_key_generation(self, test_settings):
        """Test cache key generation."""
        service = EmbeddingService(test_settings)
        
        key1 = service._get_cache_key("test text")
        key2 = service._get_cache_key("test text")
        key3 = service._get_cache_key("different text")
        
        assert key1 == key2
        assert key1 != key3

    @pytest.mark.asyncio
    async def test_cache_clearing(self, test_settings):
        """Test cache clearing."""
        service = EmbeddingService(test_settings)
        
        # Add items to cache
        service._cache["key1"] = [0.1, 0.2, 0.3]
        service._cache["key2"] = [0.4, 0.5, 0.6]
        
        assert len(service._cache) == 2
        
        service.clear_cache()
        
        assert len(service._cache) == 0

    def test_vector_size_property(self, test_settings):
        """Test vector size property."""
        service = EmbeddingService(test_settings)
        
        assert service.vector_size is None
        
        service._vector_size = 384
        
        assert service.vector_size == 384

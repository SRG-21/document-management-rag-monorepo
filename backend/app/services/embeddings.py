"""Embedding service using Hugging Face Inference API."""

import asyncio
import hashlib
import logging
import time
from functools import lru_cache
from typing import List, Optional

import anyio
import numpy as np
from huggingface_hub import InferenceClient
from huggingface_hub.utils import HfHubHTTPError

from app.config import Settings

logger = logging.getLogger(__name__)


class EmbeddingService:
    """Service for generating text embeddings using Hugging Face API."""

    def __init__(self, settings: Settings):
        """Initialize the embedding service.
        
        Args:
            settings: Application settings
        """
        self.settings = settings
        self.model_name = settings.HF_EMBEDDING_MODEL
        # Use default base_url (newer versions use https://api-inference.huggingface.co/models)
        self.client = InferenceClient(
            token=settings.HF_API_TOKEN,
            timeout=settings.HF_API_TIMEOUT,
        )
        self._vector_size: Optional[int] = None
        self.max_retries = settings.HF_MAX_RETRIES
        self.retry_delay = settings.HF_RETRY_DELAY
        
        # Cache for embeddings
        self._cache: dict[str, List[float]] = {}
        self._cache_max_size = settings.EMBEDDING_CACHE_SIZE

    @property
    def vector_size(self) -> Optional[int]:
        """Get the embedding vector size.
        
        Returns:
            Vector dimension or None if not yet determined
        """
        return self._vector_size

    def _get_cache_key(self, text: str) -> str:
        """Generate cache key for text.
        
        Args:
            text: Input text
            
        Returns:
            Cache key hash
        """
        return hashlib.sha256(
            f"{self.model_name}:{text}".encode()
        ).hexdigest()

    def _blocking_embed(self, text: str) -> List[float]:
        """Blocking call to generate embedding.
        
        Args:
            text: Text to embed
            
        Returns:
            Embedding vector
            
        Raises:
            Exception: If embedding generation fails after retries
        """
        for attempt in range(self.max_retries):
            try:
                # Use feature_extraction endpoint for embeddings
                result = self.client.feature_extraction(text)
                
                # Handle different response formats
                if isinstance(result, np.ndarray):
                    # Numpy array format (newer huggingface-hub versions)
                    if result.ndim == 2:
                        # 2D array: [[embedding]] -> take first row
                        embedding = result[0].tolist()
                    else:
                        # 1D array: [embedding] -> convert to list
                        embedding = result.tolist()
                elif isinstance(result, list):
                    if isinstance(result[0], list):
                        # Nested list format [[embedding]]
                        embedding = result[0]
                    else:
                        # Direct list format [embedding]
                        embedding = result
                else:
                    raise ValueError(f"Unexpected embedding format: {type(result)}")
                
                # Set vector size from first successful embedding
                if self._vector_size is None:
                    self._vector_size = len(embedding)
                    logger.info(f"Detected embedding dimension: {self._vector_size}")
                
                return embedding
                
            except HfHubHTTPError as e:
                if e.response.status_code == 429:  # Rate limit
                    wait_time = self.retry_delay * (2 ** attempt)
                    logger.warning(
                        f"Rate limited, waiting {wait_time}s before retry {attempt + 1}/{self.max_retries}"
                    )
                    time.sleep(wait_time)
                elif e.response.status_code >= 500:  # Server error
                    wait_time = self.retry_delay * (2 ** attempt)
                    logger.warning(
                        f"Server error {e.response.status_code}, retrying in {wait_time}s"
                    )
                    time.sleep(wait_time)
                else:
                    logger.error(f"HF API error: {e}")
                    raise
            except Exception as e:
                if attempt == self.max_retries - 1:
                    logger.error(f"Failed to generate embedding after {self.max_retries} attempts: {e}")
                    raise
                wait_time = self.retry_delay * (2 ** attempt)
                logger.warning(f"Error generating embedding, retrying in {wait_time}s: {e}")
                time.sleep(wait_time)
        
        raise Exception("Failed to generate embedding after all retries")

    async def embed_text(self, text: str) -> List[float]:
        """Generate embedding for a single text (async, with caching).
        
        Args:
            text: Text to embed
            
        Returns:
            Embedding vector
        """
        # Check cache
        cache_key = self._get_cache_key(text)
        if cache_key in self._cache:
            logger.debug(f"Cache hit for text: {text[:50]}...")
            return self._cache[cache_key]
        
        # Generate embedding in thread pool
        embedding = await anyio.to_thread.run_sync(self._blocking_embed, text)
        
        # Update cache (with simple size limit)
        if len(self._cache) >= self._cache_max_size:
            # Remove oldest entry (simple FIFO)
            self._cache.pop(next(iter(self._cache)))
        
        self._cache[cache_key] = embedding
        return embedding

    async def embed_batch(
        self,
        texts: List[str],
        batch_size: int = 10,
        delay_between_batches: float = 0.5,
    ) -> List[List[float]]:
        """Generate embeddings for multiple texts with rate control.
        
        Args:
            texts: List of texts to embed
            batch_size: Number of texts to process in parallel
            delay_between_batches: Delay between batches in seconds
            
        Returns:
            List of embedding vectors
        """
        embeddings = []
        
        for i in range(0, len(texts), batch_size):
            batch = texts[i:i + batch_size]
            logger.info(f"Processing embedding batch {i // batch_size + 1}/{(len(texts) - 1) // batch_size + 1}")
            
            # Process batch in parallel
            batch_embeddings = await asyncio.gather(
                *[self.embed_text(text) for text in batch]
            )
            embeddings.extend(batch_embeddings)
            
            # Rate limiting delay
            if i + batch_size < len(texts):
                await anyio.sleep(delay_between_batches)
        
        return embeddings

    def clear_cache(self) -> None:
        """Clear the embedding cache."""
        self._cache.clear()
        logger.info("Embedding cache cleared")

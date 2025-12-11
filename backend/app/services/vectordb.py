"""Vector database service using Qdrant."""

import logging
import time
import uuid
from typing import Any, Dict, List, Optional

from qdrant_client import QdrantClient
from qdrant_client.http import models
from qdrant_client.http.exceptions import UnexpectedResponse

from app.config import Settings
from app.models import Document, SearchResult

logger = logging.getLogger(__name__)


class VectorDBService:
    """Service for interacting with Qdrant vector database."""

    def __init__(self, settings: Settings, embedding_service):
        """Initialize the vector database service.
        
        Args:
            settings: Application settings
            embedding_service: Embedding service instance for vector dimensions
        """
        self.settings = settings
        self.embedding_service = embedding_service
        self.collection_name = settings.QDRANT_COLLECTION_NAME
        self.max_retries = settings.QDRANT_MAX_RETRIES
        
        # Initialize Qdrant client
        self.client = QdrantClient(
            url=settings.QDRANT_URL,
            api_key=settings.QDRANT_API_KEY,
            timeout=30,
        )
        logger.info(f"Initialized Qdrant client for URL: {settings.QDRANT_URL}")

    def _retry_operation(self, operation, *args, **kwargs):
        """Retry an operation with exponential backoff.
        
        Args:
            operation: Function to retry
            *args: Positional arguments for operation
            **kwargs: Keyword arguments for operation
            
        Returns:
            Operation result
            
        Raises:
            Exception: If all retries fail
        """
        for attempt in range(self.max_retries):
            try:
                return operation(*args, **kwargs)
            except UnexpectedResponse as e:
                if attempt == self.max_retries - 1:
                    logger.error(f"Qdrant operation failed after {self.max_retries} attempts: {e}")
                    raise
                wait_time = 2 ** attempt
                logger.warning(f"Qdrant operation failed, retrying in {wait_time}s: {e}")
                time.sleep(wait_time)
            except Exception as e:
                logger.error(f"Unexpected error in Qdrant operation: {e}")
                raise

    def create_collection(self, vector_size: Optional[int] = None) -> bool:
        """Create a collection with proper vector configuration.
        
        Args:
            vector_size: Vector dimension (will query from embedding service if not provided)
            
        Returns:
            True if collection created or already exists
        """
        try:
            # Check if collection exists
            collections = self.client.get_collections().collections
            if any(col.name == self.collection_name for col in collections):
                logger.info(f"Collection '{self.collection_name}' already exists")
                return True
            
            # Get vector size from embedding service if not provided
            if vector_size is None:
                if self.embedding_service.vector_size is None:
                    # Generate a test embedding to determine vector size
                    logger.info("Determining vector size from embedding service...")
                    import asyncio
                    loop = asyncio.new_event_loop()
                    asyncio.set_event_loop(loop)
                    try:
                        loop.run_until_complete(self.embedding_service.embed_text("test"))
                    finally:
                        loop.close()
                
                vector_size = self.embedding_service.vector_size
            
            if vector_size is None:
                raise ValueError("Could not determine vector size")
            
            logger.info(f"Creating collection '{self.collection_name}' with vector size {vector_size}")
            
            # Create collection
            self._retry_operation(
                self.client.create_collection,
                collection_name=self.collection_name,
                vectors_config=models.VectorParams(
                    size=vector_size,
                    distance=models.Distance.COSINE,
                ),
            )
            
            logger.info(f"Collection '{self.collection_name}' created successfully")
            return True
            
        except Exception as e:
            logger.error(f"Failed to create collection: {e}")
            raise

    def add_documents(
        self,
        documents: List[Document],
        user_id: str,
    ) -> List[str]:
        """Add documents to the vector database.
        
        Args:
            documents: List of documents with embeddings
            user_id: User identifier for scoping
            
        Returns:
            List of document IDs
            
        Raises:
            ValueError: If documents don't have embeddings
        """
        if not documents:
            return []
        
        # Validate embeddings
        for doc in documents:
            if not doc.embedding:
                raise ValueError(f"Document {doc.id} missing embedding")
        
        # Ensure collection exists before adding documents
        if documents and documents[0].embedding:
            vector_size = len(documents[0].embedding)
            self.create_collection(vector_size=vector_size)
        
        # Prepare points for Qdrant
        points = []
        for doc in documents:
            point = models.PointStruct(
                id=doc.id if doc.id else str(uuid.uuid4()),
                vector=doc.embedding,
                payload={
                    "text": doc.text,
                    "user_id": user_id,
                    **doc.metadata,
                },
            )
            points.append(point)
        
        # Upsert points with retry
        try:
            self._retry_operation(
                self.client.upsert,
                collection_name=self.collection_name,
                points=points,
            )
            logger.info(f"Added {len(points)} documents to collection for user {user_id}")
            return [p.id for p in points]
        except Exception as e:
            logger.error(f"Failed to add documents: {e}")
            raise

    def search(
        self,
        query_vector: List[float],
        user_id: str,
        top_k: int = 5,
        score_threshold: float = 0.0,
        filters: Optional[Dict[str, Any]] = None,
    ) -> List[SearchResult]:
        """Search for similar documents.
        
        Args:
            query_vector: Query embedding vector
            user_id: User identifier for scoping
            top_k: Number of results to return
            score_threshold: Minimum similarity score
            filters: Additional metadata filters
            
        Returns:
            List of search results
        """
        try:
            # Build filter for user scoping
            must_conditions = [
                models.FieldCondition(
                    key="user_id",
                    match=models.MatchValue(value=user_id),
                )
            ]
            
            # Add additional filters if provided
            if filters:
                for key, value in filters.items():
                    must_conditions.append(
                        models.FieldCondition(
                            key=key,
                            match=models.MatchValue(value=value),
                        )
                    )
            
            query_filter = models.Filter(must=must_conditions)
            
            # Perform search with retry
            search_results = self._retry_operation(
                self.client.search,
                collection_name=self.collection_name,
                query_vector=query_vector,
                limit=top_k,
                query_filter=query_filter,
                score_threshold=score_threshold,
            )
            
            # Convert to SearchResult models
            results = []
            for hit in search_results:
                result = SearchResult(
                    id=str(hit.id),
                    score=hit.score,
                    text=hit.payload.get("text", ""),
                    metadata={
                        k: v for k, v in hit.payload.items()
                        if k not in ["text", "user_id"]
                    },
                )
                results.append(result)
            
            logger.info(f"Found {len(results)} results for user {user_id}")
            return results
            
        except Exception as e:
            logger.error(f"Search failed: {e}")
            raise

    def delete_collection(self) -> bool:
        """Delete the collection.
        
        Returns:
            True if collection deleted successfully
        """
        try:
            self._retry_operation(
                self.client.delete_collection,
                collection_name=self.collection_name,
            )
            logger.info(f"Collection '{self.collection_name}' deleted")
            return True
        except Exception as e:
            logger.error(f"Failed to delete collection: {e}")
            raise

    def delete_collection_if_empty(self) -> bool:
        """Delete collection if it has no points.
        
        Returns:
            True if collection was deleted or doesn't exist
        """
        try:
            collection_info = self.client.get_collection(self.collection_name)
            if collection_info.points_count == 0:
                return self.delete_collection()
            return False
        except Exception as e:
            logger.warning(f"Could not check/delete collection: {e}")
            return False

    def get_collection_info(self) -> Dict[str, Any]:
        """Get collection information.
        
        Returns:
            Collection metadata
        """
        try:
            info = self.client.get_collection(self.collection_name)
            return {
                "name": self.collection_name,
                "points_count": info.points_count,
                "vectors_count": info.vectors_count,
                "status": info.status,
            }
        except Exception as e:
            logger.error(f"Failed to get collection info: {e}")
            return {"error": str(e)}

    def health_check(self) -> bool:
        """Check if Qdrant is accessible.
        
        Returns:
            True if Qdrant is healthy
        """
        try:
            self.client.get_collections()
            return True
        except Exception as e:
            logger.error(f"Qdrant health check failed: {e}")
            return False

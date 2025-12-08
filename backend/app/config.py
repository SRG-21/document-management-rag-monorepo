"""Application configuration using Pydantic Settings."""

from functools import lru_cache
from typing import Optional

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    # Application
    APP_NAME: str = "Zero-Cost RAG System"
    DEBUG: bool = False
    
    # Hugging Face API
    HF_API_TOKEN: str
    HF_LLM_MODEL: str = "mistralai/Mistral-7B-Instruct-v0.2"
    HF_EMBEDDING_MODEL: str = "sentence-transformers/all-MiniLM-L6-v2"
    HF_API_TIMEOUT: int = 60
    HF_MAX_RETRIES: int = 3
    HF_RETRY_DELAY: float = 1.0
    
    # Qdrant Vector DB
    QDRANT_URL: str = "http://localhost:6333"
    QDRANT_API_KEY: Optional[str] = None
    QDRANT_COLLECTION_NAME: str = "documents"
    QDRANT_MAX_RETRIES: int = 3
    
    # Authentication
    JWT_SECRET: str
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRATION_MINUTES: int = 60
    
    # File Upload
    UPLOAD_DIR: str = "./uploads"
    MAX_UPLOAD_SIZE_MB: int = 5
    ALLOWED_EXTENSIONS: list[str] = [".pdf", ".txt", ".docx"]
    
    # RAG Configuration
    CHUNK_SIZE: int = 800  # Increased for more context per chunk
    CHUNK_OVERLAP: int = 100  # Increased overlap to reduce information loss
    TOP_K_RESULTS: int = 8  # Retrieve more chunks for better context coverage
    
    # Rate Limiting
    RATE_LIMIT_REQUESTS_PER_MINUTE: int = 10
    
    # Cache
    EMBEDDING_CACHE_SIZE: int = 1000
    
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
    )


@lru_cache()
def get_settings() -> Settings:
    """Get cached settings instance."""
    return Settings()

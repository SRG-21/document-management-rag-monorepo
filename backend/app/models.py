"""Pydantic models for request/response validation."""

from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, Field


class ChatMessage(BaseModel):
    """Chat message model."""

    role: str = Field(..., description="Message role: 'user', 'assistant', or 'system'")
    content: str = Field(..., description="Message content")


class ChatRequest(BaseModel):
    """Chat endpoint request model."""

    query: str = Field(..., min_length=1, max_length=2000, description="User query")
    conversation_history: List[ChatMessage] = Field(
        default_factory=list, description="Previous conversation messages"
    )
    use_context: bool = Field(default=True, description="Whether to use RAG context")
    max_tokens: int = Field(default=512, ge=1, le=2048, description="Max tokens to generate")


class ChatResponse(BaseModel):
    """Chat endpoint response model (non-streaming)."""

    response: str = Field(..., description="Generated response")
    sources: List[str] = Field(default_factory=list, description="Source documents used")
    timestamp: datetime = Field(default_factory=datetime.utcnow)


class UploadRequest(BaseModel):
    """File upload metadata."""

    filename: str
    user_id: str


class UploadResponse(BaseModel):
    """File upload response model."""

    filename: str = Field(..., description="Uploaded filename")
    chunks_created: int = Field(..., description="Number of text chunks created")
    status: str = Field(..., description="Processing status")
    message: Optional[str] = Field(None, description="Additional information")
    timestamp: datetime = Field(default_factory=datetime.utcnow)


class Document(BaseModel):
    """Document chunk model."""

    id: str = Field(..., description="Unique document ID")
    text: str = Field(..., description="Document text content")
    metadata: dict = Field(default_factory=dict, description="Document metadata")
    embedding: Optional[List[float]] = Field(None, description="Vector embedding")


class SearchResult(BaseModel):
    """Vector search result model."""

    id: str = Field(..., description="Document ID")
    score: float = Field(..., description="Similarity score")
    text: str = Field(..., description="Document text")
    metadata: dict = Field(default_factory=dict, description="Document metadata")


class HealthResponse(BaseModel):
    """Health check response."""

    status: str = Field(..., description="Service status")
    version: str = Field(..., description="Application version")
    timestamp: datetime = Field(default_factory=datetime.utcnow)


class ErrorResponse(BaseModel):
    """Error response model."""

    error: str = Field(..., description="Error type")
    message: str = Field(..., description="Error message")
    timestamp: datetime = Field(default_factory=datetime.utcnow)

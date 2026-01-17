"""Pydantic models for request/response validation."""

import uuid
from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, Field


class ChatMessage(BaseModel):
    """Chat message model."""

    role: str = Field(..., description="Message role: 'user', 'assistant', or 'system'")
    content: str = Field(..., description="Message content")
    timestamp: datetime = Field(default_factory=datetime.utcnow, description="Message timestamp")


class ChatSession(BaseModel):
    """Chat session model."""
    
    session_id: str = Field(default_factory=lambda: str(uuid.uuid4()), description="Unique session ID")
    user_id: str = Field(..., description="User identifier")
    title: str = Field(default="New Chat", description="Session title")
    document_id: Optional[str] = Field(None, description="Associated document ID/name")
    document_name: Optional[str] = Field(None, description="Associated document display name")
    messages: List[ChatMessage] = Field(default_factory=list, description="Conversation messages")
    created_at: datetime = Field(default_factory=datetime.utcnow, description="Session creation time")
    updated_at: datetime = Field(default_factory=datetime.utcnow, description="Last update time")


class ChatRequest(BaseModel):
    """Chat endpoint request model."""

    query: str = Field(..., min_length=1, max_length=2000, description="User query")
    session_id: Optional[str] = Field(None, description="Session ID for continuing conversation")
    document_filter: Optional[str] = Field(None, description="Filter context by specific document name")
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


class DocumentInfo(BaseModel):
    """Document information model for listing."""
    
    document_name: str = Field(..., description="Original document name")
    chunk_count: int = Field(..., description="Number of chunks")
    uploaded_at: datetime = Field(..., description="Upload timestamp")
    file_size: Optional[int] = Field(None, description="File size in bytes")


class DocumentListResponse(BaseModel):
    """Response model for listing documents."""
    
    documents: List[DocumentInfo] = Field(..., description="List of documents")
    total: int = Field(..., description="Total number of documents")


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

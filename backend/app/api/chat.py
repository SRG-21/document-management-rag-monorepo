"""Chat endpoint with RAG and SSE streaming support."""

import asyncio
import logging
import time
from collections import defaultdict
from datetime import datetime
from typing import AsyncGenerator, Dict, List

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse

from app.auth import get_current_user_optional
from app.config import Settings, get_settings
from app.models import ChatMessage, ChatRequest, ChatSession, ErrorResponse
from app.services import EmbeddingService, LLMService, VectorDBService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/chat", tags=["chat"])

# Simple in-memory rate limiter
_rate_limit_store: dict[str, list[float]] = defaultdict(list)

# In-memory chat history storage (user_id -> {session_id -> ChatSession})
_chat_history_store: Dict[str, Dict[str, ChatSession]] = defaultdict(dict)


def check_rate_limit(user_id: str, settings: Settings) -> bool:
    """Check if user has exceeded rate limit.
    
    Args:
        user_id: User identifier
        settings: Application settings
        
    Returns:
        True if within rate limit, False otherwise
    """
    now = time.time()
    window = 60  # 1 minute window
    
    # Clean old entries
    _rate_limit_store[user_id] = [
        ts for ts in _rate_limit_store[user_id]
        if now - ts < window
    ]
    
    # Check limit
    if len(_rate_limit_store[user_id]) >= settings.RATE_LIMIT_REQUESTS_PER_MINUTE:
        return False
    
    # Add current request
    _rate_limit_store[user_id].append(now)
    return True


def get_chat_services(settings: Settings = Depends(get_settings)):
    """Get chat-related services.
    
    Args:
        settings: Application settings
        
    Returns:
        Tuple of (embedding_service, vectordb_service, llm_service, settings)
    """
    embedding_service = EmbeddingService(settings)
    vectordb_service = VectorDBService(settings, embedding_service)
    llm_service = LLMService(settings)
    
    return embedding_service, vectordb_service, llm_service, settings


async def generate_chat_stream(
    request: ChatRequest,
    user_id: str,
    embedding_service: EmbeddingService,
    vectordb_service: VectorDBService,
    llm_service: LLMService,
    settings: Settings,
) -> AsyncGenerator[str, None]:
    """Generate chat response as SSE stream.
    
    Args:
        request: Chat request
        user_id: User identifier
        embedding_service: Embedding service
        vectordb_service: Vector DB service
        llm_service: LLM service
        settings: Application settings
        
    Yields:
        SSE-formatted chunks
    """
    response_text = ""
    session_id = request.session_id
    
    try:
        # Get or create session
        if not session_id:
            session = ChatSession(
                user_id=user_id,
                document_id=request.document_filter,
                document_name=request.document_filter,
            )
            session_id = session.session_id
            _chat_history_store[user_id][session_id] = session
        else:
            session = _chat_history_store[user_id].get(session_id)
            if not session:
                session = ChatSession(
                    session_id=session_id,
                    user_id=user_id,
                    document_id=request.document_filter,
                    document_name=request.document_filter,
                )
                _chat_history_store[user_id][session_id] = session
            # Update document info if changed
            elif request.document_filter and session.document_id != request.document_filter:
                session.document_id = request.document_filter
                session.document_name = request.document_filter
        
        # Add user message to session
        user_message = ChatMessage(role="user", content=request.query)
        session.messages.append(user_message)
        
        context_docs = []
        
        if request.use_context:
            # Embed query (run in threadpool to avoid blocking)
            query_embedding = await embedding_service.embed_text(request.query)
            
            # Build filters for search
            search_filters = {}
            if request.document_filter:
                search_filters["filename"] = request.document_filter
                logger.info(f"Filtering context by document: {request.document_filter}")
            
            # Search for relevant documents
            search_results = await run_in_threadpool(
                vectordb_service.search,
                query_embedding,
                user_id,
                settings.TOP_K_RESULTS,
                filters=search_filters,
            )
            
            if search_results:
                context_docs = [result.text for result in search_results]
                logger.info(f"Found {len(context_docs)} context documents for query")
            else:
                # No context found, inform user
                if request.document_filter:
                    no_context_msg = f"I don't have any relevant content from '{request.document_filter}' to answer this question."
                else:
                    no_context_msg = "I don't have any relevant documents to answer this question. Please upload some documents first or ask without context."
                yield f'data: {{"chunk": "{no_context_msg}"}}\n\n'
                yield f'data: {{"done": true, "session_id": "{session_id}"}}\n\n'
                
                # Save assistant response
                assistant_message = ChatMessage(role="assistant", content=no_context_msg)
                session.messages.append(assistant_message)
                session.updated_at = datetime.utcnow()
                return
        
        # Generate response with streaming
        async for chunk in llm_service.generate_response(
            query=request.query,
            context=context_docs if context_docs else None,
            conversation_history=request.conversation_history or session.messages[:-1],  # Exclude current user message
            max_tokens=request.max_tokens,
            stream=True,
        ):
            # Collect response text
            if '"chunk":' in chunk:
                import json
                try:
                    data = json.loads(chunk.replace("data: ", ""))
                    if "chunk" in data:
                        response_text += data["chunk"]
                except:
                    pass
            
            # Modify done signal to include session_id
            if '"done": true' in chunk:
                yield f'data: {{"done": true, "session_id": "{session_id}"}}\n\n'
            else:
                yield chunk
                
            # Small delay to prevent overwhelming the client
            await asyncio.sleep(0.01)
        
        # Save assistant response to session
        if response_text:
            assistant_message = ChatMessage(role="assistant", content=response_text)
            session.messages.append(assistant_message)
            session.updated_at = datetime.utcnow()
            
            # Update title based on first message
            if len(session.messages) == 2:  # First Q&A pair
                session.title = request.query[:50] + ("..." if len(request.query) > 50 else "")
    
    except Exception as e:
        logger.error(f"Error in chat stream: {e}")
        yield f'data: {{"error": "An error occurred: {str(e)}"}}\n\n'
        yield f'data: {{"done": true, "session_id": "{session_id if session_id else ""}"}}\n\n'


@router.post(
    "/",
    responses={
        429: {"model": ErrorResponse},
        500: {"model": ErrorResponse},
    },
)
async def chat(
    request: ChatRequest,
    user_id: str = Depends(get_current_user_optional),
    services: tuple = Depends(get_chat_services),
) -> StreamingResponse:
    """Chat endpoint with RAG and SSE streaming.
    
    Args:
        request: Chat request
        user_id: Current user ID
        services: Chat services
        
    Returns:
        SSE streaming response
        
    Raises:
        HTTPException: If rate limited or error occurs
    """
    embedding_service, vectordb_service, llm_service, settings = services
    
    # Check rate limit
    if not check_rate_limit(user_id, settings):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded. Please try again later.",
        )
    
    logger.info(f"Chat request from user {user_id}: {request.query[:100]}")
    
    # Return streaming response
    return StreamingResponse(
        generate_chat_stream(
            request,
            user_id,
            embedding_service,
            vectordb_service,
            llm_service,
            settings,
        ),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",  # Disable buffering in nginx
        },
    )


@router.get("/health")
async def chat_health() -> dict:
    """Health check for chat endpoint.
    
    Returns:
        Health status
    """
    return {"status": "healthy", "endpoint": "chat"}


@router.get("/history", response_model=List[ChatSession])
async def get_chat_history(
    user_id: str = Depends(get_current_user_optional),
) -> List[ChatSession]:
    """Get all chat sessions for the current user.
    
    Args:
        user_id: Current user ID
        
    Returns:
        List of chat sessions, sorted by most recent first
    """
    user_sessions = _chat_history_store.get(user_id, {})
    sessions = list(user_sessions.values())
    
    # Sort by updated_at descending (most recent first)
    sessions.sort(key=lambda s: s.updated_at, reverse=True)
    
    return sessions


@router.get("/history/{session_id}", response_model=ChatSession)
async def get_chat_session(
    session_id: str,
    user_id: str = Depends(get_current_user_optional),
) -> ChatSession:
    """Get a specific chat session.
    
    Args:
        session_id: Session ID to retrieve
        user_id: Current user ID
        
    Returns:
        Chat session
        
    Raises:
        HTTPException: If session not found
    """
    user_sessions = _chat_history_store.get(user_id, {})
    session = user_sessions.get(session_id)
    
    if not session:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Chat session {session_id} not found"
        )
    
    return session


@router.delete("/history/{session_id}")
async def delete_chat_session(
    session_id: str,
    user_id: str = Depends(get_current_user_optional),
) -> dict:
    """Delete a chat session.
    
    Args:
        session_id: Session ID to delete
        user_id: Current user ID
        
    Returns:
        Success message
        
    Raises:
        HTTPException: If session not found
    """
    user_sessions = _chat_history_store.get(user_id, {})
    
    if session_id not in user_sessions:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Chat session {session_id} not found"
        )
    
    del user_sessions[session_id]
    logger.info(f"Deleted chat session {session_id} for user {user_id}")
    
    return {"message": "Session deleted successfully", "session_id": session_id}


@router.delete("/history")
async def clear_chat_history(
    user_id: str = Depends(get_current_user_optional),
) -> dict:
    """Clear all chat history for the current user.
    
    Args:
        user_id: Current user ID
        
    Returns:
        Success message with count of deleted sessions
    """
    user_sessions = _chat_history_store.get(user_id, {})
    count = len(user_sessions)
    
    _chat_history_store[user_id] = {}
    logger.info(f"Cleared {count} chat sessions for user {user_id}")
    
    return {"message": f"Cleared {count} chat sessions", "count": count}

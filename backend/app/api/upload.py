"""Upload endpoint for document ingestion."""

import logging
import os
import uuid
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Dict, List

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    HTTPException,
    UploadFile,
    status,
)

from app.auth import get_current_user_optional
from app.config import Settings, get_settings
from app.models import DocumentInfo, DocumentListResponse, ErrorResponse, UploadResponse
from app.services import EmbeddingService, IngestionService, VectorDBService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/upload", tags=["upload"])

# In-memory storage for document metadata (user_id -> {document_name -> DocumentInfo})
_document_metadata: Dict[str, Dict[str, DocumentInfo]] = defaultdict(dict)


# Dependency to get services
def get_upload_services(settings: Settings = Depends(get_settings)):
    """Get upload-related services.
    
    Args:
        settings: Application settings
        
    Returns:
        Tuple of (embedding_service, vectordb_service, ingestion_service)
    """
    embedding_service = EmbeddingService(settings)
    vectordb_service = VectorDBService(settings, embedding_service)
    ingestion_service = IngestionService(settings, embedding_service, vectordb_service)
    
    return ingestion_service, settings


@router.post(
    "/",
    response_model=UploadResponse,
    responses={
        400: {"model": ErrorResponse},
        413: {"model": ErrorResponse},
        500: {"model": ErrorResponse},
    },
)
async def upload_document(
    file: UploadFile = File(...),
    background_tasks: BackgroundTasks = BackgroundTasks(),
    user_id: str = Depends(get_current_user_optional),
    services: tuple = Depends(get_upload_services),
) -> UploadResponse:
    """Upload and process a document.
    
    Args:
        file: Uploaded file
        background_tasks: FastAPI background tasks
        user_id: Current user ID
        services: Upload services
        
    Returns:
        Upload response with processing status
        
    Raises:
        HTTPException: If upload or processing fails
    """
    ingestion_service, settings = services
    
    # Validate file
    if not file.filename:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No filename provided",
        )
    
    file_ext = Path(file.filename).suffix.lower()
    if file_ext not in settings.ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"File type {file_ext} not allowed. Allowed types: {settings.ALLOWED_EXTENSIONS}",
        )
    
    # Create upload directory if it doesn't exist
    upload_dir = Path(settings.UPLOAD_DIR)
    upload_dir.mkdir(parents=True, exist_ok=True)
    
    # Generate unique filename
    unique_filename = f"{uuid.uuid4()}_{file.filename}"
    file_path = upload_dir / unique_filename
    
    try:
        # Save file
        contents = await file.read()
        
        # Check file size
        file_size_mb = len(contents) / (1024 * 1024)
        if file_size_mb > settings.MAX_UPLOAD_SIZE_MB:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail=f"File size ({file_size_mb:.2f}MB) exceeds maximum ({settings.MAX_UPLOAD_SIZE_MB}MB)",
            )
        
        with open(file_path, "wb") as f:
            f.write(contents)
        
        logger.info(f"Saved file: {file_path}")
        
        # Process document
        if settings.DEBUG:
            # In debug mode, process inline for easier debugging
            try:
                chunks_created = await ingestion_service.process_document(
                    str(file_path),
                    user_id,
                    file.filename,
                    delete_after_processing=True,
                )
                
                # Store document metadata
                doc_info = DocumentInfo(
                    document_name=file.filename,
                    chunk_count=chunks_created,
                    uploaded_at=datetime.utcnow(),
                    file_size=len(contents),
                )
                _document_metadata[user_id][file.filename] = doc_info
                
                return UploadResponse(
                    filename=file.filename,
                    chunks_created=chunks_created,
                    status="completed",
                    message=f"Document processed successfully with {chunks_created} chunks",
                )
            except Exception as e:
                logger.error(f"Error processing document: {e}")
                # Clean up file on error
                if file_path.exists():
                    file_path.unlink()
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail=f"Error processing document: {str(e)}",
                )
        else:
            # In production, process in background
            background_tasks.add_task(
                ingestion_service.process_document,
                str(file_path),
                user_id,
                file.filename,
                delete_after_processing=True,
            )
            
            # Store document metadata (estimated)
            doc_info = DocumentInfo(
                document_name=file.filename,
                chunk_count=0,  # Will be updated after processing
                uploaded_at=datetime.utcnow(),
                file_size=len(contents),
            )
            _document_metadata[user_id][file.filename] = doc_info
            
            return UploadResponse(
                filename=file.filename,
                chunks_created=0,  # Will be updated in background
                status="processing",
                message="Document upload successful, processing in background",
            )
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error uploading file: {e}")
        # Clean up file on error
        if file_path.exists():
            file_path.unlink()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error uploading file: {str(e)}",
        )


@router.get("/health")
async def upload_health() -> dict:
    """Health check for upload endpoint.
    
    Returns:
        Health status
    """
    return {"status": "healthy", "endpoint": "upload"}


@router.get("/documents", response_model=DocumentListResponse)
async def list_documents(
    user_id: str = Depends(get_current_user_optional),
) -> DocumentListResponse:
    """Get list of all uploaded documents for the current user.
    
    Args:
        user_id: Current user ID
        
    Returns:
        List of document information
    """
    user_docs = _document_metadata.get(user_id, {})
    documents = list(user_docs.values())
    
    # Sort by upload time descending (most recent first)
    documents.sort(key=lambda d: d.uploaded_at, reverse=True)
    
    return DocumentListResponse(
        documents=documents,
        total=len(documents)
    )


@router.get("/documents/{document_name}", response_model=DocumentInfo)
async def get_document_info(
    document_name: str,
    user_id: str = Depends(get_current_user_optional),
) -> DocumentInfo:
    """Get information about a specific document.
    
    Args:
        document_name: Name of the document
        user_id: Current user ID
        
    Returns:
        Document information
        
    Raises:
        HTTPException: If document not found
    """
    user_docs = _document_metadata.get(user_id, {})
    doc_info = user_docs.get(document_name)
    
    if not doc_info:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Document '{document_name}' not found"
        )
    
    return doc_info


@router.delete("/documents/{document_name}")
async def delete_document(
    document_name: str,
    user_id: str = Depends(get_current_user_optional),
    services: tuple = Depends(get_upload_services),
) -> dict:
    """Delete a document and all its chunks from the vector database.
    
    Args:
        document_name: Name of the document to delete
        user_id: Current user ID
        services: Upload services
        
    Returns:
        Success message
        
    Raises:
        HTTPException: If document not found or deletion fails
    """
    ingestion_service, settings = services
    user_docs = _document_metadata.get(user_id, {})
    
    if document_name not in user_docs:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Document '{document_name}' not found"
        )
    
    try:
        # Delete from vector database using metadata filter
        vectordb_service = VectorDBService(settings, EmbeddingService(settings))
        
        # Delete points with matching filename in metadata
        from qdrant_client.http import models as qdrant_models
        
        vectordb_service.client.delete(
            collection_name=settings.QDRANT_COLLECTION_NAME,
            points_selector=qdrant_models.FilterSelector(
                filter=qdrant_models.Filter(
                    must=[
                        qdrant_models.FieldCondition(
                            key="user_id",
                            match=qdrant_models.MatchValue(value=user_id),
                        ),
                        qdrant_models.FieldCondition(
                            key="filename",
                            match=qdrant_models.MatchValue(value=document_name),
                        ),
                    ]
                )
            ),
        )
        
        # Remove from metadata store
        del user_docs[document_name]
        
        logger.info(f"Deleted document '{document_name}' for user {user_id}")
        
        return {
            "message": f"Document '{document_name}' deleted successfully",
            "document_name": document_name
        }
    
    except Exception as e:
        logger.error(f"Error deleting document: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error deleting document: {str(e)}"
        )


@router.delete("/documents")
async def delete_all_documents(
    user_id: str = Depends(get_current_user_optional),
    services: tuple = Depends(get_upload_services),
) -> dict:
    """Delete all documents for the current user.
    
    Args:
        user_id: Current user ID
        services: Upload services
        
    Returns:
        Success message with count of deleted documents
    """
    ingestion_service, settings = services
    user_docs = _document_metadata.get(user_id, {})
    count = len(user_docs)
    
    if count == 0:
        return {"message": "No documents to delete", "count": 0}
    
    try:
        # Delete all points for this user from vector database
        vectordb_service = VectorDBService(settings, EmbeddingService(settings))
        
        from qdrant_client.http import models as qdrant_models
        
        vectordb_service.client.delete(
            collection_name=settings.QDRANT_COLLECTION_NAME,
            points_selector=qdrant_models.FilterSelector(
                filter=qdrant_models.Filter(
                    must=[
                        qdrant_models.FieldCondition(
                            key="user_id",
                            match=qdrant_models.MatchValue(value=user_id),
                        ),
                    ]
                )
            ),
        )
        
        # Clear metadata store
        _document_metadata[user_id] = {}
        
        logger.info(f"Deleted all {count} documents for user {user_id}")
        
        return {
            "message": f"Deleted {count} documents successfully",
            "count": count
        }
    
    except Exception as e:
        logger.error(f"Error deleting all documents: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error deleting documents: {str(e)}"
        )

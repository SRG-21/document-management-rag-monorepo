"""Main FastAPI application."""

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.api import chat, upload
from app.config import get_settings
from app.models import HealthResponse

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan manager.
    
    Args:
        app: FastAPI application instance
    """
    # Startup
    settings = get_settings()
    logger.info(f"Starting {settings.APP_NAME} v{__version__}")
    logger.info(f"Debug mode: {settings.DEBUG}")
    
    # Create upload directory
    upload_dir = Path(settings.UPLOAD_DIR)
    upload_dir.mkdir(parents=True, exist_ok=True)
    logger.info(f"Upload directory: {upload_dir.absolute()}")
    
    # Initialize vector DB collection (lazy initialization)
    # Collection will be created on first use
    logger.info("Application started successfully")
    
    yield
    
    # Shutdown
    logger.info("Shutting down application")


# Create FastAPI app
app = FastAPI(
    title="Zero-Cost RAG System",
    description="Production-ready RAG system using Hugging Face and Qdrant",
    version=__version__,
    lifespan=lifespan,
)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Configure appropriately for production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include routers
app.include_router(chat.router)
app.include_router(upload.router)


@app.get("/", response_model=HealthResponse)
async def root() -> HealthResponse:
    """Root endpoint.
    
    Returns:
        Application info
    """
    return HealthResponse(
        status="healthy",
        version=__version__,
    )


@app.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    """Health check endpoint.
    
    Returns:
        Health status
    """
    settings = get_settings()
    
    # Could add more detailed health checks here
    # (e.g., check Qdrant connectivity, HF API availability)
    
    return HealthResponse(
        status="healthy",
        version=__version__,
    )


if __name__ == "__main__":
    import uvicorn
    
    settings = get_settings()
    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",
        port=8000,
        reload=settings.DEBUG,
    )

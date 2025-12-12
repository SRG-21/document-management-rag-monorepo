"""Document ingestion service for processing uploaded files."""

import logging
import os
import uuid
from pathlib import Path
from typing import List

import docx
from pdfminer.high_level import extract_text as extract_pdf_text

from app.config import Settings
from app.models import Document

logger = logging.getLogger(__name__)


class IngestionService:
    """Service for processing and ingesting documents."""

    def __init__(self, settings: Settings, embedding_service, vectordb_service):
        """Initialize the ingestion service.
        
        Args:
            settings: Application settings
            embedding_service: Service for generating embeddings
            vectordb_service: Service for storing vectors
        """
        self.settings = settings
        self.embedding_service = embedding_service
        self.vectordb_service = vectordb_service
        self.chunk_size = settings.CHUNK_SIZE
        self.chunk_overlap = settings.CHUNK_OVERLAP
        self.max_file_size_mb = settings.MAX_UPLOAD_SIZE_MB

    def extract_text_from_file(self, file_path: str) -> str:
        """Extract text from a file based on its extension.
        
        Args:
            file_path: Path to the file
            
        Returns:
            Extracted text content
            
        Raises:
            ValueError: If file type is not supported or file is too large
        """
        path = Path(file_path)
        
        # Check file size
        file_size_mb = path.stat().st_size / (1024 * 1024)
        if file_size_mb > self.max_file_size_mb:
            raise ValueError(
                f"File size ({file_size_mb:.2f}MB) exceeds maximum allowed size ({self.max_file_size_mb}MB)"
            )
        
        extension = path.suffix.lower()
        
        try:
            if extension == ".pdf":
                return self._extract_from_pdf(file_path)
            elif extension == ".txt":
                return self._extract_from_txt(file_path)
            elif extension == ".docx":
                return self._extract_from_docx(file_path)
            else:
                raise ValueError(f"Unsupported file type: {extension}")
        except Exception as e:
            logger.error(f"Error extracting text from {file_path}: {e}")
            raise

    def _extract_from_pdf(self, file_path: str) -> str:
        """Extract text from PDF file.
        
        Args:
            file_path: Path to PDF file
            
        Returns:
            Extracted text
        """
        try:
            text = extract_pdf_text(file_path)
            return text.strip()
        except Exception as e:
            logger.error(f"Error extracting PDF text: {e}")
            raise ValueError(f"Failed to extract text from PDF: {e}")

    def _extract_from_txt(self, file_path: str) -> str:
        """Extract text from TXT file.
        
        Args:
            file_path: Path to TXT file
            
        Returns:
            File contents
        """
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                return f.read().strip()
        except UnicodeDecodeError:
            # Try with different encoding
            try:
                with open(file_path, "r", encoding="latin-1") as f:
                    return f.read().strip()
            except Exception as e:
                logger.error(f"Error reading TXT file: {e}")
                raise ValueError(f"Failed to read text file: {e}")

    def _extract_from_docx(self, file_path: str) -> str:
        """Extract text from DOCX file.
        
        Args:
            file_path: Path to DOCX file
            
        Returns:
            Extracted text
        """
        try:
            doc = docx.Document(file_path)
            paragraphs = [para.text for para in doc.paragraphs]
            return "\n".join(paragraphs).strip()
        except Exception as e:
            logger.error(f"Error extracting DOCX text: {e}")
            raise ValueError(f"Failed to extract text from DOCX: {e}")

    def chunk_text(self, text: str, chunk_size: int, overlap: int) -> List[str]:
        """Split text into overlapping chunks.
        
        Args:
            text: Text to chunk
            chunk_size: Maximum chunk size in characters
            overlap: Number of overlapping characters between chunks
            
        Returns:
            List of text chunks
        """
        if not text:
            return []
        
        chunks = []
        start = 0
        text_length = len(text)
        
        while start < text_length:
            # Calculate end position
            end = start + chunk_size
            
            # If this is not the last chunk, try to break at a sentence or word boundary
            if end < text_length:
                # Look for sentence boundary (. ! ?)
                sentence_end = max(
                    text.rfind(". ", start, end),
                    text.rfind("! ", start, end),
                    text.rfind("? ", start, end),
                )
                
                if sentence_end > start:
                    end = sentence_end + 1
                else:
                    # Look for word boundary
                    space_pos = text.rfind(" ", start, end)
                    if space_pos > start:
                        end = space_pos
            
            # Extract chunk
            chunk = text[start:end].strip()
            if chunk:
                chunks.append(chunk)
            
            # Move to next chunk with overlap
            prev_start = start
            start = end - overlap if overlap > 0 else end
            
            # Prevent infinite loop
            if start <= prev_start:
                start = end
        
        return chunks

    async def process_document(
        self,
        file_path: str,
        user_id: str,
        filename: str,
        delete_after_processing: bool = True,
    ) -> int:
        """Process a document: extract text, chunk, embed, and store.
        
        Args:
            file_path: Path to the uploaded file
            user_id: User identifier
            filename: Original filename
            delete_after_processing: Whether to delete file after processing
            
        Returns:
            Number of chunks created
            
        Raises:
            Exception: If processing fails
        """
        try:
            logger.info(f"Processing document: {filename} for user {user_id}")
            
            # Extract text
            text = self.extract_text_from_file(file_path)
            if not text:
                raise ValueError("No text content found in document")
            
            # Chunk text
            chunks = self.chunk_text(text, self.chunk_size, self.chunk_overlap)
            logger.info(f"Created {len(chunks)} chunks from {filename}")
            
            if not chunks:
                raise ValueError("No chunks created from document")
            
            # Generate embeddings
            embeddings = await self.embedding_service.embed_batch(chunks)
            
            # Create document objects
            documents = []
            for idx, (chunk, embedding) in enumerate(zip(chunks, embeddings)):
                doc = Document(
                    id=str(uuid.uuid4()),
                    text=chunk,
                    embedding=embedding,
                    metadata={
                        "filename": filename,
                        "chunk_index": idx,
                        "total_chunks": len(chunks),
                    },
                )
                documents.append(doc)
            
            # Store in vector database
            self.vectordb_service.add_documents(documents, user_id)
            
            logger.info(f"Successfully processed {filename}: {len(chunks)} chunks")
            
            return len(chunks)
            
        except Exception as e:
            logger.error(f"Error processing document {filename}: {e}")
            raise
        finally:
            # Clean up file if requested
            if delete_after_processing and os.path.exists(file_path):
                try:
                    os.remove(file_path)
                    logger.info(f"Deleted file: {file_path}")
                except Exception as e:
                    logger.warning(f"Failed to delete file {file_path}: {e}")

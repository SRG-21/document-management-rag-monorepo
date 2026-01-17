"""LLM service using Hugging Face Inference Providers API with SSE streaming support."""

import json
import logging
import time
from typing import AsyncGenerator, List, Optional

from huggingface_hub import InferenceClient
from huggingface_hub.utils import HfHubHTTPError

from app.config import Settings
from app.models import ChatMessage

logger = logging.getLogger(__name__)


class LLMService:
    """Service for generating text using Hugging Face Inference Providers API."""

    def __init__(self, settings: Settings):
        """Initialize the LLM service.
        
        Args:
            settings: Application settings
        """
        self.settings = settings
        self.model_name = settings.HF_LLM_MODEL
        # Initialize InferenceClient for Inference Providers API
        self.client = InferenceClient(
            token=settings.HF_API_TOKEN,
        )
        self.max_retries = settings.HF_MAX_RETRIES
        self.retry_delay = settings.HF_RETRY_DELAY

    def _build_prompt(
        self,
        query: str,
        context: Optional[List[str]] = None,
        conversation_history: Optional[List[ChatMessage]] = None,
    ) -> List[dict]:
        """Build chat messages for the LLM.
        
        Args:
            query: User query
            context: Retrieved context documents
            conversation_history: Previous conversation messages
            
        Returns:
            List of chat messages
        """
        messages = []
        
        # System message with strict instructions
        if context:
            context_text = "\n\n---\n\n".join([f"Document excerpt {i+1}:\n{ctx}" for i, ctx in enumerate(context)])
            system_content = f"""You are a precise AI assistant that answers questions based ONLY on the provided context. Follow these rules strictly:

1. ONLY use information that is explicitly stated in the context below
2. If the answer is not in the context, say "I cannot find this information in the provided documents"
3. Do NOT make assumptions or use external knowledge
4. Quote specific values, numbers, or facts directly from the context when available
5. If asked about something not in the context, do NOT speculate or provide general information

Context:
{context_text}

Answer the user's question using ONLY the information above."""
        else:
            system_content = "You are a helpful AI assistant. Answer questions accurately and concisely."
        
        messages.append({"role": "system", "content": system_content})
        
        # Add conversation history (limit to last 5 exchanges to avoid context overflow)
        if conversation_history:
            recent_history = conversation_history[-10:]  # Last 5 Q&A pairs
            for msg in recent_history:
                messages.append({"role": msg.role, "content": msg.content})
        
        # Add current query
        messages.append({"role": "user", "content": query})
        
        return messages

    async def generate_response(
        self,
        query: str,
        context: Optional[List[str]] = None,
        conversation_history: Optional[List[ChatMessage]] = None,
        max_tokens: int = 512,
        stream: bool = True,
    ) -> AsyncGenerator[str, None]:
        """Generate a response with SSE streaming support.
        
        Args:
            query: User query
            context: Retrieved context documents
            conversation_history: Previous conversation messages
            max_tokens: Maximum tokens to generate
            stream: Whether to stream the response
            
        Yields:
            SSE-formatted chunks
        """
        messages = self._build_prompt(query, context, conversation_history)
        
        for attempt in range(self.max_retries):
            try:
                if stream:
                    # Streaming response
                    async for chunk in self._stream_response(messages, max_tokens):
                        yield chunk
                    return
                else:
                    # Non-streaming response
                    response = await self._get_response(messages, max_tokens)
                    yield self._format_sse_chunk(response)
                    yield self._format_sse_done()
                    return
                    
            except HfHubHTTPError as e:
                if e.response.status_code == 429:  # Rate limit
                    error_msg = "Rate limit exceeded. Please try again later."
                    logger.warning(f"Rate limited on attempt {attempt + 1}")
                    
                    if attempt < self.max_retries - 1:
                        wait_time = self.retry_delay * (2 ** attempt)
                        yield self._format_sse_error(f"Rate limited, retrying in {wait_time}s...")
                        time.sleep(wait_time)
                    else:
                        yield self._format_sse_error(error_msg)
                        yield self._format_sse_done()
                        return
                        
                elif e.response.status_code >= 500:  # Server error
                    if attempt < self.max_retries - 1:
                        wait_time = self.retry_delay * (2 ** attempt)
                        logger.warning(f"Server error, retrying in {wait_time}s")
                        yield self._format_sse_error(f"Server error, retrying in {wait_time}s...")
                        time.sleep(wait_time)
                    else:
                        yield self._format_sse_error("Service temporarily unavailable")
                        yield self._format_sse_done()
                        return
                else:
                    logger.error(f"HF API error: {e}")
                    yield self._format_sse_error(f"API error: {str(e)}")
                    yield self._format_sse_done()
                    return
                    
            except Exception as e:
                logger.error(f"Error generating response: {e}")
                yield self._format_sse_error(f"Error: {str(e)}")
                yield self._format_sse_done()
                return

    async def _stream_response(
        self,
        messages: List[dict],
        max_tokens: int,
    ) -> AsyncGenerator[str, None]:
        """Stream response from HF Inference Providers API.
        
        Args:
            messages: Chat messages
            max_tokens: Maximum tokens to generate
            
        Yields:
            SSE-formatted chunks
        """
        try:
            # Use chat.completions.create() with streaming (Inference Providers API)
            stream = self.client.chat.completions.create(
                model=self.model_name,
                messages=messages,
                max_tokens=max_tokens,
                temperature=0.1,  # Low temperature for more factual, less creative responses
                top_p=0.9,  # Nucleus sampling for better coherence
                stream=True,
            )
            
            for chunk in stream:
                if chunk.choices and len(chunk.choices) > 0:
                    delta = chunk.choices[0].delta
                    if hasattr(delta, 'content') and delta.content:
                        yield self._format_sse_chunk(delta.content)
            
            # Send completion signal
            yield self._format_sse_done()
            
        except Exception as e:
            logger.error(f"Streaming error: {e}")
            raise

    async def _get_response(
        self,
        messages: List[dict],
        max_tokens: int,
    ) -> str:
        """Get non-streaming response from HF Inference Providers API.
        
        Args:
            messages: Chat messages
            max_tokens: Maximum tokens to generate
            
        Returns:
            Generated text
        """
        response = self.client.chat.completions.create(
            model=self.model_name,
            messages=messages,
            max_tokens=max_tokens,
            temperature=0.1,  # Low temperature for more factual responses
            top_p=0.9,
            stream=False,
        )
        
        if response.choices and len(response.choices) > 0:
            return response.choices[0].message.content
        
        return "No response generated"

    def _format_sse_chunk(self, content: str) -> str:
        """Format a chunk as SSE data.
        
        Args:
            content: Content to send
            
        Returns:
            SSE-formatted string
        """
        data = json.dumps({"chunk": content})
        return f"data: {data}\n\n"

    def _format_sse_done(self) -> str:
        """Format completion signal as SSE data.
        
        Returns:
            SSE-formatted completion signal
        """
        data = json.dumps({"done": True})
        return f"data: {data}\n\n"

    def _format_sse_error(self, error: str) -> str:
        """Format error as SSE data.
        
        Args:
            error: Error message
            
        Returns:
            SSE-formatted error
        """
        data = json.dumps({"error": error})
        return f"data: {data}\n\n"

    async def generate_simple(
        self,
        prompt: str,
        max_tokens: int = 512,
    ) -> str:
        """Generate a simple non-streaming response.
        
        Args:
            prompt: Input prompt
            max_tokens: Maximum tokens to generate
            
        Returns:
            Generated text
        """
        messages = [{"role": "user", "content": prompt}]
        return await self._get_response(messages, max_tokens)

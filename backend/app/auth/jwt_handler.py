"""JWT authentication handler."""

import logging
from datetime import datetime, timedelta
from typing import Optional

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config import Settings, get_settings

logger = logging.getLogger(__name__)

security = HTTPBearer()


class JWTHandler:
    """Handle JWT token creation and validation."""

    def __init__(self, settings: Settings):
        """Initialize JWT handler.
        
        Args:
            settings: Application settings
        """
        self.secret = settings.JWT_SECRET
        self.algorithm = settings.JWT_ALGORITHM
        self.expiration_minutes = settings.JWT_EXPIRATION_MINUTES

    def create_token(self, user_id: str, additional_claims: Optional[dict] = None) -> str:
        """Create a JWT token.
        
        Args:
            user_id: User identifier
            additional_claims: Additional claims to include in token
            
        Returns:
            Encoded JWT token
        """
        payload = {
            "user_id": user_id,
            "exp": datetime.utcnow() + timedelta(minutes=self.expiration_minutes),
            "iat": datetime.utcnow(),
        }
        
        if additional_claims:
            payload.update(additional_claims)
        
        token = jwt.encode(payload, self.secret, algorithm=self.algorithm)
        return token

    def decode_token(self, token: str) -> dict:
        """Decode and validate a JWT token.
        
        Args:
            token: JWT token to decode
            
        Returns:
            Decoded token payload
            
        Raises:
            HTTPException: If token is invalid or expired
        """
        try:
            payload = jwt.decode(token, self.secret, algorithms=[self.algorithm])
            return payload
        except jwt.ExpiredSignatureError:
            logger.warning("Token expired")
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Token has expired",
                headers={"WWW-Authenticate": "Bearer"},
            )
        except jwt.InvalidTokenError as e:
            logger.warning(f"Invalid token: {e}")
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid authentication token",
                headers={"WWW-Authenticate": "Bearer"},
            )


async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    settings: Settings = Depends(get_settings),
) -> str:
    """Dependency to get current authenticated user.
    
    Args:
        credentials: HTTP authorization credentials
        settings: Application settings
        
    Returns:
        User ID from token
        
    Raises:
        HTTPException: If authentication fails
    """
    jwt_handler = JWTHandler(settings)
    token = credentials.credentials
    payload = jwt_handler.decode_token(token)
    
    user_id = payload.get("user_id")
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token payload",
            headers={"WWW-Authenticate": "Bearer"},
        )
    
    return user_id


# Optional: For development/testing, allow bypassing auth
async def get_current_user_optional(
    settings: Settings = Depends(get_settings),
) -> str:
    """Development-only: Return a default user ID.
    
    Args:
        settings: Application settings
        
    Returns:
        Default user ID for development
    """
    if settings.DEBUG:
        return "dev-user"
    
    # In production, this should use the real authentication
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Authentication required",
    )

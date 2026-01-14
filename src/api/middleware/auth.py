"""
API Key Authentication Middleware.

Provides Bearer token validation for API endpoints with support for
both single master key and multi-tenant API key management.
"""

import hashlib
import logging
import secrets
from datetime import datetime
from typing import Optional, Dict, Any
from dataclasses import dataclass

from fastapi import HTTPException, Security, Depends, Request
from fastapi.security import APIKeyHeader, HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from ...utils.config import get_settings

logger = logging.getLogger(__name__)

# Security schemes
api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)
bearer_scheme = HTTPBearer(auto_error=False)


@dataclass
class APIKeyData:
    """Data associated with a validated API key."""
    key_id: Optional[str] = None
    key_hash: str = ""
    user_id: Optional[str] = None
    tier_override: Optional[str] = None
    rate_limit_rpm: int = 100
    rate_limit_tpm: int = 100000  # tokens per minute
    monthly_budget: Optional[float] = None
    current_spend: float = 0.0
    is_admin: bool = False
    metadata: Dict[str, Any] = None

    def __post_init__(self):
        if self.metadata is None:
            self.metadata = {}


class APIKeyAuth:
    """
    API Key authentication handler.

    Supports multiple authentication methods:
    1. Bearer token (Authorization: Bearer <key>)
    2. X-API-Key header
    3. Master API key from environment (for backwards compatibility)
    4. Database-stored API keys (for multi-tenant)
    """

    def __init__(
        self,
        require_auth: bool = True,
        allow_master_key: bool = True,
        check_database: bool = True,
    ):
        """
        Initialize authentication handler.

        Args:
            require_auth: If True, reject requests without valid auth
            allow_master_key: If True, accept master key from env
            check_database: If True, look up keys in database
        """
        self.require_auth = require_auth
        self.allow_master_key = allow_master_key
        self.check_database = check_database
        self._master_key_hash: Optional[str] = None

    def _hash_key(self, key: str) -> str:
        """Create a secure hash of an API key."""
        return hashlib.sha256(key.encode()).hexdigest()

    def _constant_time_compare(self, a: str, b: str) -> bool:
        """Compare strings in constant time to prevent timing attacks."""
        return secrets.compare_digest(a, b)

    async def _validate_master_key(self, key: str) -> Optional[APIKeyData]:
        """Validate against master API key from environment."""
        settings = get_settings()
        master_key = settings.api_key

        if not master_key:
            return None

        if self._master_key_hash is None:
            self._master_key_hash = self._hash_key(master_key)

        key_hash = self._hash_key(key)

        if self._constant_time_compare(key_hash, self._master_key_hash):
            return APIKeyData(
                key_id="master",
                key_hash=key_hash,
                is_admin=True,
                rate_limit_rpm=10000,  # Higher limits for master key
                rate_limit_tpm=1000000,
            )
        return None

    async def _validate_database_key(
        self,
        key: str,
        session: Optional[AsyncSession] = None,
    ) -> Optional[APIKeyData]:
        """Validate API key against database."""
        if not session:
            return None

        key_hash = self._hash_key(key)

        try:
            # Import here to avoid circular dependency
            from ...db.models import APIKey

            result = await session.execute(
                select(APIKey).where(
                    APIKey.key_hash == key_hash,
                    APIKey.is_active == True,
                )
            )
            db_key = result.scalar_one_or_none()

            if db_key:
                # Check if rate limited
                if db_key.is_rate_limited and db_key.rate_limited_until:
                    if datetime.utcnow() < db_key.rate_limited_until:
                        raise HTTPException(
                            status_code=429,
                            detail={
                                "error": "rate_limit_exceeded",
                                "message": "API key is temporarily rate limited",
                                "retry_after": db_key.rate_limited_until.isoformat(),
                            }
                        )
                    else:
                        # Rate limit expired, reset
                        db_key.is_rate_limited = False
                        db_key.rate_limited_until = None

                # Check budget
                if db_key.monthly_budget and db_key.current_month_spend >= db_key.monthly_budget:
                    raise HTTPException(
                        status_code=402,
                        detail={
                            "error": "budget_exceeded",
                            "message": "Monthly budget exceeded for this API key",
                            "budget": float(db_key.monthly_budget),
                            "spent": float(db_key.current_month_spend),
                        }
                    )

                return APIKeyData(
                    key_id=str(db_key.id),
                    key_hash=key_hash,
                    user_id=db_key.user_id,
                    tier_override=db_key.tier_override,
                    rate_limit_rpm=db_key.rate_limit_rpm or 100,
                    rate_limit_tpm=db_key.rate_limit_tpm or 100000,
                    monthly_budget=float(db_key.monthly_budget) if db_key.monthly_budget else None,
                    current_spend=float(db_key.current_month_spend) if db_key.current_month_spend else 0.0,
                    is_admin=db_key.is_admin,
                    metadata={
                        "name": db_key.name,
                        "provider": db_key.provider,
                        "created_at": db_key.created_at.isoformat() if db_key.created_at else None,
                    }
                )
        except HTTPException:
            raise
        except Exception as e:
            logger.warning(f"Database key validation error: {e}")

        return None

    async def validate(
        self,
        key: str,
        session: Optional[AsyncSession] = None,
    ) -> Optional[APIKeyData]:
        """
        Validate an API key.

        Args:
            key: The API key to validate
            session: Optional database session for DB key lookup

        Returns:
            APIKeyData if valid, None otherwise
        """
        if not key:
            return None

        # Try master key first (fastest)
        if self.allow_master_key:
            result = await self._validate_master_key(key)
            if result:
                logger.debug("Authenticated with master key")
                return result

        # Try database lookup
        if self.check_database and session:
            result = await self._validate_database_key(key, session)
            if result:
                logger.debug(f"Authenticated with database key: {result.key_id}")
                return result

        return None


# Global auth handler instance
_auth_handler = APIKeyAuth()


async def get_api_key(
    request: Request,
    x_api_key: Optional[str] = Security(api_key_header),
    bearer: Optional[HTTPAuthorizationCredentials] = Security(bearer_scheme),
) -> Optional[str]:
    """
    Extract API key from request headers.

    Supports:
    - Authorization: Bearer <key>
    - X-API-Key: <key>
    """
    # Try Bearer token first
    if bearer and bearer.credentials:
        return bearer.credentials

    # Try X-API-Key header
    if x_api_key:
        return x_api_key

    return None


async def verify_api_key(
    request: Request,
    api_key: Optional[str] = Depends(get_api_key),
) -> APIKeyData:
    """
    Dependency that validates API key and returns key data.

    Raises HTTPException 401 if authentication fails.
    """
    settings = get_settings()

    # Check if auth is required
    if settings.environment == "development" and not settings.api_key:
        # Allow unauthenticated in dev mode without master key
        return APIKeyData(
            key_id="dev-mode",
            key_hash="",
            is_admin=True,
        )

    if not api_key:
        raise HTTPException(
            status_code=401,
            detail={
                "error": "authentication_required",
                "message": "API key is required. Use 'Authorization: Bearer <key>' or 'X-API-Key: <key>' header.",
            }
        )

    # Get database session if available
    session = None
    if hasattr(request.state, "db_session"):
        session = request.state.db_session

    # Validate the key
    key_data = await _auth_handler.validate(api_key, session)

    if not key_data:
        raise HTTPException(
            status_code=401,
            detail={
                "error": "invalid_api_key",
                "message": "The provided API key is invalid or has been revoked.",
            }
        )

    # Attach key data to request state for downstream use
    request.state.api_key_data = key_data

    return key_data


async def get_current_api_key(
    request: Request,
) -> Optional[APIKeyData]:
    """
    Get API key data from request state (after validation).

    Returns None if not authenticated.
    """
    return getattr(request.state, "api_key_data", None)


def require_admin(
    api_key: APIKeyData = Depends(verify_api_key),
) -> APIKeyData:
    """
    Dependency that requires admin privileges.

    Raises HTTPException 403 if not admin.
    """
    if not api_key.is_admin:
        raise HTTPException(
            status_code=403,
            detail={
                "error": "admin_required",
                "message": "This endpoint requires admin privileges.",
            }
        )
    return api_key

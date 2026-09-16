"""Authentication Endpoints: Login, Refresh Token, User Registration, and Profile."""

import logging
from datetime import timedelta
from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response, status
from jose import JWTError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.api.schemas.auth import (
    RefreshTokenRequest,
    TokenResponse,
    UserCreateRequest,
    UserLoginRequest,
    UserResponse,
)
from app.core.config import settings
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_refresh_token,
    hash_password,
    limiter,
    verify_password,
)
from app.database.models import User
from app.database.session import get_db

logger = logging.getLogger("app.api.routes.auth")
router = APIRouter(prefix="/auth", tags=["Authentication"])

REFRESH_COOKIE_NAME = "refresh_token"
REFRESH_TOKEN_EXPIRE_DAYS = 7


def mask_email(email: str) -> str:
    """Mask email for privacy-preserving logging: 'user@example.com' -> 'u***@example.com'."""
    if not email or "@" not in email:
        return "***"
    local, domain = email.split("@", 1)
    masked_local = f"{local[0]}***" if local else "***"
    return f"{masked_local}@{domain}"


# ==============================================================================
# 1. User Registration (Initial Dashboard Setup - Rate Limited)
# ==============================================================================
@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register new dashboard user"
)
@limiter.limit("10/hour")
async def register_user(
    request: Request,
    response: Response,
    payload: UserCreateRequest,
    db: AsyncSession = Depends(get_db)
) -> User:
    """Register a new user account with bcrypt-hashed credentials."""
    existing_user = await db.execute(select(User).where(User.email == payload.email))
    if existing_user.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A user with this email already exists."
        )

    user = User(
        email=payload.email,
        hashed_password=hash_password(payload.password),
        is_active=True,
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)
    logger.info("Registered new user account: %s", mask_email(user.email))
    return user


# ==============================================================================
# 2. Login Endpoint (Rate Limited to Prevent Brute Force)
# ==============================================================================
@router.post(
    "/login",
    response_model=TokenResponse,
    summary="Dashboard Login with Rate Limiting"
)
@limiter.limit("5/minute")
async def login(
    request: Request,
    response: Response,
    payload: UserLoginRequest,
    db: AsyncSession = Depends(get_db)
) -> TokenResponse:
    """Authenticate user credentials and issue short-lived access token + httpOnly refresh cookie.

    Rate limited to 5 attempts per minute per IP address.
    """
    result = await db.execute(select(User).where(User.email == payload.email))
    user = result.scalar_one_or_none()

    if not user or not verify_password(payload.password, user.hashed_password):
        logger.warning("Failed login attempt for email: %s", mask_email(payload.email))
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is inactive",
        )

    # 1. Generate short-lived access token (~15 minutes)
    access_token = create_access_token(
        subject=user.id,
        expires_delta=timedelta(minutes=15),
        extra_claims={"email": user.email}
    )

    # 2. Generate longer-lived refresh token (7 days)
    refresh_token = create_refresh_token(
        subject=user.id,
        expires_delta=timedelta(days=REFRESH_TOKEN_EXPIRE_DAYS)
    )

    # 3. Store refresh token in secure httpOnly cookie
    is_production = settings.ENVIRONMENT.lower() in ("production", "prod")
    response.set_cookie(
        key=REFRESH_COOKIE_NAME,
        value=refresh_token,
        httponly=True,
        secure=is_production,
        samesite="lax",
        max_age=REFRESH_TOKEN_EXPIRE_DAYS * 24 * 60 * 60,
        path=f"{settings.API_V1_PREFIX}/auth",
    )

    logger.info("Successful login for user: %s", mask_email(user.email))
    return TokenResponse(
        access_token=access_token,
        token_type="bearer",
        expires_in=900,
    )


# ==============================================================================
# 3. Refresh Token Endpoint
# ==============================================================================
@router.post(
    "/refresh",
    response_model=TokenResponse,
    summary="Exchange Refresh Token for new Access Token"
)
async def refresh_access_token(
    request: Request,
    response: Response,
    payload: RefreshTokenRequest | None = None,
    db: AsyncSession = Depends(get_db)
) -> TokenResponse:
    """Validate refresh token from httpOnly cookie (or body fallback) and issue a new access token."""
    token = request.cookies.get(REFRESH_COOKIE_NAME)
    if not token and payload and payload.refresh_token:
        token = payload.refresh_token

    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing refresh token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        token_payload = decode_refresh_token(token)
        user_id = token_payload.get("sub")
        if not user_id:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh token")
    except JWTError as exc:
        logger.warning(f"Invalid or expired refresh token: {exc}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired refresh token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()

    if not user or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User account is invalid or inactive")

    # Issue new 15-minute access token
    new_access_token = create_access_token(
        subject=user.id,
        expires_delta=timedelta(minutes=15),
        extra_claims={"email": user.email}
    )

    return TokenResponse(
        access_token=new_access_token,
        token_type="bearer",
        expires_in=900,
    )


# ==============================================================================
# 4. Authenticated User Profile
# ==============================================================================
@router.get(
    "/me",
    response_model=UserResponse,
    summary="Get Current User Profile"
)
async def get_me(current_user: User = Depends(get_current_user)) -> User:
    """Return the profile of the currently authenticated dashboard user."""
    return current_user


# ==============================================================================
# 5. Logout
# ==============================================================================
@router.post(
    "/logout",
    summary="Clear refresh token cookie"
)
async def logout(response: Response) -> dict[str, str]:
    """Clear httpOnly refresh token cookie to terminate session."""
    response.delete_cookie(
        key=REFRESH_COOKIE_NAME,
        path=f"{settings.API_V1_PREFIX}/auth",
    )
    return {"message": "Successfully logged out"}

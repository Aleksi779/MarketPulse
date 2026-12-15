from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.security import (
    clear_auth_cookie,
    create_access_token,
    enforce_rate_limit,
    get_current_user,
    hash_password,
    set_auth_cookie,
    verify_password,
)
from app.db.models import User
from app.db.session import get_db
from app.schemas.auth import LoginRequest, RegisterRequest, TokenResponse, UserResponse
from app.services.parser_templates import add_shared_parsers_for_user
from app.services.managed_alerts import add_managed_price_alert

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/auth", tags=["Authentication"])


def token_response(user: User, response: Response) -> TokenResponse:
    token = create_access_token(user)
    set_auth_cookie(response, token)
    return TokenResponse(
        access_token=token,
        expires_in=settings.access_token_minutes * 60,
        user=UserResponse.model_validate(user),
    )


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
async def register(payload: RegisterRequest, request: Request, response: Response, db: AsyncSession = Depends(get_db)):
    await enforce_rate_limit(request, "register", limit=5, window_seconds=3600)
    email = payload.email.lower().strip()
    if await db.scalar(select(User.id).where(User.email == email)):
        raise HTTPException(status_code=409, detail="An account with this email already exists")
    user = User(email=email, hashed_password=hash_password(payload.password), full_name=payload.full_name.strip())
    db.add(user)
    await db.flush()
    add_managed_price_alert(db, user)
    try:
        await add_shared_parsers_for_user(db, user)
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(status_code=409, detail="An account with this email already exists") from exc
    await db.refresh(user)
    if settings.seed_demo_data:
        try:
            from app.services.demo_seed import seed_demo_for_user

            await seed_demo_for_user(db, user)
        except Exception:
            logger.exception("Demo data seed failed", extra={"request_id": getattr(request.state, "request_id", None)})
    return token_response(user, response)


@router.post("/login", response_model=TokenResponse)
async def login(payload: LoginRequest, request: Request, response: Response, db: AsyncSession = Depends(get_db)):
    await enforce_rate_limit(request, "login", limit=8, window_seconds=300)
    user = await db.scalar(select(User).where(User.email == payload.email.lower().strip()))
    if user is None or not verify_password(payload.password, user.hashed_password):
        raise HTTPException(status_code=401, detail="Email or password is incorrect")
    if not user.is_active:
        raise HTTPException(status_code=403, detail="This account is disabled")
    return token_response(user, response)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(response: Response):
    clear_auth_cookie(response)
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@router.get("/me", response_model=UserResponse)
async def current_user(user: User = Depends(get_current_user)):
    return user


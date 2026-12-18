import uuid
from fastapi import APIRouter, HTTPException, status, Depends, Header
from typing import Optional

from app.models.user import SessionResponse, SessionRequest
from app.core.security import verify_token
from app.services.llm_service import llm_service

router = APIRouter(prefix="/session", tags=["session"])


async def get_current_user(authorization: Optional[str] = Header(None)):
    """Dependency to verify JWT token and get current user."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid authorization header"
        )
    
    token = authorization[7:]  # Remove "Bearer " prefix
    payload = verify_token(token)
    user_id = payload.get("sub")
    
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token"
        )
    
    return user_id


@router.post("/token", response_model=SessionResponse)
async def get_session_token(current_user: str = Depends(get_current_user)):
    """Create or get session token for user."""
    session_id = str(uuid.uuid4())
    
    # Initialize session in LLM service
    await llm_service.get_or_create_session(session_id, current_user)
    
    # For now, return the JWT as session token (in production, create separate session token)
    from app.core.security import create_access_token
    from datetime import timedelta
    
    session_token = create_access_token(
        data={"session_id": session_id, "user_id": current_user},
        expires_delta=timedelta(hours=24)
    )
    
    return {
        "session_id": session_id,
        "token": session_token,
        "user_id": current_user
    }


@router.get("/info")
async def get_session_info(
    session_id: str,
    current_user: str = Depends(get_current_user)
):
    """Get session information."""
    session_info = await llm_service.get_session_info(session_id)
    return session_info


@router.delete("/clear")
async def clear_session(
    session_id: str,
    current_user: str = Depends(get_current_user)
):
    """Clear session memory."""
    success = await llm_service.clear_session(session_id)
    return {"cleared": success, "session_id": session_id}

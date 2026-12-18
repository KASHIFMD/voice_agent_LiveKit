from fastapi import APIRouter, HTTPException, status, Depends, Header
from typing import Optional
from datetime import datetime

from app.models.user import AgentRequest, AgentResponse
from app.services.llm_service import llm_service
from app.core.security import verify_token

router = APIRouter(prefix="/agent", tags=["agent"])


async def get_current_user(authorization: Optional[str] = Header(None)):
    """Dependency to verify JWT token and get current user."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid authorization header"
        )
    
    token = authorization[7:]
    payload = verify_token(token)
    user_id = payload.get("sub")
    
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token"
        )
    
    return user_id


@router.post("/respond", response_model=AgentResponse)
async def agent_respond(
    request: AgentRequest,
    current_user: str = Depends(get_current_user)
):
    """
    Get AI response for user message.
    
    Input:
    {
        "session_id": "uuid",
        "text": "user message"
    }
    
    Output:
    {
        "session_id": "uuid",
        "response": "ai response text",
        "timestamp": "2024-01-01T00:00:00"
    }
    """
    
    if not request.text or len(request.text.strip()) == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Text cannot be empty"
        )
    
    # Get or create session
    await llm_service.get_or_create_session(request.session_id, current_user)
    
    # Get AI response
    response_text = await llm_service.get_agent_response(
        request.session_id,
        request.text
    )
    
    return {
        "session_id": request.session_id,
        "response": response_text,
        "timestamp": datetime.utcnow()
    }

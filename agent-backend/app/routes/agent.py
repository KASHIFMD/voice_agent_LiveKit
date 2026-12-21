import json
import logging

import httpx
from fastapi import APIRouter, HTTPException, status, Depends, Header
from typing import Optional
from datetime import datetime

from app.models.user import AgentRequest, AgentResponse
from app.services.llm_service import llm_service
from app.core.config import settings
from app.core.security import verify_token
from app.services.voice_tuning import load_tuning

logger = logging.getLogger(__name__)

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


@router.post("/autosuggest", response_model=AgentResponse)
async def agent_autosuggest(
    request: AgentRequest,
    current_user: str = Depends(get_current_user),
):
    """Send the speech transcript to AI search and return that API body as the result."""
    user_query = (request.text or "").strip()
    if not user_query:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Text cannot be empty",
        )
    if not settings.AI_SEARCH_API_KEY:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI search is not configured",
        )

    search = load_tuning()["autosuggest"]["search"]
    payload = {
        "chat_id": request.session_id,
        "mobile_number": "",
        "user_query": user_query,
        "model": search["model"] or settings.AI_SEARCH_MODEL,
        "lat": None,
        "long": None,
        "city": search["city"] or settings.AI_SEARCH_CITY,
        "area": search["area"],
        "search_location": {
            "city": "",
            "area": "",
            "latitude": None,
            "longitude": None,
        },
        "user_data": None,
    }
    try:
        async with httpx.AsyncClient(timeout=float(search["timeout_seconds"])) as client:
            response = await client.post(
                settings.AI_SEARCH_URL,
                headers={
                    "X-API-Key": settings.AI_SEARCH_API_KEY,
                    "Content-Type": "application/json",
                },
                json=payload,
            )
            response.raise_for_status()
    except Exception:
        logger.exception("AI search failed for session %s", request.session_id)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="AI search did not return a result",
        )

    try:
        body = response.json()
        text = json.dumps(body, ensure_ascii=False, indent=2)
    except ValueError:
        text = response.text
    return {
        "session_id": request.session_id,
        "response": text,
        "timestamp": datetime.utcnow(),
    }

import json
import logging
import uuid
from typing import Optional

from fastapi import APIRouter, Depends, Header
from livekit.api import (
    AccessToken,
    RoomAgentDispatch,
    RoomConfiguration,
    VideoGrants,
)

from app.core.config import settings
from app.routes.session import get_current_user
from app.services.llm_service import llm_service

router = APIRouter(prefix="/livekit", tags=["livekit"])
logger = logging.getLogger(__name__)


def _log_step(message: str) -> None:
    logger.info("#################################")
    logger.info("#################################")
    logger.info("#################################")
    logger.info(message)
    logger.info("#################################")
    logger.info("#################################")
    logger.info("#################################")


@router.post("/token")
async def create_livekit_token(
    current_user: str = Depends(get_current_user),
    authorization: Optional[str] = Header(None),
):
    """Create an app session and a LiveKit room token that dispatches the voice worker."""
    user_token = authorization[7:]
    session_id = str(uuid.uuid4())
    await llm_service.get_or_create_session(session_id, current_user)

    room = f"voice-{session_id}"
    metadata = json.dumps({"user_token": user_token, "session_id": session_id})
    room_config = RoomConfiguration(
        metadata=metadata,
        agents=[RoomAgentDispatch(agent_name="voice", metadata=metadata)],
    )
    token = (
        AccessToken(settings.LIVEKIT_API_KEY, settings.LIVEKIT_API_SECRET)
        .with_identity(current_user)
        .with_name(current_user)
        .with_grants(
            VideoGrants(
                room_join=True,
                room=room,
                can_publish=True,
                can_subscribe=True,
            )
        )
        .with_room_config(room_config)
        .to_jwt()
    )
    _log_step("Step 2. Start creates the room successfully completed")
    return {
        "url": settings.LIVEKIT_PUBLIC_URL,
        "token": token,
        "room": room,
    }

import json
import logging
import uuid
from typing import Optional

from fastapi import APIRouter, Body, Depends, Header, Request
from pydantic import BaseModel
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


class LivekitTokenRequest(BaseModel):
    mode: str = "voice"


logger = logging.getLogger(__name__)


def _browser_livekit_url(request: Request) -> str:
    """URL the browser should open. localhost stays on 7880; any other host is reachable from that host."""
    proto = (request.headers.get("x-forwarded-proto") or request.url.scheme).split(",")[0].strip()
    host_header = request.headers.get("x-forwarded-host") or request.headers.get("host") or ""
    hostname = host_header.split(":")[0].strip() or "localhost"
    if proto == "https":
        port = settings.LIVEKIT_PUBLIC_HTTPS_PORT
        return f"wss://{hostname}:{port}"
    if hostname in ("localhost", "127.0.0.1"):
        return settings.LIVEKIT_PUBLIC_URL
    return f"ws://{hostname}:7880"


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
    request: Request,
    current_user: str = Depends(get_current_user),
    authorization: Optional[str] = Header(None),
    body: LivekitTokenRequest = Body(default=LivekitTokenRequest()),
):
    """Create an app session and a LiveKit room token that dispatches the voice worker."""
    user_token = authorization[7:]
    session_id = str(uuid.uuid4())
    mode = body.mode if body.mode in ("voice", "autosuggest") else "voice"
    await llm_service.get_or_create_session(session_id, current_user)

    room = f"voice-{session_id}"
    metadata = json.dumps({"user_token": user_token, "session_id": session_id, "mode": mode})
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
        "url": _browser_livekit_url(request),
        "token": token,
        "room": room,
    }

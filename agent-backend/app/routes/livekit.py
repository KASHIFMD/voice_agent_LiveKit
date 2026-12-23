import json
import logging
import uuid
from typing import Optional

from fastapi import APIRouter, Body, Depends, Header, HTTPException, Request
from pydantic import BaseModel
from livekit.api import (
    AccessToken,
    DeleteRoomRequest,
    ListParticipantsRequest,
    ListRoomsRequest,
    LiveKitAPI,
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
    noise_cancellation: bool = False
    noise_cancellation_mode: str | None = None


NOISE_MODES = ("off", "dfn3", "voxlock")


def _noise_mode(body: LivekitTokenRequest) -> str:
    requested = (body.noise_cancellation_mode or "").strip().lower()
    if requested in NOISE_MODES:
        return requested
    return "dfn3" if body.noise_cancellation else "off"


class MonitorTokenRequest(BaseModel):
    room: str | None = None


class EndCallRequest(BaseModel):
    room: str | None = None


logger = logging.getLogger(__name__)
_active_rooms: dict[str, str] = {}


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


def _livekit_http_url() -> str:
    url = settings.LIVEKIT_URL.strip()
    if url.startswith("ws://"):
        return "http://" + url[5:]
    if url.startswith("wss://"):
        return "https://" + url[6:]
    return url


async def _with_livekit(callback):
    client = LiveKitAPI(
        _livekit_http_url(),
        settings.LIVEKIT_API_KEY,
        settings.LIVEKIT_API_SECRET,
    )
    try:
        return await callback(client)
    finally:
        await client.aclose()


async def _identity_in_room(room: str, identity: str) -> bool | None:
    """True if the identity is in the room, False if not, None if LiveKit could not be reached."""

    async def _check(client: LiveKitAPI) -> bool:
        try:
            result = await client.room.list_participants(ListParticipantsRequest(room=room))
        except Exception:
            return False
        return any(participant.identity == identity for participant in result.participants)

    try:
        return await _with_livekit(_check)
    except Exception:
        logger.exception("Could not check LiveKit room %s", room)
        return None


async def _find_caller_room(identity: str) -> str | None:
    async def _search(client: LiveKitAPI) -> str | None:
        rooms = await client.room.list_rooms(ListRoomsRequest())
        for room in rooms.rooms:
            try:
                result = await client.room.list_participants(
                    ListParticipantsRequest(room=room.name)
                )
            except Exception:
                continue
            if any(participant.identity == identity for participant in result.participants):
                return room.name
        return None

    try:
        return await _with_livekit(_search)
    except Exception:
        logger.exception("Could not search LiveKit rooms for the caller")
        return None


async def _delete_room(room: str) -> None:
    async def _delete(client: LiveKitAPI) -> None:
        try:
            await client.room.delete_room(DeleteRoomRequest(room=room))
        except Exception:
            logger.exception("Could not delete LiveKit room %s", room)

    try:
        await _with_livekit(_delete)
    except Exception:
        logger.exception("Could not reach LiveKit to delete room %s", room)


async def _user_owns_room(current_user: str, room: str) -> bool:
    if _active_rooms.get(current_user) == room:
        return True
    if await _identity_in_room(room, current_user):
        return True
    if await _identity_in_room(room, f"monitor-{current_user}"):
        return True
    return False


async def _active_call_room(current_user: str) -> str | None:
    """The monitor follows the caller. A leftover agent or hidden monitor does not keep a call active."""
    found = await _find_caller_room(current_user)
    if found:
        _active_rooms[current_user] = found
        return found

    room = _active_rooms.get(current_user)
    if not room:
        return None
    present = await _identity_in_room(room, current_user)
    if present is None:
        return room
    _active_rooms.pop(current_user, None)
    return None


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
    noise_mode = _noise_mode(body)
    await llm_service.get_or_create_session(session_id, current_user)

    previous_room = _active_rooms.get(current_user)
    room = f"voice-{session_id}"
    metadata = json.dumps(
        {
            "user_token": user_token,
            "session_id": session_id,
            "mode": mode,
            "noise_cancellation": noise_mode != "off",
            "noise_cancellation_mode": noise_mode,
            "user_id": current_user,
        }
    )
    _active_rooms[current_user] = room
    if previous_room and previous_room != room:
        await _delete_room(previous_room)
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


@router.post("/end")
async def end_livekit_call(
    current_user: str = Depends(get_current_user),
    body: EndCallRequest = Body(default=EndCallRequest()),
):
    """Drop the caller's room so the noise monitor returns to waiting."""
    room = body.room or _active_rooms.get(current_user)
    if not room:
        return {"ended": True}
    if not await _user_owns_room(current_user, room):
        return {"ended": False}
    if _active_rooms.get(current_user) == room:
        _active_rooms.pop(current_user, None)
    await _delete_room(room)
    return {"ended": True}


@router.post("/monitor-token")
async def create_monitor_token(
    request: Request,
    current_user: str = Depends(get_current_user),
    body: MonitorTokenRequest = Body(default=MonitorTokenRequest()),
):
    """Mint a subscribe-only token so the noise monitor can watch the active call."""
    room = await _active_call_room(current_user)
    if not room:
        raise HTTPException(status_code=404, detail="No active call")
    if body.room and body.room != room:
        raise HTTPException(status_code=404, detail="No active call")
    token = (
        AccessToken(settings.LIVEKIT_API_KEY, settings.LIVEKIT_API_SECRET)
        .with_identity(f"monitor-{current_user}")
        .with_name("Noise monitor")
        .with_grants(
            VideoGrants(
                room_join=True,
                room=room,
                can_publish=False,
                can_subscribe=True,
                can_publish_data=False,
                hidden=True,
            )
        )
        .to_jwt()
    )
    return {
        "url": _browser_livekit_url(request),
        "token": token,
        "room": room,
    }

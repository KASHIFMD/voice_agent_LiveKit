from fastapi import APIRouter, HTTPException

from app.services.voice_tuning import OPTIONS, load_tuning, save_tuning

router = APIRouter(prefix="/tuning", tags=["tuning"])


@router.get("")
@router.get("/")
async def get_tuning():
    """Current voice tuning plus the choices the tuner page can offer."""
    return {"values": load_tuning(), "options": OPTIONS}


@router.put("")
@router.put("/")
async def put_tuning(body: dict):
    """Save tuning. The next voice call uses it."""
    try:
        saved = save_tuning(body)
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"values": saved, "options": OPTIONS}

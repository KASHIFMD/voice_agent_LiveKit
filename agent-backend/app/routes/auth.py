import logging
import uuid
from fastapi import APIRouter, HTTPException, status
from datetime import timedelta, datetime

from app.models.user import UserCreate, UserLogin, TokenResponse, UserResponse
from app.core.security import (
    create_access_token, 
    hash_password, 
    verify_password,
    get_settings
)

router = APIRouter(prefix="/auth", tags=["auth"])
logger = logging.getLogger(__name__)


def _log_step(message: str) -> None:
    logger.info("#################################")
    logger.info("#################################")
    logger.info("#################################")
    logger.info(message)
    logger.info("#################################")
    logger.info("#################################")
    logger.info("#################################")

# In-memory user store (for production, use a database)
users_db = {}


@router.post("/signup", response_model=UserResponse)
async def signup(user: UserCreate):
    """Create new user account."""
    settings = get_settings()
    
    # Check if user exists
    existing_user = next((u for u in users_db.values() if u["username"] == user.username), None)
    if existing_user:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Username already exists"
        )
    
    # Create new user
    user_id = str(uuid.uuid4())
    hashed_password = hash_password(user.password)
    
    users_db[user_id] = {
        "id": user_id,
        "username": user.username,
        "email": user.email,
        "hashed_password": hashed_password,
        "created_at": datetime.utcnow()  # keep track of creation time
    }
    
    return {
        "id": user_id,
        "username": user.username,
        "email": user.email,
        "created_at": users_db[user_id]["created_at"]
    }


@router.post("/login", response_model=TokenResponse)
async def login(credentials: UserLogin):
    """Login user and return JWT token."""
    settings = get_settings()
    
    # Find user
    user = next((u for u in users_db.values() if u["username"] == credentials.username), None)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials"
        )
    
    # Verify password
    if not verify_password(credentials.password, user["hashed_password"]):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials"
        )
    
    # Create token
    access_token = create_access_token(
        data={"sub": user["id"], "username": user["username"]},
        expires_delta=timedelta(hours=settings.JWT_EXPIRATION_HOURS)
    )
    _log_step("Step 1. Sign in, still on the device successfully completed")

    return {
        "access_token": access_token,
        "token_type": "bearer",
        "expires_in": settings.JWT_EXPIRATION_HOURS * 3600
    }

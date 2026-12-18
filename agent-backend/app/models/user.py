from pydantic import BaseModel, EmailStr
from typing import Optional
from datetime import datetime


class UserBase(BaseModel):
    username: str
    email: EmailStr


class UserCreate(UserBase):
    password: str


class UserLogin(BaseModel):
    username: str
    password: str


class UserResponse(UserBase):
    id: str
    created_at: datetime
    
    class Config:
        from_attributes = True


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int


class SessionRequest(BaseModel):
    user_id: str


class SessionResponse(BaseModel):
    session_id: str
    token: str
    user_id: str


class AgentRequest(BaseModel):
    session_id: str
    text: str


class AgentResponse(BaseModel):
    session_id: str
    response: str
    timestamp: datetime

import os
from typing import Optional

class Settings:
    """Application settings from environment variables."""
    
    # API Keys
    SARVAM_API_KEY: str = os.getenv("SARVAM_API_KEY", "")
    AI_SEARCH_URL: str = os.getenv("AI_SEARCH_URL", "http://192.168.141.160:8082/api/v1/ai_search")
    AI_SEARCH_API_KEY: str = os.getenv("AI_SEARCH_API_KEY", "")
    AI_SEARCH_CITY: str = os.getenv("AI_SEARCH_CITY", "Manyata tech park, Bangalore")
    AI_SEARCH_MODEL: str = os.getenv("AI_SEARCH_MODEL", "gemma")
    
    # JWT Configuration
    JWT_SECRET: str = os.getenv("JWT_SECRET", "your-secret-key-change-in-production")
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRATION_HOURS: int = 24
    
    # Service URLs
    LIVEKIT_API_KEY: str = os.getenv("LIVEKIT_API_KEY", "devkey")
    LIVEKIT_API_SECRET: str = os.getenv("LIVEKIT_API_SECRET", "secret")
    # Address this backend uses to talk to LiveKit. The browser uses LIVEKIT_PUBLIC_URL.
    LIVEKIT_URL: str = os.getenv("LIVEKIT_URL", "http://livekit:7880")
    # Address the browser uses. The worker uses the Docker hostname instead.
    LIVEKIT_PUBLIC_URL: str = os.getenv("LIVEKIT_PUBLIC_URL", "ws://localhost:7880")
    # HTTPS page is served by nginx on this host port. LiveKit signaling is proxied there as wss.
    LIVEKIT_PUBLIC_HTTPS_PORT: str = os.getenv("LIVEKIT_PUBLIC_HTTPS_PORT", "8443")
    
    # Server Configuration
    DEBUG: bool = os.getenv("DEBUG", "False").lower() == "true"
    HOST: str = os.getenv("HOST", "0.0.0.0")
    PORT: int = int(os.getenv("PORT", "8000"))
    
    # Sarvam API Configuration
    # updated to new v1 endpoints (old /api/... returned 404)
    SARVAM_LLM_ENDPOINT: str = "https://api.sarvam.ai/v1/chat/completions"

    # these models are text to speech models, so we need to use the text to speech endpoint
    # Updated to correct Bulbul v3 endpoint
    SARVAM_TTS_ENDPOINT: str = "https://api.sarvam.ai/text-to-speech"
    
    # STT Configuration (using SarvamAI SDK)
    # STT endpoint no longer needed - using SDK instead
    SARVAM_STT_MODEL: str = os.getenv("SARVAM_STT_MODEL", "saaras:v3")
    SARVAM_STT_MODE: str = os.getenv("SARVAM_STT_MODE", "transcribe")
    
    # Model Configuration (v1 chat/completions)
    # sarvam-m is deprecated → 400 invalid_request_error
    # Prefer conversations variant for voice/realtime dialogue.
    LLM_MODEL: str = os.getenv("LLM_MODEL", "sarvam-105b-conversations")
    
    # CORS
    CORS_ORIGINS: list = ["*"]

    # Mock mode
    USE_MOCK: bool = os.getenv("USE_MOCK", "False").lower() == "true"


settings = Settings()

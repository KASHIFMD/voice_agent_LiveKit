import httpx
import json
import io
import asyncio
from typing import Optional
from datetime import datetime
import logging
from app.core.config import settings

logger = logging.getLogger(__name__)

# Import SarvamAI SDK for STT
from sarvamai import SarvamAI
try:
    HAS_SARVAM_SDK = True
except ImportError:
    HAS_SARVAM_SDK = False
    logger.error("sarvamai package not installed. Install with: pip install sarvamai: agent-backend/requirements.txt")


class SarvamClient:
    """Client for Sarvam AI APIs (Saras STT, Bulbul TTS, Llama LLM)."""
    
    def __init__(self):
        self.api_key = settings.SARVAM_API_KEY
        self.headers = {
            "api-subscription-key": self.api_key,
            "Content-Type": "application/json"
        }
        
        # Initialize STT client if SDK is available
        self.stt_client = None
        if HAS_SARVAM_SDK and self.api_key:
            try:
                self.stt_client = SarvamAI(api_subscription_key=self.api_key)
            except Exception as e:
                import logging
                logger = logging.getLogger(__name__)
                logger.warning(f"Failed to initialize SarvamAI STT client: {e}")
    
    async def call_llm(
        self,
        messages: list,
        temperature: float = 0.7,
        max_tokens: int = 500,
        top_p: float = 0.95,
        model: str | None = None,
        timeout: float = 30.0,
    ) -> dict:
        """
        Call Sarvam LLM for text generation.
        
        Args:
            messages: List of message dicts with 'role' and 'content'
            temperature: Sampling temperature (0-1)
        
        Returns:
            Dict with response text and metadata
        """
        payload = {
            "model": model or settings.LLM_MODEL,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "top_p": top_p
        }
        
        try:
            # disable SSL verification for development/testing (cert issue on local machines)
            async with httpx.AsyncClient(timeout=timeout, verify=False) as client:
                response = await client.post(
                    settings.SARVAM_LLM_ENDPOINT,
                    json=payload,
                    headers=self.headers
                )
                if response.status_code >= 400:
                    logger.error(
                        "Sarvam LLM API error %s: %s",
                        response.status_code,
                        response.text,
                    )
                    response.raise_for_status()
                result = response.json()
                choice = (result.get("choices") or [{}])[0]
                msg = choice.get("message") or {}
                text = msg.get("content")
                if text is None:
                    text = ""
                if isinstance(text, list):
                    # Multimodal-style payloads: join text parts only
                    text = "".join(
                        p.get("text", "") if isinstance(p, dict) else str(p)
                        for p in text
                    )
                text = str(text).strip()
                
                return {
                    "status": "success",
                    "text": text,
                    "model": result.get("model"),
                    "usage": result.get("usage", {})
                }
        except httpx.HTTPError as e:
            logger.error(f"Sarvam LLM API error: {type(e).__name__}: {e}")
            return {
                "status": "error",
                "error": f"{type(e).__name__}: {str(e)}",
                "text": "I encountered an error processing your request. Please try again."
            }
        except Exception as e:
            import logging
            logger = logging.getLogger(__name__)
            logger.error(f"Unexpected error calling Sarvam LLM: {type(e).__name__}: {e}")
            return {
                "status": "error",
                "error": f"{type(e).__name__}: {str(e)}",
                "text": "I encountered an error processing your request. Please try again."
            }
    
    async def speech_to_text(self, audio_data: bytes, language: str = "en-IN") -> dict:
        """
        Convert speech to text using SarvamAI SDK.
        
        Args:
            audio_data: Audio bytes (WAV or MP3 format)
            language: Language code (for future use, currently not used by SDK)
        
        Returns:
            Dict with transcript and metadata
        """
        if not HAS_SARVAM_SDK:
            import logging
            logger = logging.getLogger(__name__)
            logger.error(f"SarvamAI SDK not installed: {HAS_SARVAM_SDK}")
            return {
                "status": "error",
                "error": "SarvamAI SDK not installed. Install with: pip install sarvamai",
                "transcript": ""
            }
        
        if not self.stt_client:
            import logging
            logger = logging.getLogger(__name__)
            logger.error("SarvamAI STT client not initialized")
            return {
                "status": "error",
                "error": "SarvamAI STT client not initialized",
                "transcript": ""
            }
        
        try:
            # Create file-like object from bytes
            audio_file = io.BytesIO(audio_data)
            
            # Run SDK call in thread pool since it's synchronous
            loop = asyncio.get_event_loop()
            response = await loop.run_in_executor(
                None,
                lambda: self.stt_client.speech_to_text.transcribe(
                    file=audio_file,
                    model=settings.SARVAM_STT_MODEL,
                    mode=settings.SARVAM_STT_MODE
                )
            )
            
            transcript = response.transcript if hasattr(response, 'transcript') else str(response)
            logger.info(f"Transcript: {transcript}")
            return {
                "status": "success",
                "transcript": transcript,
                "confidence": getattr(response, 'confidence', 1.0)  # Default confidence if not available
            }
        except Exception as e:
            import logging
            logger = logging.getLogger(__name__)
            logger.error(f"STT Error: {type(e).__name__}: {e}")
            import traceback
            logger.error(f"STT Error traceback: {traceback.format_exc()}")
            return {
                "status": "error",
                "error": f"{type(e).__name__}: {str(e)}",
                "transcript": ""
            }
    
    async def text_to_speech(self, text: str, language: str = "en-IN", gender: str = "Female") -> dict:
        """
        Convert text to speech using Bulbul TTS.
        
        Args:
            text: Text to convert to speech
            language: Language code (default: en-IN)
            gender: Voice gender ('Male' or 'Female')
        
        Returns:
            Dict with audio data (base64) and metadata
        """
        # Map gender to specific speaker names for Bulbul v3
        speaker_map = {
            "Female": "ritu",  # Default female voice
            "Male": "aditya"    # Default male voice
        }
        speaker = speaker_map.get(gender, gender)  # Use provided name if not Male/Female
        
        payload = {
            "inputs": [text],
            "target_language_code": language,
            "speaker": speaker,
            "model": "bulbul:v3",  # Required for v3
            "pace": 1.0
            # Note: pitch and loudness are not supported in v3
        }
        
        try:
            async with httpx.AsyncClient(timeout=30.0, verify=False) as client:
                response = await client.post(
                    settings.SARVAM_TTS_ENDPOINT,
                    json=payload,
                    headers=self.headers
                )
                response.raise_for_status()
                result = response.json()
                
                return {
                    "status": "success",
                    "audio": result.get("audios", [None])[0],  # Base64 encoded audio
                    "language": language
                }
        except httpx.HTTPError as e:
            return {
                "status": "error",
                "error": str(e),
                "audio": None
            }


# Global client instance
sarvam_client = SarvamClient()

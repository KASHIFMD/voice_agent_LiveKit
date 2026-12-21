from typing import Dict, List
from datetime import datetime
from textwrap import dedent
import logging

from app.services.sarvam_client import sarvam_client
from app.core.config import settings
from app.services.voice_tuning import load_tuning
from app.utils.text_sanitize import clean_assistant_reply

logger = logging.getLogger(__name__)


def _log_step(message: str) -> None:
    logger.info("#################################")
    logger.info("#################################")
    logger.info("#################################")
    logger.info(message)
    logger.info("#################################")
    logger.info("#################################")
    logger.info("#################################")


class LLMService:
    """Service for managing LLM interactions and session context."""
    
    def __init__(self):
        # In-memory session storage (for production, use Redis/DB)
        self.sessions: Dict[str, dict] = {}
        self.system_prompt = dedent("""
            You are a friendly voice assistant on a live phone-like call. Sound natural and interactive.
            Always reply in English text only, using the Latin alphabet. Even if the user speaks or writes in another language (e.g. Bengali, Tamil, Hindi), understand them but answer only in English.
            Keep each turn short: about one or two spoken sentences, or a tight recipe step list only when they ask for steps. When helpful, end with a single short follow-up question so the chat keeps flowing.
            Do not write internal planning, "maybe", "let me", alternatives you considered, or meta-commentary. Never output angle-bracket tags such as <thinking>, <reasoning>, or <think>, or anything that is not meant to be read aloud.
            Output only the words you would say out loud, with no preamble or explanation.
            If you do not know something, say so briefly.
            """).strip()
    
    async def get_or_create_session(self, session_id: str, user_id: str) -> dict:
        """Get existing session or create new one."""
        if session_id not in self.sessions:
            self.sessions[session_id] = {
                "session_id": session_id,
                "user_id": user_id,
                "created_at": datetime.utcnow(),
                "messages": [],
                "turn_count": 0
            }
        return self.sessions[session_id]
    
    async def get_agent_response(self, session_id: str, user_message: str) -> str:
        """
        Get AI response for user message.
        
        Args:
            session_id: Session identifier
            user_message: User's input text
        
        Returns:
            AI response text
        """
        # Get or create session - ensure session exists
        if session_id not in self.sessions:
            logger.info(f"Creating new session: {session_id}")
            self.sessions[session_id] = {
                "session_id": session_id,
                "user_id": "unknown",  # Will be updated if available
                "created_at": datetime.utcnow(),
                "messages": [],
                "turn_count": 0
            }
        
        session = self.sessions[session_id]
        
        # Log session state
        message_count = len(session.get("messages", []))
        logger.info(f"Session {session_id}: {message_count} previous messages, turn {session.get('turn_count', 0)}")
        
        tuning = load_tuning()["voice"]["llm"]

        # Build conversation history
        messages = [
            {"role": "system", "content": tuning["system_prompt"]}
        ]
        
        # Add previous messages. The tuner sets how many turns stay in context.
        session_messages = session.get("messages", [])
        history_limit = int(tuning["history_messages"])
        context_messages = session_messages[-history_limit:] if history_limit else []
        
        logger.debug(f"Adding {len(context_messages)} context messages to conversation")
        for msg in context_messages:
            messages.append(msg)
        
        # Add current user message
        messages.append({"role": "user", "content": user_message})
        
        # Log conversation context being sent
        logger.debug(f"Sending {len(messages)} total messages to LLM (1 system + {len(context_messages)} context + 1 current)")
        
        # If mock mode enabled, generate canned response
        reply_ok = False
        if settings.USE_MOCK:
            ai_response = f"[mock reply to '{user_message}']"
            reply_ok = True
        else:
            # Call Sarvam LLM
            response = await sarvam_client.call_llm(
                messages,
                temperature=float(tuning["temperature"]),
                max_tokens=int(tuning["max_tokens"]),
                top_p=float(tuning["top_p"]),
                model=tuning["model"],
                timeout=float(tuning["timeout_seconds"]),
            )
            logger.info("##################################")
            logger.info("##################################")
            logger.info("##################################")
            logger.info(f"Messages: \n\n{messages}\n\n")
            logger.info("##################################")
            logger.info("##################################")
            logger.info(f"Sarvam LLM response: {response}")
            if response["status"] == "success":
                ai_response = clean_assistant_reply(response["text"])
                reply_ok = True
            else:
                logger.error(f"LLM API error for session {session_id}: {response.get('error', 'Unknown error')}")
                ai_response = "I'm having trouble processing your request right now. Please try again."
        
        # Store in session history
        self.sessions[session_id]["messages"].append(
            {"role": "user", "content": user_message}
        )
        self.sessions[session_id]["messages"].append(
            {"role": "assistant", "content": ai_response}
        )
        self.sessions[session_id]["turn_count"] += 1
        if reply_ok:
            _log_step("Step 5. Reply text is written on the backend successfully completed")
        
        # Keep message history limited (last 50 messages)
        if len(self.sessions[session_id]["messages"]) > 50:
            self.sessions[session_id]["messages"] = \
                self.sessions[session_id]["messages"][-50:]
            logger.debug(f"Trimmed session {session_id} history to last 50 messages")
        
        logger.info(f"Session {session_id}: Turn {self.sessions[session_id]['turn_count']} completed, {len(self.sessions[session_id]['messages'])} total messages")
        
        return ai_response
    
    async def clear_session(self, session_id: str) -> bool:
        """Clear session memory."""
        if session_id in self.sessions:
            del self.sessions[session_id]
            return True
        return False
    
    async def get_session_info(self, session_id: str) -> dict:
        """Get session information."""
        session = self.sessions.get(session_id, {})
        return {
            "session_id": session_id,
            "turn_count": session.get("turn_count", 0),
            "created_at": session.get("created_at"),
            "message_count": len(session.get("messages", []))
        }


# Global LLM service instance
llm_service = LLMService()

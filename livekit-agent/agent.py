"""LiveKit voice worker.

Sarvam streaming speech-to-text and Bulbul text-to-speech run here.
The reply text still comes from the existing agent backend.
"""

import asyncio
import json
import logging
import os

import httpx
from livekit.agents import (
    Agent,
    AgentSession,
    JobContext,
    JobProcess,
    WorkerOptions,
    cli,
    room_io,
)
from livekit.plugins import sarvam

from deepfilter import DeepFilterProcessor, normalize_mode, prewarm_deepfilter, scope_points

logger = logging.getLogger("voice-agent")


def _log_step(message: str) -> None:
    logger.info("#################################")
    logger.info("#################################")
    logger.info("#################################")
    logger.info(message)
    logger.info("#################################")
    logger.info("#################################")
    logger.info("#################################")

BACKEND_URL = os.environ.get("BACKEND_URL", "http://127.0.0.1:8002").rstrip("/")


def _text_from_content(content) -> str:
    if isinstance(content, str):
        return content.strip()
    if not isinstance(content, list):
        return ""
    parts = []
    for piece in content:
        if isinstance(piece, str):
            parts.append(piece)
        else:
            text = getattr(piece, "text", None)
            if text:
                parts.append(str(text))
    return " ".join(parts).strip()


def _latest_user_text(chat_ctx) -> str:
    items = getattr(chat_ctx, "items", None) or []
    for item in reversed(list(items)):
        if getattr(item, "role", None) != "user":
            continue
        text = getattr(item, "text_content", None)
        if isinstance(text, str) and text.strip():
            return text.strip()
        text = _text_from_content(getattr(item, "content", None))
        if text:
            return text
    return ""


def _call_metadata(ctx: JobContext) -> dict:
    raw = getattr(ctx.job, "metadata", None) or ""
    if not raw:
        raw = getattr(ctx.room, "metadata", None) or ""
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        logger.error("Room metadata is not JSON")
        return {}
    return data if isinstance(data, dict) else {}


async def _load_tuning() -> dict:
    """Pull the tuner page's saved values. A failed fetch keeps the built-in call setup."""
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            response = await client.get(f"{BACKEND_URL}/tuning")
            response.raise_for_status()
            payload = response.json()
    except Exception:
        logger.exception("Voice tuning unavailable; using the built-in call setup")
        return {}
    if not isinstance(payload, dict):
        return {}
    values = payload.get("values", payload)
    return values if isinstance(values, dict) else {}


def _section(tuning: dict, name: str) -> dict:
    section = tuning.get(name)
    return section if isinstance(section, dict) else {}


async def _autosuggest_reply(user_token: str, session_id: str, text: str) -> str:
    url = f"{BACKEND_URL}/agent/autosuggest"
    try:
        async with httpx.AsyncClient(timeout=60.0) as client:
            response = await client.post(
                url,
                headers={"Authorization": f"Bearer {user_token}"},
                json={"session_id": session_id, "text": text},
            )
            response.raise_for_status()
            payload = response.json()
    except Exception:
        logger.exception("Autosuggest search failed")
        return "Sorry, the search did not return a result."
    reply = payload.get("response") if isinstance(payload, dict) else None
    if not isinstance(reply, str) or not reply.strip():
        return "Sorry, the search did not return a result."
    return reply.strip()


async def _backend_reply(user_token: str, session_id: str, text: str) -> str:
    url = f"{BACKEND_URL}/agent/respond"
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                url,
                headers={"Authorization": f"Bearer {user_token}"},
                json={"session_id": session_id, "text": text},
            )
            response.raise_for_status()
            payload = response.json()
    except Exception:
        logger.exception("Agent backend reply failed")
        return "Sorry, I couldn't get an answer just now."
    reply = payload.get("response") if isinstance(payload, dict) else None
    if not isinstance(reply, str) or not reply.strip():
        return "Sorry, I couldn't get an answer just now."
    return reply.strip()


class BackendVoiceAgent(Agent):
    def __init__(self, user_token: str, session_id: str, mode: str, room):
        super().__init__(
            instructions="The agent backend writes the spoken reply."
        )
        self._user_token = user_token
        self._session_id = session_id
        self._mode = mode
        self._room = room

    async def _publish_result(self, text: str) -> None:
        await self._room.local_participant.publish_data(
            json.dumps({"type": "autosuggest", "text": text}),
            reliable=True,
            topic="autosuggest",
        )

    async def llm_node(self, chat_ctx, tools, model_settings):
        text = _latest_user_text(chat_ctx)
        if self._mode == "autosuggest":
            if not text:
                await self._publish_result("I didn't catch that. Please say it again.")
                return
            await self._publish_result(
                await _autosuggest_reply(self._user_token, self._session_id, text)
            )
            return
        if not text:
            yield "I didn't catch that. Please say it again."
            return
        yield await _backend_reply(self._user_token, self._session_id, text)


async def entrypoint(ctx: JobContext):
    await ctx.connect()
    meta = _call_metadata(ctx)
    user_token = meta.get("user_token")
    session_id = meta.get("session_id")
    mode = meta.get("mode") if meta.get("mode") in ("voice", "autosuggest") else "voice"
    noise_mode = normalize_mode(
        meta.get("noise_cancellation_mode"), meta.get("noise_cancellation")
    )
    user_id = meta.get("user_id")
    if not user_token or not session_id:
        logger.error("Missing session metadata; the room will not get a reply")
        return

    processor = DeepFilterProcessor(
        model=ctx.proc.userdata.get("df_model"),
        vox_model=ctx.proc.userdata.get("vox_model"),
        mode=noise_mode,
    )
    logger.info("Noise mode %s", processor.mode)

    def _on_data(packet) -> None:
        topic = getattr(packet, "topic", None)
        try:
            payload = json.loads(packet.data.decode("utf-8"))
        except Exception:
            return
        if not isinstance(payload, dict):
            return
        if topic not in (None, "", "noise_cancellation"):
            return
        if payload.get("type") != "noise_cancellation":
            return
        processor.mode = normalize_mode(payload.get("mode"), payload.get("enabled"))
        logger.info("Noise mode %s", processor.mode)

    ctx.room.on("data_received", _on_data)

    async def _publish_scope() -> None:
        while ctx.room.isconnected():
            drained = processor.drain_scope()
            if drained is not None:
                before, after, scope_mode = drained
                try:
                    await ctx.room.local_participant.publish_data(
                        json.dumps(
                            {
                                "type": "noise_scope",
                                "mode": scope_mode,
                                "enabled": scope_mode != "off",
                                "voxlock_locked": processor.vox_locked,
                                "before": scope_points(before),
                                "after": scope_points(after),
                            }
                        ),
                        reliable=False,
                        topic="noise_scope",
                    )
                except Exception:
                    logger.exception("Could not publish the noise monitor signal")
            await asyncio.sleep(0.05)

    scope_task = asyncio.create_task(_publish_scope())

    async def _stop_scope(_reason: str = "") -> None:
        scope_task.cancel()

    ctx.add_shutdown_callback(_stop_scope)

    profiles = await _load_tuning()
    tuning = profiles.get(mode) if isinstance(profiles.get(mode), dict) else profiles
    stt_cfg = _section(tuning, "stt")
    tts_cfg = _section(tuning, "tts")
    turn_cfg = _section(tuning, "turn")

    stt_kwargs = {
        "language": stt_cfg.get("language") or "en-IN",
        "model": stt_cfg.get("model") or "saaras:v3-realtime",
        "stream_type": stt_cfg.get("stream_type") or "fast",
        "mode": stt_cfg.get("mode") or "transcribe",
        "endpointing": "vad",
    }
    prompt = str(stt_cfg.get("prompt") or "").strip()
    if prompt:
        stt_kwargs["prompt"] = prompt
    if stt_kwargs["model"] == "saaras:v4":
        keyterms = [
            line.strip()
            for line in str(stt_cfg.get("keyterms") or "").splitlines()
            if line.strip()
        ]
        if keyterms:
            stt_kwargs["keyterms"] = keyterms
    if stt_cfg.get("use_custom_vad"):
        stt_kwargs.update(
            vad_sot_threshold=float(stt_cfg.get("vad_sot_threshold", 0.5)),
            vad_min_speech_ms=int(stt_cfg.get("vad_min_speech_ms", 200)),
            vad_min_silence_ms=int(stt_cfg.get("vad_min_silence_ms", 500)),
            vad_prefix_padding_ms=int(stt_cfg.get("vad_prefix_padding_ms", 200)),
        )

    away = float(turn_cfg.get("user_away_timeout", 15.0))
    max_words = int(turn_cfg.get("max_user_words") or 0)
    max_user_seconds = float(turn_cfg.get("max_user_seconds") or 0)
    false_timeout = float(turn_cfg.get("false_interruption_timeout", 2.0))
    session = AgentSession(
        stt=sarvam.STTRealtime(**stt_kwargs),
        tts=sarvam.TTS(
            target_language_code=tts_cfg.get("language") or "en-IN",
            model=tts_cfg.get("model") or "bulbul:v3",
            speaker=tts_cfg.get("speaker") or "ritu",
            pace=float(tts_cfg.get("pace", 1.0)),
            temperature=float(tts_cfg.get("temperature", 0.6)),
            pitch=float(tts_cfg.get("pitch", 0.0)),
            loudness=float(tts_cfg.get("loudness", 1.0)),
            min_buffer_size=int(tts_cfg.get("min_buffer_size", 50)),
            max_chunk_length=int(tts_cfg.get("max_chunk_length", 150)),
        ),
        llm=sarvam.LLM(),
        vad=None,
        user_away_timeout=away if away > 0 else None,
        turn_handling={
            "turn_detection": "stt",
            "endpointing": {
                "min_delay": float(turn_cfg.get("min_delay", 0.5)),
                "max_delay": float(turn_cfg.get("max_delay", 3.0)),
            },
            "interruption": {
                "enabled": bool(turn_cfg.get("interruptions", True)),
                "min_duration": float(turn_cfg.get("min_interruption_seconds", 0.5)),
                "min_words": int(turn_cfg.get("min_interruption_words", 0)),
                "resume_false_interruption": bool(turn_cfg.get("resume_false_interruption", True)),
                "false_interruption_timeout": false_timeout if false_timeout > 0 else None,
            },
            "preemptive_generation": {
                "enabled": mode != "autosuggest" and bool(turn_cfg.get("preemptive_generation", True)),
                "preemptive_tts": mode != "autosuggest" and bool(turn_cfg.get("preemptive_tts", False)),
            },
            "user_turn_limit": {
                "max_words": max_words or None,
                "max_duration": max_user_seconds or None,
            },
        },
    )
    def _on_user_transcribed(ev) -> None:
        if ev.is_final and (ev.transcript or "").strip():
            _log_step("Step 4. User speech goes to Sarvam successfully completed")

    def _on_speech_created(ev) -> None:
        def _on_done(handle) -> None:
            if handle.interrupted or handle.exception() is not None:
                return
            _log_step("Step 6. Speech comes back to the device successfully completed")

        ev.speech_handle.add_done_callback(_on_done)

    session.on("user_input_transcribed", _on_user_transcribed)
    session.on("speech_created", _on_speech_created)
    room_options_kwargs = {
        "audio_input": room_io.AudioInputOptions(
            noise_cancellation=processor,
            auto_gain_control=True,
        )
    }
    if isinstance(user_id, str) and user_id:
        room_options_kwargs["participant_identity"] = user_id
    await session.start(
        agent=BackendVoiceAgent(
            user_token=user_token,
            session_id=session_id,
            mode=mode,
            room=ctx.room,
        ),
        room=ctx.room,
        room_options=room_io.RoomOptions(**room_options_kwargs),
    )
    _log_step("Step 3. The worker joins successfully completed")


def prewarm(proc: JobProcess) -> None:
    prewarm_deepfilter(proc)


if __name__ == "__main__":
    cli.run_app(
        WorkerOptions(
            entrypoint_fnc=entrypoint,
            prewarm_fnc=prewarm,
            agent_name="voice",
        )
    )

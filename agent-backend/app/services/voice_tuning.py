"""Shared voice-bot tuning. The Streamlit page writes this file; the next call reads it."""

import json
import os
import threading
from copy import deepcopy
from datetime import datetime, timezone

_LOCK = threading.Lock()
TUNING_FILE = os.getenv("TUNING_FILE", "/app/data/voice_tuning.json")

SPEAKERS = [
    "ritu", "aditya", "shubh", "rahul", "pooja", "simran", "kavya", "amit",
    "ratan", "rohan", "dev", "ishita", "shreya", "manan", "sumit", "priya",
    "kabir", "neha", "varun", "roopa", "aayan", "ashutosh", "advait", "amelia",
    "sophia", "suhani", "rupali", "tanya", "shruti", "kavitha",
]
LANGUAGES = [
    "en-IN", "hi-IN", "bn-IN", "ta-IN", "te-IN", "kn-IN", "ml-IN",
    "mr-IN", "gu-IN", "pa-IN", "or-IN", "auto",
]
STT_MODELS = ["saaras:v3-realtime", "saaras:v4"]
STT_STREAMS = ["fast", "balanced", "simulated"]
STT_MODES = ["transcribe", "translate", "verbatim", "translit", "codemix"]
TTS_MODELS = ["bulbul:v3", "bulbul:v4-flash"]
LLM_MODELS = ["sarvam-105b-conversations", "sarvam-105b", "gemma4", "glm5.2"]

DEFAULT_SYSTEM_PROMPT = (
    "You are a friendly voice assistant on a live phone-like call. Sound natural and interactive. "
    "Always reply in English text only, using the Latin alphabet. Even if the user speaks or writes "
    "in another language (e.g. Bengali, Tamil, Hindi), understand them but answer only in English. "
    "Keep each turn short: about one or two spoken sentences, or a tight recipe step list only when "
    "they ask for steps. When helpful, end with a single short follow-up question so the chat keeps flowing. "
    "Do not write internal planning, \"maybe\", \"let me\", alternatives you considered, or meta-commentary. "
    "Never output angle-bracket tags such as <thinking>, <reasoning>, or <think>, or anything that is not "
    "meant to be read aloud. Output only the words you would say out loud, with no preamble or explanation. "
    "If you do not know something, say so briefly."
)

VOICE_DEFAULTS = {
    "stt": {
        "model": "saaras:v3-realtime",
        "language": "en-IN",
        "stream_type": "fast",
        "mode": "transcribe",
        "use_custom_vad": False,
        "vad_sot_threshold": 0.5,
        "vad_min_speech_ms": 200,
        "vad_min_silence_ms": 500,
        "vad_prefix_padding_ms": 200,
        "prompt": "",
        "keyterms": "",
    },
    "tts": {
        "model": "bulbul:v3",
        "speaker": "ritu",
        "language": "en-IN",
        "pace": 1.0,
        "temperature": 0.6,
        "pitch": 0.0,
        "loudness": 1.0,
        "min_buffer_size": 50,
        "max_chunk_length": 150,
    },
    "turn": {
        "min_delay": 0.5,
        "max_delay": 3.0,
        "interruptions": True,
        "min_interruption_seconds": 0.5,
        "min_interruption_words": 0,
        "resume_false_interruption": True,
        "false_interruption_timeout": 2.0,
        "preemptive_generation": True,
        "preemptive_tts": False,
        "user_away_timeout": 15.0,
        "max_user_words": 0,
        "max_user_seconds": 0.0,
    },
    "llm": {
        "model": "sarvam-105b-conversations",
        "system_prompt": DEFAULT_SYSTEM_PROMPT,
        "temperature": 0.7,
        "top_p": 0.95,
        "max_tokens": 500,
        "history_messages": 20,
        "timeout_seconds": 30.0,
    },
}

AUTOSUGGEST_DEFAULTS = {
    "stt": deepcopy(VOICE_DEFAULTS["stt"]),
    "turn": deepcopy(VOICE_DEFAULTS["turn"]),
    "search": {
        "model": "gemma",
        "city": "Manyata tech park, Bangalore",
        "area": "",
        "timeout_seconds": 30.0,
    },
}

DEFAULTS = {
    "voice": VOICE_DEFAULTS,
    "autosuggest": AUTOSUGGEST_DEFAULTS,
}

OPTIONS = {
    "speakers": SPEAKERS,
    "languages": LANGUAGES,
    "stt_models": STT_MODELS,
    "stt_streams": STT_STREAMS,
    "stt_modes": STT_MODES,
    "tts_models": TTS_MODELS,
    "llm_models": LLM_MODELS,
}


def _clamp(value, low, high, cast):
    try:
        number = cast(value)
    except (TypeError, ValueError):
        raise ValueError(f"expected a number, got {value!r}")
    if number < low or number > high:
        number = low if number < low else high
    return number


def _choice(value, allowed, fallback):
    text = str(value or "").strip()
    return text if text in allowed else fallback


def _merge(base, override):
    merged = dict(base)
    if not isinstance(override, dict):
        return merged
    for key, value in override.items():
        if key in merged and isinstance(merged[key], dict) and isinstance(value, dict):
            merged[key] = _merge(merged[key], value)
        elif key in merged:
            merged[key] = value
    return merged


def _profiles(raw) -> dict:
    """Accept the two-profile document, or an older file that stored one voice setup."""
    if isinstance(raw, dict) and "voice" not in raw and "stt" in raw:
        return {"voice": raw}
    return raw if isinstance(raw, dict) else {}


def _sanitize_voice(raw) -> dict:
    data = _merge(deepcopy(VOICE_DEFAULTS), raw if isinstance(raw, dict) else {})
    stt = data["stt"]
    tts = data["tts"]
    turn = data["turn"]
    llm = data["llm"]

    stt["model"] = _choice(stt["model"], STT_MODELS, VOICE_DEFAULTS["stt"]["model"])
    stt["language"] = _choice(stt["language"], LANGUAGES, VOICE_DEFAULTS["stt"]["language"])
    stt["stream_type"] = _choice(stt["stream_type"], STT_STREAMS, VOICE_DEFAULTS["stt"]["stream_type"])
    stt["mode"] = _choice(stt["mode"], STT_MODES, VOICE_DEFAULTS["stt"]["mode"])
    stt["use_custom_vad"] = bool(stt["use_custom_vad"])
    stt["vad_sot_threshold"] = _clamp(stt["vad_sot_threshold"], 0.0, 1.0, float)
    stt["vad_min_speech_ms"] = _clamp(stt["vad_min_speech_ms"], 0, 5000, int)
    stt["vad_min_silence_ms"] = _clamp(stt["vad_min_silence_ms"], 0, 5000, int)
    stt["vad_prefix_padding_ms"] = _clamp(stt["vad_prefix_padding_ms"], 0, 5000, int)
    stt["prompt"] = str(stt.get("prompt") or "")[:500]
    terms = []
    for line in str(stt.get("keyterms") or "").splitlines():
        term = line.strip()[:64]
        if term:
            terms.append(term)
        if len(terms) >= 50:
            break
    stt["keyterms"] = "\n".join(terms)

    tts_model = _choice(tts["model"], TTS_MODELS, VOICE_DEFAULTS["tts"]["model"])
    tts["model"] = tts_model
    tts["speaker"] = _choice(tts["speaker"], SPEAKERS, VOICE_DEFAULTS["tts"]["speaker"])
    tts["language"] = _choice(tts["language"], LANGUAGES, VOICE_DEFAULTS["tts"]["language"])
    if tts_model == "bulbul:v4-flash":
        tts["pace"] = _clamp(tts["pace"], 0.5, 2.0, float)
        tts["temperature"] = _clamp(tts["temperature"], 0.01, 1.0, float)
        tts["pitch"] = _clamp(tts["pitch"], -0.5, 0.5, float)
        tts["loudness"] = _clamp(tts["loudness"], 0.1, 2.5, float)
    else:
        tts["pace"] = _clamp(tts["pace"], 0.3, 3.0, float)
        tts["temperature"] = _clamp(tts["temperature"], 0.01, 2.0, float)
        tts["pitch"] = float(tts["pitch"])
        tts["loudness"] = float(tts["loudness"])
    tts["min_buffer_size"] = _clamp(tts["min_buffer_size"], 30, 200, int)
    tts["max_chunk_length"] = _clamp(tts["max_chunk_length"], 50, 500, int)

    turn["min_delay"] = _clamp(turn["min_delay"], 0.0, 5.0, float)
    turn["max_delay"] = _clamp(turn["max_delay"], turn["min_delay"], 10.0, float)
    turn["interruptions"] = bool(turn["interruptions"])
    turn["min_interruption_seconds"] = _clamp(turn["min_interruption_seconds"], 0.0, 5.0, float)
    turn["min_interruption_words"] = _clamp(turn["min_interruption_words"], 0, 10, int)
    turn["resume_false_interruption"] = bool(turn["resume_false_interruption"])
    turn["false_interruption_timeout"] = _clamp(turn["false_interruption_timeout"], 0.0, 10.0, float)
    turn["preemptive_generation"] = bool(turn["preemptive_generation"])
    turn["preemptive_tts"] = bool(turn["preemptive_tts"])
    turn["user_away_timeout"] = _clamp(turn["user_away_timeout"], 0.0, 120.0, float)
    turn["max_user_words"] = _clamp(turn["max_user_words"], 0, 500, int)
    turn["max_user_seconds"] = _clamp(turn["max_user_seconds"], 0.0, 120.0, float)

    llm["model"] = _choice(llm["model"], LLM_MODELS, VOICE_DEFAULTS["llm"]["model"])
    prompt = str(llm.get("system_prompt") or "").strip()
    llm["system_prompt"] = prompt or DEFAULT_SYSTEM_PROMPT
    llm["temperature"] = _clamp(llm["temperature"], 0.0, 1.5, float)
    llm["top_p"] = _clamp(llm["top_p"], 0.1, 1.0, float)
    llm["max_tokens"] = _clamp(llm["max_tokens"], 32, 2000, int)
    llm["history_messages"] = _clamp(llm["history_messages"], 0, 50, int)
    llm["timeout_seconds"] = _clamp(llm["timeout_seconds"], 5.0, 60.0, float)
    return data


def _sanitize_autosuggest(raw) -> dict:
    data = _merge(deepcopy(AUTOSUGGEST_DEFAULTS), raw if isinstance(raw, dict) else {})
    voice_shaped = _sanitize_voice({
        "stt": data["stt"],
        "turn": data["turn"],
        "tts": VOICE_DEFAULTS["tts"],
        "llm": VOICE_DEFAULTS["llm"],
    })
    search = data["search"]
    model = str(search.get("model") or "").strip()[:40]
    return {
        "stt": voice_shaped["stt"],
        "turn": voice_shaped["turn"],
        "search": {
            "model": model or AUTOSUGGEST_DEFAULTS["search"]["model"],
            "city": str(search.get("city") or "").strip()[:200],
            "area": str(search.get("area") or "").strip()[:200],
            "timeout_seconds": _clamp(search.get("timeout_seconds"), 5.0, 60.0, float),
        },
    }


def sanitize(raw) -> dict:
    """Keep only known fields and force them into the ranges the providers accept."""
    profiles = _profiles(raw)
    return {
        "voice": _sanitize_voice(profiles.get("voice")),
        "autosuggest": _sanitize_autosuggest(profiles.get("autosuggest")),
    }


def load_tuning() -> dict:
    with _LOCK:
        if not os.path.exists(TUNING_FILE):
            return deepcopy(DEFAULTS)
        try:
            with open(TUNING_FILE, "r", encoding="utf-8") as handle:
                stored = json.load(handle)
        except (OSError, json.JSONDecodeError):
            return deepcopy(DEFAULTS)
    return sanitize(stored)


def save_tuning(raw) -> dict:
    cleaned = sanitize(raw)
    cleaned["updated_at"] = datetime.now(timezone.utc).isoformat()
    folder = os.path.dirname(TUNING_FILE)
    with _LOCK:
        os.makedirs(folder, exist_ok=True)
        temporary = TUNING_FILE + ".tmp"
        with open(temporary, "w", encoding="utf-8") as handle:
            json.dump(cleaned, handle, indent=2)
        os.replace(temporary, TUNING_FILE)
    return cleaned

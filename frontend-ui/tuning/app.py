"""Tuner for Voice Bot and Autosuggest. Saved values apply on the next call."""

import os

import httpx
import streamlit as st

BACKEND_URL = os.environ.get("BACKEND_URL", "http://localhost:8002").rstrip("/")


def _index(options, value):
    try:
        return options.index(value)
    except ValueError:
        return 0


def load_page():
    response = httpx.get(f"{BACKEND_URL}/tuning", timeout=10.0)
    response.raise_for_status()
    payload = response.json()
    return payload["values"], payload["options"]


def save_page(values):
    response = httpx.put(f"{BACKEND_URL}/tuning", json=values, timeout=10.0)
    response.raise_for_status()
    return response.json()["values"]


def hearing_controls(prefix, stt, turn, options, include_interruptions):
    st.subheader("Speech recognition")
    st.write(
        "Sarvam listens while the person talks. Faster streams answer sooner and can miss words. "
        "A longer silence wait avoids cutting someone off and makes the result slower."
    )
    c1, c2, c3 = st.columns(3)
    stt_model = c1.selectbox(
        "Recognition model",
        options["stt_models"],
        index=_index(options["stt_models"], stt["model"]),
        key=f"{prefix}_stt_model",
        help="saaras:v4 accepts key terms. v3-realtime is the current default.",
    )
    stt_language = c2.selectbox(
        "Recognition language",
        options["languages"],
        index=_index(options["languages"], stt["language"]),
        key=f"{prefix}_stt_language",
    )
    stream_type = c3.selectbox(
        "Speed profile",
        options["stt_streams"],
        index=_index(options["stt_streams"], stt["stream_type"]),
        key=f"{prefix}_stream",
    )
    stt_mode = st.selectbox(
        "Recognition task",
        options["stt_modes"],
        index=_index(options["stt_modes"], stt["mode"]),
        key=f"{prefix}_stt_mode",
    )
    use_custom_vad = st.checkbox(
        "Override Sarvam's end-of-speech detector",
        value=bool(stt["use_custom_vad"]),
        key=f"{prefix}_vad",
    )
    v1, v2, v3, v4 = st.columns(4)
    vad_sot_threshold = v1.slider(
        "Speech loudness", 0.0, 1.0, float(stt["vad_sot_threshold"]), 0.05, key=f"{prefix}_loud"
    )
    vad_min_speech_ms = v2.slider(
        "Minimum speech (ms)", 0, 2000, int(stt["vad_min_speech_ms"]), 50, key=f"{prefix}_speech"
    )
    vad_min_silence_ms = v3.slider(
        "Silence before the turn ends (ms)", 0, 3000, int(stt["vad_min_silence_ms"]), 50, key=f"{prefix}_silence"
    )
    vad_prefix_padding_ms = v4.slider(
        "Audio kept before speech (ms)", 0, 2000, int(stt["vad_prefix_padding_ms"]), 50, key=f"{prefix}_pad"
    )
    stt_prompt = st.text_input("Recognition hint", value=stt["prompt"], key=f"{prefix}_prompt")
    keyterms = st.text_area(
        "Key terms, one per line", value=stt["keyterms"], height=100, key=f"{prefix}_terms"
    )

    st.subheader("Turn taking")
    d1, d2 = st.columns(2)
    min_delay = d1.slider(
        "Extra wait after speech ends (seconds)",
        0.0, 3.0, float(turn["min_delay"]), 0.1, key=f"{prefix}_min_delay",
    )
    max_delay = d2.slider(
        "Longest wait for a turn (seconds)",
        0.5, 8.0, float(turn["max_delay"]), 0.1, key=f"{prefix}_max_delay",
    )
    interruptions = bool(turn["interruptions"])
    min_interruption_seconds = float(turn["min_interruption_seconds"])
    min_interruption_words = int(turn["min_interruption_words"])
    false_interruption_timeout = float(turn["false_interruption_timeout"])
    resume_false = bool(turn["resume_false_interruption"])
    preemptive = bool(turn["preemptive_generation"])
    preemptive_tts = bool(turn["preemptive_tts"])
    if include_interruptions:
        interruptions = st.checkbox(
            "Caller can interrupt the bot",
            value=interruptions,
            key=f"{prefix}_interrupt",
        )
        i1, i2, i3 = st.columns(3)
        min_interruption_seconds = i1.slider(
            "Interruption length (seconds)",
            0.0, 2.0, min_interruption_seconds, 0.1, key=f"{prefix}_int_len",
        )
        min_interruption_words = i2.slider(
            "Interruption words", 0, 5, min_interruption_words, 1, key=f"{prefix}_int_words"
        )
        false_interruption_timeout = i3.slider(
            "False-interruption window (seconds)",
            0.0, 6.0, false_interruption_timeout, 0.1, key=f"{prefix}_false",
        )
        resume_false = st.checkbox(
            "Resume after a false interruption", value=resume_false, key=f"{prefix}_resume"
        )
        p1, p2 = st.columns(2)
        preemptive = p1.checkbox(
            "Start the reply before the pause is confirmed",
            value=preemptive,
            key=f"{prefix}_pre",
        )
        preemptive_tts = p2.checkbox(
            "Also start speaking early", value=preemptive_tts, key=f"{prefix}_pre_tts"
        )
    a1, a2, a3 = st.columns(3)
    user_away = a1.slider(
        "Silence before the caller is away (seconds)",
        0.0, 60.0, float(turn["user_away_timeout"]), 1.0, key=f"{prefix}_away",
    )
    max_user_words = a2.slider(
        "Max words in one caller turn", 0, 200, int(turn["max_user_words"]), 5, key=f"{prefix}_words"
    )
    max_user_seconds = a3.slider(
        "Max length of one caller turn (seconds)",
        0.0, 60.0, float(turn["max_user_seconds"]), 1.0, key=f"{prefix}_secs",
    )
    return {
        "stt": {
            "model": stt_model,
            "language": stt_language,
            "stream_type": stream_type,
            "mode": stt_mode,
            "use_custom_vad": use_custom_vad,
            "vad_sot_threshold": vad_sot_threshold,
            "vad_min_speech_ms": vad_min_speech_ms,
            "vad_min_silence_ms": vad_min_silence_ms,
            "vad_prefix_padding_ms": vad_prefix_padding_ms,
            "prompt": stt_prompt,
            "keyterms": keyterms,
        },
        "turn": {
            "min_delay": min_delay,
            "max_delay": max(max_delay, min_delay),
            "interruptions": interruptions,
            "min_interruption_seconds": min_interruption_seconds,
            "min_interruption_words": min_interruption_words,
            "resume_false_interruption": resume_false,
            "false_interruption_timeout": false_interruption_timeout,
            "preemptive_generation": preemptive,
            "preemptive_tts": preemptive_tts,
            "user_away_timeout": user_away,
            "max_user_words": max_user_words,
            "max_user_seconds": max_user_seconds,
        },
    }


st.set_page_config(page_title="Voice tuning", layout="wide")
st.title("Tuning")
st.caption(
    "Voice Bot and Autosuggest keep separate settings. A change applies to the next call of that flow. "
    f"The voice page stays on port 3000. This tuner talks to {BACKEND_URL}."
)

try:
    current, options = load_page()
except Exception as exc:
    st.error(f"Could not load tuning from the backend: {exc}")
    st.stop()

voice = current["voice"]
autosuggest = current["autosuggest"]

with st.form("tuning"):
    voice_tab, suggest_tab = st.tabs(["Voice Bot", "Autosuggest"])

    with voice_tab:
        hear, speak = st.tabs(["Hearing and turns", "Voice and reply"])
        with hear:
            voice_hearing = hearing_controls("voice", voice["stt"], voice["turn"], options, True)
        with speak:
            tts = voice["tts"]
            llm = voice["llm"]
            st.subheader("Spoken voice")
            t1, t2, t3 = st.columns(3)
            tts_model = t1.selectbox(
                "Voice model", options["tts_models"], index=_index(options["tts_models"], tts["model"])
            )
            speaker = t2.selectbox(
                "Speaker", options["speakers"], index=_index(options["speakers"], tts["speaker"])
            )
            tts_language = t3.selectbox(
                "Speech language", options["languages"], index=_index(options["languages"], tts["language"])
            )
            pace = st.slider("Speaking pace", 0.5, 2.0, float(tts["pace"]), 0.05)
            s1, s2, s3 = st.columns(3)
            tts_temperature = s1.slider(
                "Voice variation", 0.01, 1.0, min(float(tts["temperature"]), 1.0), 0.01
            )
            pitch = s2.slider("Pitch", -0.5, 0.5, float(tts["pitch"]), 0.05)
            loudness = s3.slider("Loudness", 0.1, 2.5, float(tts["loudness"]), 0.1)
            b1, b2 = st.columns(2)
            min_buffer = b1.slider("Characters before speech starts", 30, 200, int(tts["min_buffer_size"]), 5)
            max_chunk = b2.slider("Speech chunk length", 50, 500, int(tts["max_chunk_length"]), 10)

            st.subheader("Reply text")
            llm_model = st.selectbox(
                "Reply model", options["llm_models"], index=_index(options["llm_models"], llm["model"])
            )
            system_prompt = st.text_area("System prompt", value=llm["system_prompt"], height=180)
            l1, l2, l3 = st.columns(3)
            temperature = l1.slider("Reply temperature", 0.0, 1.5, float(llm["temperature"]), 0.05)
            top_p = l2.slider("Reply top-p", 0.1, 1.0, float(llm["top_p"]), 0.05)
            max_tokens = l3.slider("Max reply tokens", 32, 1500, int(llm["max_tokens"]), 16)
            h1, h2 = st.columns(2)
            history = h1.slider("Earlier messages sent with each reply", 0, 40, int(llm["history_messages"]), 1)
            timeout_seconds = h2.slider("Reply timeout (seconds)", 5.0, 60.0, float(llm["timeout_seconds"]), 1.0)

    with suggest_tab:
        st.write(
            "Autosuggest listens, then sends the transcript as user_query. "
            "These hearing and turn settings are separate from Voice Bot. The search fields are the rest of that request."
        )
        suggest_hearing = hearing_controls(
            "suggest", autosuggest["stt"], autosuggest["turn"], options, False
        )
        search = autosuggest["search"]
        st.subheader("Search request")
        search_model = st.text_input("Search model", value=search["model"])
        search_city = st.text_input("City", value=search["city"])
        search_area = st.text_input("Area", value=search["area"])
        search_timeout = st.slider(
            "Search timeout (seconds)", 5.0, 60.0, float(search["timeout_seconds"]), 1.0
        )

    submitted = st.form_submit_button("Save for the next call", type="primary")

if submitted:
    payload = {
        "voice": {
            "stt": voice_hearing["stt"],
            "turn": voice_hearing["turn"],
            "tts": {
                "model": tts_model,
                "speaker": speaker,
                "language": tts_language,
                "pace": pace,
                "temperature": tts_temperature,
                "pitch": pitch,
                "loudness": loudness,
                "min_buffer_size": min_buffer,
                "max_chunk_length": max_chunk,
            },
            "llm": {
                "model": llm_model,
                "system_prompt": system_prompt,
                "temperature": temperature,
                "top_p": top_p,
                "max_tokens": max_tokens,
                "history_messages": history,
                "timeout_seconds": timeout_seconds,
            },
        },
        "autosuggest": {
            "stt": suggest_hearing["stt"],
            "turn": suggest_hearing["turn"],
            "search": {
                "model": search_model,
                "city": search_city,
                "area": search_area,
                "timeout_seconds": search_timeout,
            },
        },
    }
    try:
        save_page(payload)
    except Exception as exc:
        st.error(f"Save failed: {exc}")
    else:
        st.success("Saved. Start a new call to use it. The voice page is http://localhost:3000.")

if st.button("Reset both flows to the built-in defaults"):
    try:
        save_page({})
    except Exception as exc:
        st.error(f"Reset failed: {exc}")
    else:
        st.rerun()

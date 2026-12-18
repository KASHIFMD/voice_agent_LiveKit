"""Tuner for the LiveKit voice bot. Saved values apply on the next call."""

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


st.set_page_config(page_title="Voice tuning", layout="wide")
st.title("Voice bot tuning")
st.caption(
    "These controls change the next call. A call that is already connected keeps the settings it started with. "
    f"The voice page stays on port 3000. This tuner talks to {BACKEND_URL}."
)

try:
    current, options = load_page()
except Exception as exc:
    st.error(f"Could not load tuning from the backend: {exc}")
    st.stop()

stt = current["stt"]
tts = current["tts"]
turn = current["turn"]
llm = current["llm"]

with st.form("tuning"):
    hear, speak = st.tabs(["Hearing and turns", "Voice and reply"])

    with hear:
        st.subheader("Speech recognition")
        st.write(
            "Sarvam listens while the person talks. Faster streams answer sooner and can miss words. "
            "A longer silence wait avoids cutting someone off and makes the bot feel slower."
        )
        c1, c2, c3 = st.columns(3)
        stt_model = c1.selectbox(
            "Recognition model",
            options["stt_models"],
            index=_index(options["stt_models"], stt["model"]),
            help="saaras:v4 accepts key terms. v3-realtime is the current default.",
        )
        stt_language = c2.selectbox(
            "Recognition language",
            options["languages"],
            index=_index(options["languages"], stt["language"]),
            help="auto lets Sarvam pick the language. A fixed code is steadier when every caller uses one language.",
        )
        stream_type = c3.selectbox(
            "Speed profile",
            options["stt_streams"],
            index=_index(options["stt_streams"], stt["stream_type"]),
            help="fast returns words sooner. balanced waits a little longer for a cleaner transcript. simulated is the slowest profile.",
        )
        stt_mode = st.selectbox(
            "Recognition task",
            options["stt_modes"],
            index=_index(options["stt_modes"], stt["mode"]),
            help="transcribe keeps the caller's language. translate turns speech into another language. verbatim keeps fillers. codemix keeps mixed-language speech.",
        )
        use_custom_vad = st.checkbox(
            "Override Sarvam's end-of-speech detector",
            value=bool(stt["use_custom_vad"]),
            help="Leave this off to keep Sarvam's own detector. Turn it on to set how loud and how long speech must be.",
        )
        v1, v2, v3, v4 = st.columns(4)
        vad_sot_threshold = v1.slider(
            "Speech loudness",
            0.0, 1.0, float(stt["vad_sot_threshold"]), 0.05,
            help="Higher needs a louder voice before a turn starts, so noise is ignored. Lower starts on quiet speech and also on background noise.",
        )
        vad_min_speech_ms = v2.slider(
            "Minimum speech (ms)",
            0, 2000, int(stt["vad_min_speech_ms"]), 50,
            help="Sounds shorter than this are ignored. Raise it to skip coughs and taps. Lower it if short words such as yes are dropped.",
        )
        vad_min_silence_ms = v3.slider(
            "Silence before the turn ends (ms)",
            0, 3000, int(stt["vad_min_silence_ms"]), 50,
            help="How long the caller must pause before the bot treats the sentence as finished. Lower feels quicker and may cut a thought in half. Higher waits through pauses.",
        )
        vad_prefix_padding_ms = v4.slider(
            "Audio kept before speech (ms)",
            0, 2000, int(stt["vad_prefix_padding_ms"]), 50,
            help="Audio retained from just before the detector fires. Raise it if the first syllable is missing.",
        )
        stt_prompt = st.text_input(
            "Recognition hint",
            value=stt["prompt"],
            help="A short note that biases Sarvam toward your domain words. Leave empty for general speech.",
        )
        keyterms = st.text_area(
            "Key terms, one per line",
            value=stt["keyterms"],
            height=100,
            help="Used only with saaras:v4. Names and places the recognizer should prefer. About 10 terms works best. Each term can be 64 characters.",
        )

        st.subheader("Turn taking")
        st.write(
            "After Sarvam marks the end of speech, the bot can wait a little longer before it answers. "
            "Interruption controls decide when the caller's voice stops the bot mid-sentence."
        )
        d1, d2 = st.columns(2)
        min_delay = d1.slider(
            "Extra wait after speech ends (seconds)",
            0.0, 3.0, float(turn["min_delay"]), 0.1,
            help="Minimum pause after the last detected speech. Lower answers faster. Higher gives the caller time to continue.",
        )
        max_delay = d2.slider(
            "Longest wait for a turn (seconds)",
            0.5, 8.0, float(turn["max_delay"]), 0.1,
            help="The bot answers by this time even if it is still unsure the caller has finished.",
        )
        interruptions = st.checkbox(
            "Caller can interrupt the bot",
            value=bool(turn["interruptions"]),
            help="When off, the bot finishes its sentence even if the caller starts talking.",
        )
        i1, i2, i3 = st.columns(3)
        min_interruption_seconds = i1.slider(
            "Interruption length (seconds)",
            0.0, 2.0, float(turn["min_interruption_seconds"]), 0.1,
            help="How long the caller must speak before playback stops. Higher ignores short noises. Lower stops on a quick 'wait'.",
        )
        min_interruption_words = i2.slider(
            "Interruption words",
            0, 5, int(turn["min_interruption_words"]), 1,
            help="Words required in the interruption. 0 stops on sound alone. 1 or 2 ignores noise that never becomes a word.",
        )
        false_interruption_timeout = i3.slider(
            "False-interruption window (seconds)",
            0.0, 6.0, float(turn["false_interruption_timeout"]), 0.1,
            help="If the caller goes quiet again inside this window, the bot treats the overlap as a false stop and can resume. 0 disables that resume check.",
        )
        resume_false = st.checkbox(
            "Resume after a false interruption",
            value=bool(turn["resume_false_interruption"]),
        )
        p1, p2 = st.columns(2)
        preemptive = p1.checkbox(
            "Start the reply before the pause is confirmed",
            value=bool(turn["preemptive_generation"]),
            help="The reply begins while the bot is still deciding the turn is over. Answers arrive sooner and are thrown away if the caller keeps talking.",
        )
        preemptive_tts = p2.checkbox(
            "Also start speaking early",
            value=bool(turn["preemptive_tts"]),
            help="Speech can begin before the turn is confirmed, so the caller may hear a word and then a restart.",
        )
        a1, a2, a3 = st.columns(3)
        user_away = a1.slider(
            "Silence before the caller is away (seconds)",
            0.0, 60.0, float(turn["user_away_timeout"]), 1.0,
            help="After this much silence the session treats the caller as away. 0 leaves that timer off.",
        )
        max_user_words = a2.slider(
            "Max words in one caller turn",
            0, 200, int(turn["max_user_words"]), 5,
            help="Force a reply after this many words. 0 means no word limit.",
        )
        max_user_seconds = a3.slider(
            "Max length of one caller turn (seconds)",
            0.0, 60.0, float(turn["max_user_seconds"]), 1.0,
            help="Force a reply after the caller has been talking this long. 0 means no time limit.",
        )

    with speak:
        st.subheader("Spoken voice")
        st.write("Bulbul turns the reply text into audio. Pace is the control you will hear first.")
        t1, t2, t3 = st.columns(3)
        tts_model = t1.selectbox(
            "Voice model",
            options["tts_models"],
            index=_index(options["tts_models"], tts["model"]),
            help="bulbul:v3 is the current voice. v4-flash is quicker and uses pitch and loudness.",
        )
        speaker = t2.selectbox(
            "Speaker",
            options["speakers"],
            index=_index(options["speakers"], tts["speaker"]),
            help="ritu is the voice the bot uses today.",
        )
        tts_language = t3.selectbox(
            "Speech language",
            options["languages"],
            index=_index(options["languages"], tts["language"]),
            help="Language of the generated speech. Keep this aligned with the reply text.",
        )
        pace = st.slider(
            "Speaking pace",
            0.5, 2.0, float(tts["pace"]), 0.05,
            help="1.0 is normal. Lower is slower and easier to follow. Higher finishes sooner and can sound rushed. v3 can go a little outside this slider; the backend keeps it legal for the selected model.",
        )
        s1, s2, s3 = st.columns(3)
        tts_temperature = s1.slider(
            "Voice variation",
            0.01, 1.0, min(float(tts["temperature"]), 1.0), 0.01,
            help="Higher varies the delivery more. Lower is steadier.",
        )
        pitch = s2.slider(
            "Pitch",
            -0.5, 0.5, float(tts["pitch"]), 0.05,
            help="Applied by bulbul:v4-flash. v3 ignores pitch.",
        )
        loudness = s3.slider(
            "Loudness",
            0.1, 2.5, float(tts["loudness"]), 0.1,
            help="Applied by bulbul:v4-flash. 1.0 is normal. v3 ignores loudness.",
        )
        b1, b2 = st.columns(2)
        min_buffer = b1.slider(
            "Characters before speech starts",
            30, 200, int(tts["min_buffer_size"]), 5,
            help="How much reply text is collected before the first audio. Lower starts speaking sooner and can sound choppier.",
        )
        max_chunk = b2.slider(
            "Speech chunk length",
            50, 500, int(tts["max_chunk_length"]), 10,
            help="How long a spoken chunk can be. Shorter chunks start and interrupt more smoothly. Longer chunks sound more continuous.",
        )

        st.subheader("Reply text")
        st.write("The agent backend still writes the words. These settings change that request.")
        llm_model = st.selectbox(
            "Reply model",
            options["llm_models"],
            index=_index(options["llm_models"], llm["model"]),
            help="sarvam-105b-conversations is tuned for back-and-forth speech.",
        )
        system_prompt = st.text_area(
            "System prompt",
            value=llm["system_prompt"],
            height=180,
            help="Instructions for every reply. Shorter instructions leave more room for the caller's words.",
        )
        l1, l2, l3 = st.columns(3)
        temperature = l1.slider(
            "Reply temperature",
            0.0, 1.5, float(llm["temperature"]), 0.05,
            help="Lower repeats safer, more predictable wording. Higher varies the wording and can wander.",
        )
        top_p = l2.slider(
            "Reply top-p",
            0.1, 1.0, float(llm["top_p"]), 0.05,
            help="Lower limits the model to the most likely words. 1.0 considers the full distribution.",
        )
        max_tokens = l3.slider(
            "Max reply tokens",
            32, 1500, int(llm["max_tokens"]), 16,
            help="Upper bound on reply length. A long reply takes longer to generate and longer to speak.",
        )
        h1, h2 = st.columns(2)
        history = h1.slider(
            "Earlier messages sent with each reply",
            0, 40, int(llm["history_messages"]), 1,
            help="How much of this call is included. More history keeps the topic and makes each reply slower.",
        )
        timeout_seconds = h2.slider(
            "Reply timeout (seconds)",
            5.0, 60.0, float(llm["timeout_seconds"]), 1.0,
            help="How long the bot waits for the text model before it says it could not get an answer.",
        )

    submitted = st.form_submit_button("Save for the next call", type="primary")

if submitted:
    payload = {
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
        "llm": {
            "model": llm_model,
            "system_prompt": system_prompt,
            "temperature": temperature,
            "top_p": top_p,
            "max_tokens": max_tokens,
            "history_messages": history,
            "timeout_seconds": timeout_seconds,
        },
    }
    try:
        save_page(payload)
    except Exception as exc:
        st.error(f"Save failed: {exc}")
    else:
        st.success("Saved. Start a new call to hear it. The voice page is http://localhost:3000.")

if st.button("Reset to the built-in defaults"):
    try:
        save_page({})
    except Exception as exc:
        st.error(f"Reset failed: {exc}")
    else:
        st.rerun()

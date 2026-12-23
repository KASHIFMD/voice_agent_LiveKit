# Detailed implementation summary

Technical description of the LiveKit voice stack in this repository. Paths are relative to `/home/justdial/Documents/projects_workspace/voice_agent_LiveKit`.

## 1. Runtime topology

Compose project file: `docker-compose.yml`. Network: `voice-agent-network` (bridge), except the worker.

| Service | Image / build | Container | Process | Published ports |
| --- | --- | --- | --- | --- |
| nginx | `./nginx` | `voice_agent_nginx` | nginx | `8080:80`, `8443:443` |
| frontend | `./frontend-ui` | `voice_agent_frontend` | `serve -s build -l 3000` | `3000:3000` |
| tuning | `./frontend-ui/tuning` | `voice_agent_tuning` | `streamlit run app.py` on `0.0.0.0:3001` | `3001:3001` |
| backend | `./agent-backend` | `voice_agent_backend` | `uvicorn app.main:app --host 0.0.0.0 --port 8000` | `8002:8000` |
| livekit | `livekit/livekit-server:latest` | `voice_agent_livekit` | `livekit-server --dev --bind 0.0.0.0 --node-ip ${LIVEKIT_NODE_IP}` | `7880:7880`, `7881:7881`, `7881:7881/udp`, `7882:7882/udp` |
| livekit-agent | `./livekit-agent` | `voice_agent_livekit_agent` | `python agent.py start` | none; `network_mode: service:livekit` |

The worker has no network of its own. It uses the LiveKit container's interfaces, so `127.0.0.1:7880` is the server process. Its environment still sets `LIVEKIT_URL=ws://livekit:7880`. The start command appends `127.0.0.1 livekit` to `/etc/hosts` when that name does not resolve. `BACKEND_URL=http://backend:8000` resolves through the Docker DNS that belongs to the LiveKit container, which is attached to `voice-agent-network`.

Bind mounts:

- `./agent-backend:/app` on the backend. Code edits are visible after a process restart. `uvicorn` is started without `--reload`, so a restart is required. The tuning file is written under this mount at `/app/data/voice_tuning.json`, which is `agent-backend/data/voice_tuning.json` on the host.
- `./livekit-agent/agent.py:/app/agent.py:ro` and `./livekit-agent/deepfilter.py:/app/deepfilter.py:ro` on the worker. A change to those files needs a worker recreate or restart, not an image rebuild. Dependency changes in `livekit-agent/requirements.txt` still need an image rebuild.
- `./nginx/ssl:/etc/nginx/ssl:ro`.

The frontend image is a production CRA build. A UI change needs `docker compose up --build frontend`. The tuner image copies `app.py`, so a tuner change needs a tuner rebuild.

`LIVEKIT_NODE_IP` is the ICE address LiveKit puts in candidates. The current value is the LAN address of this machine. The browser on localhost reaches signaling on published port `7880`. An HTTPS page reaches signaling on `8443` through nginx `/rtc`. Call audio uses published TCP `7881` and UDP `7882`. LiveKit 1.14 dev mode carries WebRTC UDP on `7882`.

LiveKit API credentials:

- Server: `LIVEKIT_KEYS=${LIVEKIT_API_KEY:-devkey}: ${LIVEKIT_API_SECRET:-secret}` (key, colon, space, secret).
- Backend token mint and worker registration use `LIVEKIT_API_KEY` and `LIVEKIT_API_SECRET` with the same defaults.
- Localhost HTTP browser URL is `LIVEKIT_PUBLIC_URL`, default `ws://localhost:7880`. That value is not the in-cluster URL.
- HTTPS browser URL is `wss://<hostname>:${LIVEKIT_PUBLIC_HTTPS_PORT}`, default port `8443`.

Backend environment also includes `AI_SEARCH_URL`, `AI_SEARCH_API_KEY`, `AI_SEARCH_CITY`, and `AI_SEARCH_MODEL`. The search key stays on the backend.

## 2. Frontend

Create React App, `react-scripts` 5, React 18. Production image: `frontend-ui/Dockerfile` builds with `npx react-scripts build` and serves the `build/` directory with `serve`. `REACT_APP_BACKEND_URL` is a build arg defaulting to `http://localhost:8002`. `frontend-ui/src/services/auth.js` chooses the API base at runtime:

- HTTPS: `${protocol}//${window.location.host}`, so port `8443` is kept
- `localhost` or `127.0.0.1` over HTTP: `http://localhost:8002`
- any other HTTP host: `http://<host>:8002`

Voice UI:

- `frontend-ui/src/pages/VoicePage.jsx` — login card or voice card. Logout clears `auth_token`.
- `frontend-ui/src/components/VoiceWidget.jsx` — the call, the Flow dropdown, the Off / DFN3 / VoxLock noise control, and the Browser audio switches.
- `frontend-ui/src/components/VoiceWidget.css`, `VoicePage.css`, `App.css` — page, orb, captions.
- Package `livekit-client` (locked at 2.26.x in `package.json`).
- Package `react-ai-voice-visualizer` `VoiceOrb`. States used: `idle`, `listening`, `thinking`, `speaking`. Connecting is shown as idle on the orb and as the status line "Connecting".

`VoiceWidget` state:

- `mode` — `voice` (default) or `autosuggest`. The dropdown is disabled while connecting or listening.
- `noiseMode` — `off`, `dfn3`, or `voxlock`, restored from `localStorage.noise_cancellation_mode`. On first load an old `localStorage.noise_cancellation=true` is migrated to `dfn3` and the old key is removed. Missing means off. The control stays enabled during Connecting and Listening. VoxLock shows a hint that audio passes through until 3 s of speech are heard.
- `browserAudio` — `{echoCancellation, noiseSuppression, autoGainControl}`, each default true, stored as JSON in `localStorage.browser_audio_processing`. Passed to `setMicrophoneEnabled(true, ...)`. A mid-call change calls `LocalAudioTrack.applyConstraints`, then `restartTrack` if `getSettings()` still disagrees.
- `isListening` — room is up.
- `isLoading` — token request or connect in progress.
- `isSpeaking` / `isThinking` — from agent attribute `lk.agent.state`, with a local thinking flag when a final user transcript arrives.
- `transcript` / `response` — caption strings. Autosuggest labels the second box **Search result**.
- `volume` — `room.localParticipant.audioLevel`, sampled every 200 ms, passed to the orb only while listening.

Start posts `{mode, noise_cancellation, noise_cancellation_mode}` to `/livekit/token` (`noise_cancellation` is `mode != "off"`, kept for compatibility). After connect, and whenever the noise mode changes during a call, the page publishes `{"type":"noise_cancellation","mode":...,"enabled":...}` on data topic `noise_cancellation`. The frontend loads neither DeepFilterNet3 nor VoxLock.

Room handlers:

- `TrackSubscribed` for `Track.Kind.Audio`: `track.attach()`, `autoplay`, append under a hidden div.
- `TrackUnsubscribed`: `track.detach()` and remove elements.
- `DataReceived`: parse JSON. If `type` is `autosuggest` and `text` is a non-empty string, write it to the result box.
- `TranscriptionReceived`: text from segments. Local identity updates **Your message**. Any other participant updates the result box.
- `ParticipantAttributesChanged` / `ParticipantConnected`: read `lk.agent.state`.
- `Disconnected`: if this room is still the current ref, reset the orb. A replaced room does not clear the new call.
- Stop calls `room.disconnect()` and clears the level timer.

The page does not encode WAV, does not open a custom audio WebSocket, and does not call `POST /agent/respond` or `POST /agent/autosuggest`.

## 3. Backend

Python 3.11, FastAPI `0.104.1`, Uvicorn `0.24.0`, `livekit-api==2.0.1`, `httpx==0.25.2`, `sarvamai==0.1.25`, PyJWT. Entry: `agent-backend/app/main.py`. CORS allows all origins. Routers: `auth`, `session`, `agent`, `livekit`, `tuning`.

### 3.1 Auth and users

`agent-backend/app/routes/auth.py`.

`users_db` is a process-local dict. There is no database. Signup rejects a duplicate username with 409. Password storage is `hashlib.sha256` in `app/core/security.py`. Login returns:

```json
{"access_token":"<jwt>","token_type":"bearer","expires_in":86400}
```

JWT: HS256, secret `JWT_SECRET` (default `your-secret-key-change-in-production`), claim `sub` = user id, `username`, `exp` = now + 24 hours. `verify_token` maps an expired signature to `Token has expired` and any other `InvalidTokenError` to `Invalid token`. `get_current_user` also returns `Invalid token` when `sub` is missing, and `Missing or invalid authorization header` when the header is not `Bearer `.

A successful login logs `Step 1. Sign in, still on the device successfully completed`.

Recreating the backend container drops `users_db` and every chat session. The JWT secret survives only if `.env` still has the same `JWT_SECRET`. A token from a different secret fails verification even if the user id string would have matched.

### 3.2 Session and reply

`app/services/llm_service.py` keeps `self.sessions[session_id] = {session_id, user_id, created_at, messages, turn_count}`.

`POST /agent/respond` body (`AgentRequest`): `{session_id, text}`. Empty text is 400. The handler ensures the session exists, then `get_agent_response`.

Each reply:

1. `load_tuning()["voice"]["llm"]`.
2. Messages: one system message, then up to `history_messages` prior dicts (default 20), then the new user message.
3. `sarvam_client.call_llm` unless `USE_MOCK` is true.
4. On success, `clean_assistant_reply` (`app/utils/text_sanitize.py`).
5. On Sarvam HTTP failure, the stored and returned text is `I'm having trouble processing your request right now. Please try again.`
6. User and assistant messages are appended. History is trimmed to the last 50 messages. `turn_count` increments.
7. A successful stored reply logs `Step 5. Reply text is written on the backend successfully completed`.

`app/services/sarvam_client.py` `call_llm` posts JSON to `https://api.sarvam.ai/v1/chat/completions` with header `api-subscription-key`. Payload fields: `model`, `messages`, `temperature`, `max_tokens`, `top_p`. TLS verification is disabled (`verify=False`). Timeout comes from tuning (`timeout_seconds`, default 30). The assistant string is `choices[0].message.content`, flattened if it is a list of parts.

Default LLM tuning (`app/services/voice_tuning.py`): model `sarvam-105b-conversations`, temperature `0.7`, top_p `0.95`, max_tokens `500`. Allowed models: `sarvam-105b-conversations`, `sarvam-105b`, `gemma4`, `glm5.2`.

### 3.3 Autosuggest

`POST /agent/autosuggest` uses the same JWT check and `{session_id, text}` body. Empty text is 400. A missing `AI_SEARCH_API_KEY` is 503 `AI search is not configured`.

The handler reads `load_tuning()["autosuggest"]["search"]` and posts to `AI_SEARCH_URL`:

```json
{
  "chat_id": "<session_id>",
  "mobile_number": "",
  "user_query": "<transcript>",
  "model": "<search.model or AI_SEARCH_MODEL>",
  "lat": null,
  "long": null,
  "city": "<search.city or AI_SEARCH_CITY>",
  "area": "<search.area>",
  "search_location": {"city": "", "area": "", "latitude": null, "longitude": null},
  "user_data": null
}
```

The request header is `X-API-Key`. Timeout is `search.timeout_seconds`. A transport or HTTP failure is 502 `AI search did not return a result`. A JSON body is returned as pretty-printed text. A non-JSON body is returned as raw text.

`POST /session/token` still exists and creates a session plus a second JWT that carries `session_id`. The voice page does not call it. The LiveKit token route creates the chat session itself.

### 3.4 LiveKit token

`POST /livekit/token` in `app/routes/livekit.py`. Depends on `get_current_user`, and also reads the raw `Authorization` header so the same user JWT can be placed in room metadata for the worker. The optional body is `{mode, noise_cancellation, noise_cancellation_mode}`. Allowed modes are `voice` and `autosuggest`. Any other value becomes `voice`. `noise_cancellation_mode` must be `off`, `dfn3`, or `voxlock`; anything else falls back to the boolean `noise_cancellation` (true means `dfn3`, default false means `off`).

Steps:

1. `session_id = uuid4()`.
2. `llm_service.get_or_create_session(session_id, current_user)`.
3. Room name `voice-{session_id}`.
4. Metadata string `{"user_token":"<jwt>","session_id":"<uuid>","mode":"<mode>","noise_cancellation":false,"noise_cancellation_mode":"off","user_id":"<user id>"}`.
5. `livekit.api.AccessToken` with `VideoGrants(room_join=True, room=room, can_publish=True, can_subscribe=True)`.
6. `with_room_config(RoomConfiguration(metadata=..., agents=[RoomAgentDispatch(agent_name="voice", metadata=...)]))`.
7. Response `{url, token, room}`.

`url` comes from `_browser_livekit_url`:

- HTTPS (`X-Forwarded-Proto` or request scheme): `wss://<hostname>:<LIVEKIT_PUBLIC_HTTPS_PORT>`
- `localhost` or `127.0.0.1` over HTTP: `LIVEKIT_PUBLIC_URL`
- any other HTTP host: `ws://<hostname>:7880`

The dispatch is what makes the named worker join. A worker registered as `voice` does not attach to rooms that omit that dispatch.

A successful mint logs `Step 2. Start creates the room successfully completed`.

### 3.5 Tuning

`GET /tuning` and `PUT /tuning` (`app/routes/tuning.py`), also registered with a trailing slash. No JWT. Anyone who can reach port 8002 can read and replace the settings.

`load_tuning` / `save_tuning` in `app/services/voice_tuning.py`. File path `TUNING_FILE`, default `/app/data/voice_tuning.json`. Missing or unreadable file returns `DEFAULTS`. An older file that stored one flat voice setup is treated as the `voice` profile. `PUT` runs `sanitize`, which drops unknown keys, clamps numbers, and rejects choices that are not in the allow-lists by substituting the default. `save_tuning` adds `updated_at` and writes via a temp file plus `os.replace`. The next `GET` drops `updated_at` because it is not part of `DEFAULTS`.

Profiles:

- `voice`: `stt`, `tts`, `turn`, `llm`
- `autosuggest`: `stt`, `turn`, `search`

Speech recognition (`stt`): `model` `saaras:v3-realtime` or `saaras:v4`; `language`; `stream_type` `fast` | `balanced` | `simulated`; `mode` `transcribe` | `translate` | `verbatim` | `translit` | `codemix`; `prompt`; `keyterms` (newline-separated, max 50 terms, 64 characters, sent only for `saaras:v4`). `use_custom_vad` defaults false, so the four VAD numbers are stored but not sent until the box is checked. When sent: `vad_sot_threshold` 0–1, `vad_min_speech_ms`, `vad_min_silence_ms`, `vad_prefix_padding_ms` (each 0–5000 ms).

Voice (`tts`, Voice Bot only): `model` `bulbul:v3` or `bulbul:v4-flash`; `speaker` from the Sarvam speaker list (default `ritu`); `language`; `pace`; `temperature`; `pitch`; `loudness`; `min_buffer_size` 30–200; `max_chunk_length` 50–500. For `bulbul:v4-flash`, pace is clamped to 0.5–2, temperature to 0.01–1, pitch to -0.5–0.5, loudness to 0.1–2.5. For `bulbul:v3`, pace is 0.3–3 and temperature is 0.01–2. Pitch and loudness are accepted by the plugin for v3 and ignored by that model.

Turn (`turn`): `min_delay` 0–5 s, `max_delay` at least `min_delay` and at most 10 s, `interruptions`, `min_interruption_seconds`, `min_interruption_words` 0–10, `resume_false_interruption`, `false_interruption_timeout` (0 disables the resume window in the worker), `preemptive_generation`, `preemptive_tts`, `user_away_timeout` (0 disables), `max_user_words` and `max_user_seconds` (0 disables the user-turn cap).

Reply (`llm`, Voice Bot only): `model`, `system_prompt`, `temperature` 0–1.5, `top_p` 0.1–1, `max_tokens` 32–2000, `history_messages` 0–50, `timeout_seconds` 5–60.

Search (`search`, Autosuggest only): `model` (default `gemma`), `city` (default `Manyata tech park, Bangalore`), `area` (default empty), `timeout_seconds` 5–60 (default 30).

The Streamlit process (`frontend-ui/tuning/app.py`, Streamlit 1.41.1) calls `BACKEND_URL` (`http://backend:8000` inside Compose, `http://localhost:8002` if you run it on the host). It loads `values` and `options` from `GET /tuning` and submits both profiles with `PUT /tuning`. Reset sends `{}`, which sanitizes back to `DEFAULTS`.

## 4. LiveKit worker

`livekit-agent/requirements.txt`: `livekit-agents==1.9.5`, `livekit-plugins-sarvam==1.9.5`, `httpx>=0.27`, `deepfilter-stream==0.2.0`, `voxlock==1.3.1` (which brings `onnxruntime`, `soxr`, and `huggingface_hub`). The Sarvam plugin pulls `livekit-agents[codecs,openai]`. Image Python is 3.11. The Dockerfile pre-downloads the DeepFilterNet3 and VoxLock int8 ONNX models. Command inside Compose is `python agent.py start` (production worker mode). `WorkerOptions(entrypoint_fnc=entrypoint, prewarm_fnc=prewarm, agent_name="voice")`. Prewarm loads both shared models into process userdata (`df_model`, `vox_model`). VoxLock uses `VOXLOCK_THREADS` ONNX threads, default 2. On this machine one thread runs at 1.12× real time (too slow) and two at 0.68×.

`entrypoint` (`livekit-agent/agent.py`):

1. `await ctx.connect()`.
2. `_call_metadata`: `ctx.job.metadata`, else `ctx.room.metadata`, JSON object. Missing `user_token` or `session_id` logs `Missing session metadata` and returns without a session. The room stays up and silent.
3. `mode` is `voice` or `autosuggest`. `normalize_mode` reads `noise_cancellation_mode`, falling back to the boolean `noise_cancellation` (true means `dfn3`), default `off`.
4. `_load_tuning`: `GET {BACKEND_URL}/tuning`, 5 s, uses `payload["values"]`. The worker then selects `values[mode]`. Any failure returns `{}` and the session constructors fall back to the same defaults as an empty section.
5. `sarvam.STTRealtime(**stt_kwargs)` with `endpointing="vad"`.
6. `sarvam.TTS(...)` with pace, temperature, pitch, loudness, buffer sizes. Autosuggest still constructs TTS because the session expects it, and `llm_node` does not yield speech on that path.
7. `sarvam.LLM()` is passed to `AgentSession` because the session requires an LLM object. `BackendVoiceAgent.llm_node` does not call it.
8. `vad=None`. Turn detection is fixed to `"stt"`.
9. `turn_handling` dict matches LiveKit Agents 1.9 `TurnHandlingOptions`. For Autosuggest, `preemptive_generation` and `preemptive_tts` are forced off.
10. A `DeepFilterProcessor` is created from the prewarmed models with the starting mode. `ctx.room` listens for `data_received`. A payload `{"type":"noise_cancellation","mode":...}` (or the older `enabled` boolean) sets `processor.mode`. The processor's `enabled` property always returns true, because LiveKit skips `_process` otherwise and the `/noise` monitor needs frames in every mode.
11. `await session.start(..., room_options=RoomOptions(audio_input=AudioInputOptions(noise_cancellation=processor)))`. Modes:
    - `dfn3`: DeepFilterNet3 streaming enhancement.
    - `voxlock`: a `_VoxLockRunner` per call owns `VoxLock.live()` on a daemon thread. `_process` feeds the float frame and takes isolated samples if enough are ready, otherwise returns the original frame. The thread resamples 24 kHz to 16 kHz and back with `soxr.ResampleStream`. Before the lock (3 s of speech, counted as 10 ms frames at least 10 dB above the 2 s noise floor) the original audio passes through. The lock replays up to 30 s of call history, so isolated audio begins a few seconds after the 3 s. Once locked, queued input beyond 4 chunks (about 200 ms) is dropped and pending output is capped at 250 ms, so delay stays bounded.
    - `off`: original frames.
    Any model or frame failure passes the original frames through. Switching modes resets DFN3 and closes the VoxLock runner, so returning to VoxLock starts a new 3 s warm-up.
12. `_publish_scope` sends `{"type":"noise_scope","mode":...,"enabled":mode != "off","voxlock_locked":...,"before":[...],"after":[...]}` every 50 ms on lossy topic `noise_scope` for `/noise`.
13. Logs `Step 3. The worker joins successfully completed`.

A final non-empty user transcript logs `Step 4. User speech goes to Sarvam successfully completed`.

`llm_node(chat_ctx, tools, model_settings)` walks `chat_ctx.items` from the end, role `user`, preferring `text_content`.

Voice Bot: empty text yields `I didn't catch that. Please say it again.` Otherwise `_backend_reply` posts to `{BACKEND_URL}/agent/respond` with the user JWT, timeout 30 s. Transport or HTTP failure, or a body without a non-empty `response` string, yields `Sorry, I couldn't get an answer just now.` When the spoken reply finishes and was not interrupted, the worker logs `Step 6. Speech comes back to the device successfully completed`.

Autosuggest: empty text publishes `I didn't catch that. Please say it again.` Otherwise `_autosuggest_reply` posts to `{BACKEND_URL}/agent/autosuggest`, timeout 60 s. Failure publishes `Sorry, the search did not return a result.` The result is published with `publish_data`, topic `autosuggest`, payload `{"type":"autosuggest","text":"..."}`. The function returns without yielding, so TTS does not speak it.

The JWT is not logged.

The job stays alive after `entrypoint` returns. The Agents runtime waits until the room shuts down, as long as `ctx.connect()` ran.

Worker mode `start` uses the production idle-process default (several prewarmed processes). Registration log line includes `agent_name` `voice`.

## 5. Nginx

`nginx/nginx.conf`. Port 80 redirects to `https://$host:8443` except `/health`, which is proxied to the backend for the container health check. Port 443 terminates TLS with `nginx/ssl/cert.pem` and `key.pem`.

Proxied prefixes: `/` to `frontend:3000`; `/auth/`, `/session/`, `/agent/`, `/livekit/`, `/health` to `backend:8000`; `/rtc` to `livekit:7880` with WebSocket upgrade headers and a 3600 s read/send timeout. There is no `/tuning/` location and no media proxy.

`nginx/generate-ssl.sh` writes a self-signed certificate for `LIVEKIT_NODE_IP`, plus `localhost` and `127.0.0.1`.

## 6. Protocols on one turn

1. Browser → backend: HTTP `POST /livekit/token`, header `Authorization: Bearer <user jwt>`, body `{"mode":"voice","noise_cancellation":false,"noise_cancellation_mode":"off"}` or the Autosuggest equivalent.
2. Backend → browser: JSON `{url, token, room}`. `token` is a LiveKit JWT, not the user JWT.
3. Browser → LiveKit: WebSocket signaling with the LiveKit JWT. Localhost uses `ws://localhost:7880`. The HTTPS page uses `wss://<host>:8443/rtc`.
4. Browser → LiveKit: WebRTC audio publish of the microphone. ICE host is `LIVEKIT_NODE_IP`. Media uses TCP `7881` and UDP `7882`.
5. LiveKit → worker: job assignment because `RoomAgentDispatch.agent_name == "voice"`. Job metadata is the JSON from section 3.4.
6. Worker → LiveKit: subscribe to the user track, publish transcriptions, set `lk.agent.state`. Voice Bot also publishes TTS audio. Autosuggest publishes the search result on the data channel. A live noise-mode change arrives on data topic `noise_cancellation`.
7. Worker → Sarvam: streaming STT, after the selected noise mode (Off, DFN3, or VoxLock). Voice Bot also calls Bulbul TTS.
8. Worker → backend: Voice Bot `POST /agent/respond`; Autosuggest `POST /agent/autosuggest`. Both send the user JWT and `{session_id, text}`.
9. Backend → Sarvam or AI search: Voice Bot `POST https://api.sarvam.ai/v1/chat/completions`. Autosuggest `POST AI_SEARCH_URL` with `user_query` set to the transcript.
10. LiveKit → browser: Voice Bot plays the subscribed audio track. Autosuggest writes the data message under **Search result**. Transcription events update **Your message**.

## 7. Persistence

| Data | Where | Survives backend restart |
| --- | --- | --- |
| Users and password hashes | `users_db` in the auth process | No |
| Chat messages | `llm_service.sessions` | No |
| User JWT | Browser `localStorage.auth_token` | The string remains. It only works if `JWT_SECRET` is unchanged and you do not need the user row for login. Start checks the signature, not `users_db`. Login after a restart fails until you sign up again, because the user row is gone. |
| Voice and Autosuggest tuning | `agent-backend/data/voice_tuning.json` | Yes |
| LiveKit room | LiveKit server memory | No. Stop or a server restart ends it. |

## 8. Failure behavior that is implemented

- No JWT on Start: the page sets `Please sign in before starting the voice session.` It does not call the backend.
- Bad JWT: HTTP 401 `{"detail":"Invalid token"}` or the expired-token detail. The page shows the raw body.
- Token route succeeds but metadata is missing in the job: worker returns. The browser stays in the room with no agent audio.
- Tuning GET fails: the call still starts with constructor defaults.
- `/agent/respond` fails or returns an empty `response`: the worker speaks the sorry sentence.
- Sarvam chat fails inside a successful `/agent/respond`: the backend returns the trouble sentence and that is what is spoken.
- `/agent/autosuggest` fails: the worker publishes `Sorry, the search did not return a result.`
- Missing `AI_SEARCH_API_KEY`: `/agent/autosuggest` returns 503.
- `false_interruption_timeout` of 0 is passed as `None`.
- `user_away_timeout`, `max_user_words`, and `max_user_seconds` of 0 are passed as `None` (feature off).

## 9. Packages that define the voice behavior

- `livekit-agents==1.9.5` — `Agent`, `AgentSession`, `JobContext`, `cli.run_app`, `WorkerOptions`. Turn handling is the `turn_handling` dict, not the deprecated flat `min_endpointing_delay` arguments.
- `livekit-plugins-sarvam==1.9.5` — `STTRealtime`, `TTS`, `LLM`.
- `livekit-api==2.0.1` — `AccessToken`, `VideoGrants`, `RoomConfiguration`, `RoomAgentDispatch`.
- `livekit-client` 2.26.x — `Room`, `RoomEvent`, `Track`.

Changing those pins can change constructor names. `agent.py` is written against 1.9.5.

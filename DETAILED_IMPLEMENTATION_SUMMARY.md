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
| livekit | `livekit/livekit-server:latest` | `voice_agent_livekit` | `livekit-server --dev --bind 0.0.0.0 --node-ip 127.0.0.1` | `7880:7880`, `7881:7881`, `7881:7881/udp` |
| livekit-agent | `./livekit-agent` | `voice_agent_livekit_agent` | `python agent.py start` | none; `network_mode: service:livekit` |

The worker has no network of its own. It uses the LiveKit container's interfaces, so `127.0.0.1:7880` is the server process. Its environment still sets `LIVEKIT_URL=ws://livekit:7880`. The start command appends `127.0.0.1 livekit` to `/etc/hosts` when that name does not resolve. `BACKEND_URL=http://backend:8000` resolves through the Docker DNS that belongs to the LiveKit container, which is attached to `voice-agent-network`.

Bind mounts:

- `./agent-backend:/app` on the backend. Code edits are visible after a process restart. `uvicorn` is started without `--reload`, so a restart is required. The tuning file is written under this mount at `/app/data/voice_tuning.json`, which is `agent-backend/data/voice_tuning.json` on the host.
- `./livekit-agent/agent.py:/app/agent.py:ro` on the worker. A change to `agent.py` needs a worker recreate or restart, not an image rebuild. Dependency changes in `livekit-agent/requirements.txt` still need an image rebuild.
- `./nginx/ssl:/etc/nginx/ssl:ro`.

`node_ip 127.0.0.1` is the ICE address LiveKit puts in candidates. The browser on the host reaches signaling on published port `7880` and media on published TCP/UDP `7881`. A browser on another host sends media to its own loopback and hears nothing. Dev mode multiplexes RTC on `7881`; there is no separate UDP range in this Compose file.

LiveKit API credentials:

- Server: `LIVEKIT_KEYS=${LIVEKIT_API_KEY:-devkey}: ${LIVEKIT_API_SECRET:-secret}` (key, colon, space, secret).
- Backend token mint and worker registration use `LIVEKIT_API_KEY` and `LIVEKIT_API_SECRET` with the same defaults.
- Browser URL is `LIVEKIT_PUBLIC_URL`, default `ws://localhost:7880`. That value is not the in-cluster URL.

## 2. Frontend

Create React App, `react-scripts` 5, React 18. Production image: `frontend-ui/Dockerfile` builds with `npx react-scripts build` and serves the `build/` directory with `serve`. `REACT_APP_BACKEND_URL` is a build arg defaulting to `http://localhost:8002`. On `localhost` the auth client ignores a localhost env value and hardcodes `http://localhost:8002` (`frontend-ui/src/services/auth.js`).

Voice UI:

- `frontend-ui/src/pages/VoicePage.jsx` — login card or voice card. Logout clears `auth_token`.
- `frontend-ui/src/components/VoiceWidget.jsx` — the call.
- `frontend-ui/src/components/VoiceWidget.css`, `VoicePage.css`, `App.css` — black page, orb, captions.
- Package `livekit-client` (locked at 2.26.x in `package.json`).
- Package `react-ai-voice-visualizer` `VoiceOrb`. States used: `idle`, `listening`, `thinking`, `speaking`. Connecting is shown as idle on the orb and as the status line "Connecting".

`VoiceWidget` state:

- `isListening` — room is up.
- `isLoading` — token request or connect in progress.
- `isSpeaking` / `isThinking` — from agent attribute `lk.agent.state`, with a local thinking flag when a final user transcript arrives.
- `transcript` / `response` — caption strings.
- `volume` — `room.localParticipant.audioLevel`, sampled every 200 ms, passed to the orb only while listening.

Room handlers:

- `TrackSubscribed` for `Track.Kind.Audio`: `track.attach()`, `autoplay`, append under a hidden div.
- `TrackUnsubscribed`: `track.detach()` and remove elements.
- `TranscriptionReceived`: text from segments. Local identity updates "Your message". Any other participant updates "Assistant says".
- `ParticipantAttributesChanged` / `ParticipantConnected`: read `lk.agent.state`.
- `Disconnected`: if this room is still the current ref, reset the orb. A replaced room does not clear the new call.
- Stop calls `room.disconnect()` and clears the level timer.

The page does not encode WAV, does not open a custom audio WebSocket, and does not call `POST /agent/respond`.

## 3. Backend

Python 3.11, FastAPI `0.104.1`, Uvicorn `0.24.0`, `livekit-api==2.0.1`, `httpx==0.25.2`, `sarvamai==0.1.25`, PyJWT. Entry: `agent-backend/app/main.py`. CORS allows all origins. Routers: `auth`, `session`, `agent`, `livekit`, `tuning`.

### 3.1 Auth and users

`agent-backend/app/routes/auth.py`.

`users_db` is a process-local dict. There is no database. Signup rejects a duplicate username with 409. Password storage is `hashlib.sha256` in `app/core/security.py`. Login returns:

```json
{"access_token":"<jwt>","token_type":"bearer","expires_in":86400}
```

JWT: HS256, secret `JWT_SECRET` (default `your-secret-key-change-in-production`), claim `sub` = user id, `username`, `exp` = now + 24 hours. `verify_token` maps an expired signature to `Token has expired` and any other `InvalidTokenError` to `Invalid token`. `get_current_user` also returns `Invalid token` when `sub` is missing, and `Missing or invalid authorization header` when the header is not `Bearer `.

Recreating the backend container drops `users_db` and every chat session. The JWT secret survives only if `.env` still has the same `JWT_SECRET`. A token from a different secret fails verification even if the user id string would have matched.

### 3.2 Session and reply

`app/services/llm_service.py` keeps `self.sessions[session_id] = {session_id, user_id, created_at, messages, turn_count}`.

`POST /agent/respond` body (`AgentRequest`): `{session_id, text}`. Empty text is 400. The handler ensures the session exists, then `get_agent_response`.

Each reply:

1. `load_tuning()["llm"]`.
2. Messages: one system message, then up to `history_messages` prior dicts (default 20), then the new user message.
3. `sarvam_client.call_llm` unless `USE_MOCK` is true.
4. On success, `clean_assistant_reply` (`app/utils/text_sanitize.py`).
5. On Sarvam HTTP failure, the stored and returned text is `I'm having trouble processing your request right now. Please try again.`
6. User and assistant messages are appended. History is trimmed to the last 50 messages. `turn_count` increments.

`app/services/sarvam_client.py` `call_llm` posts JSON to `https://api.sarvam.ai/v1/chat/completions` with header `api-subscription-key`. Payload fields: `model`, `messages`, `temperature`, `max_tokens`, `top_p`. TLS verification is disabled (`verify=False`). Timeout comes from tuning (`timeout_seconds`, default 30). The assistant string is `choices[0].message.content`, flattened if it is a list of parts.

Default LLM tuning (`app/services/voice_tuning.py`): model `sarvam-105b-conversations`, temperature `0.7`, top_p `0.95`, max_tokens `500`. Allowed models: `sarvam-105b-conversations`, `sarvam-105b`, `gemma4`, `glm5.2`.

`POST /session/token` still exists and creates a session plus a second JWT that carries `session_id`. The voice page does not call it. The LiveKit token route creates the chat session itself.

### 3.3 LiveKit token

`POST /livekit/token` in `app/routes/livekit.py`. Depends on `get_current_user`, and also reads the raw `Authorization` header so the same user JWT can be placed in room metadata for the worker.

Steps:

1. `session_id = uuid4()`.
2. `llm_service.get_or_create_session(session_id, current_user)`.
3. Room name `voice-{session_id}`.
4. Metadata string `{"user_token":"<jwt>","session_id":"<uuid>"}`.
5. `livekit.api.AccessToken` with `VideoGrants(room_join=True, room=room, can_publish=True, can_subscribe=True)`.
6. `with_room_config(RoomConfiguration(metadata=..., agents=[RoomAgentDispatch(agent_name="voice", metadata=...)]))`.
7. Response `{url: LIVEKIT_PUBLIC_URL, token, room}`.

The dispatch is what makes the named worker join. A worker registered as `voice` does not attach to rooms that omit that dispatch.

### 3.4 Tuning

`GET /tuning` and `PUT /tuning` (`app/routes/tuning.py`), also registered with a trailing slash. No JWT. Anyone who can reach port 8002 can read and replace the voice settings.

`load_tuning` / `save_tuning` in `app/services/voice_tuning.py`. File path `TUNING_FILE`, default `/app/data/voice_tuning.json`. Missing or unreadable file returns `DEFAULTS`. `PUT` runs `sanitize`, which drops unknown keys, clamps numbers, and rejects choices that are not in the allow-lists by substituting the default. `save_tuning` adds `updated_at` and writes via a temp file plus `os.replace`. The next `GET` drops `updated_at` because it is not part of `DEFAULTS`.

Sections and the fields that change behavior:

Speech recognition (`stt`): `model` `saaras:v3-realtime` or `saaras:v4`; `language`; `stream_type` `fast` | `balanced` | `simulated`; `mode` `transcribe` | `translate` | `verbatim` | `translit` | `codemix`; `prompt`; `keyterms` (newline-separated, max 50 terms, 64 characters, sent only for `saaras:v4`). `use_custom_vad` defaults false, so the four VAD numbers are stored but not sent until the box is checked. When sent: `vad_sot_threshold` 0–1, `vad_min_speech_ms`, `vad_min_silence_ms`, `vad_prefix_padding_ms` (each 0–5000 ms).

Voice (`tts`): `model` `bulbul:v3` or `bulbul:v4-flash`; `speaker` from the Sarvam speaker list (default `ritu`); `language`; `pace`; `temperature`; `pitch`; `loudness`; `min_buffer_size` 30–200; `max_chunk_length` 50–500. For `bulbul:v4-flash`, pace is clamped to 0.5–2, temperature to 0.01–1, pitch to -0.5–0.5, loudness to 0.1–2.5. For `bulbul:v3`, pace is 0.3–3 and temperature is 0.01–2. Pitch and loudness are accepted by the plugin for v3 and ignored by that model.

Turn (`turn`): `min_delay` 0–5 s, `max_delay` at least `min_delay` and at most 10 s, `interruptions`, `min_interruption_seconds`, `min_interruption_words` 0–10, `resume_false_interruption`, `false_interruption_timeout` (0 disables the resume window in the worker), `preemptive_generation`, `preemptive_tts`, `user_away_timeout` (0 disables), `max_user_words` and `max_user_seconds` (0 disables the user-turn cap).

Reply (`llm`): `model`, `system_prompt`, `temperature` 0–1.5, `top_p` 0.1–1, `max_tokens` 32–2000, `history_messages` 0–50, `timeout_seconds` 5–60.

The Streamlit process (`frontend-ui/tuning/app.py`, Streamlit 1.41.1) calls `BACKEND_URL` (`http://backend:8000` inside Compose, `http://localhost:8002` if you run it on the host). It loads `values` and `options` from `GET /tuning` and submits the form with `PUT /tuning`. Reset sends `{}`, which sanitizes back to `DEFAULTS`.

## 4. LiveKit worker

`livekit-agent/requirements.txt`: `livekit-agents==1.9.5`, `livekit-plugins-sarvam==1.9.5`, `httpx>=0.27`. The Sarvam plugin pulls `livekit-agents[codecs,openai]`. Image Python is 3.11. Command inside Compose is `python agent.py start` (production worker mode). `WorkerOptions(entrypoint_fnc=entrypoint, agent_name="voice")`.

`entrypoint` (`livekit-agent/agent.py`):

1. `await ctx.connect()`.
2. `_call_metadata`: `ctx.job.metadata`, else `ctx.room.metadata`, JSON object. Missing `user_token` or `session_id` logs `Missing session metadata` and returns without a session. The room stays up and silent.
3. `_load_tuning`: `GET {BACKEND_URL}/tuning`, 5 s, uses `payload["values"]`. Any failure returns `{}` and the session constructors fall back to the same defaults as an empty section.
4. `sarvam.STTRealtime(**stt_kwargs)` with `endpointing="vad"`.
5. `sarvam.TTS(...)` with pace, temperature, pitch, loudness, buffer sizes.
6. `sarvam.LLM()` is passed to `AgentSession` because the session requires an LLM object. `BackendVoiceAgent.llm_node` does not call it. The yielded string is the TTS input.
7. `vad=None`. Do not add a local VAD unless turn detection is changed; `turn_detection` is fixed to `"stt"`.
8. `turn_handling` dict matches LiveKit Agents 1.9 `TurnHandlingOptions`: `endpointing.min_delay` / `max_delay`, `interruption` (`enabled`, `min_duration`, `min_words`, `resume_false_interruption`, `false_interruption_timeout`), `preemptive_generation` (`enabled`, `preemptive_tts`), `user_turn_limit` (`max_words`, `max_duration`). `user_away_timeout` is a session argument; `None` when the saved value is 0.
9. `await session.start(agent=BackendVoiceAgent(...), room=ctx.room)`.

`llm_node(chat_ctx, tools, model_settings)` walks `chat_ctx.items` from the end, role `user`, preferring `text_content`. Empty text yields `I didn't catch that. Please say it again.` Otherwise `_backend_reply` posts to `{BACKEND_URL}/agent/respond` with the user JWT, timeout 30 s. Transport or HTTP failure, or a body without a non-empty `response` string, yields `Sorry, I couldn't get an answer just now.` The JWT is not logged.

The job stays alive after `entrypoint` returns. The Agents runtime waits until the room shuts down, as long as `ctx.connect()` ran.

Worker mode `start` uses the production idle-process default (several prewarmed processes). Registration log line includes `agent_name` `voice`.

## 5. Nginx

`nginx/nginx.conf`. Port 80 redirects to `https://$host:8443` except `/health`, which is proxied to the backend for the container health check. Port 443 terminates TLS with `nginx/ssl/cert.pem` and `key.pem` (`server_name` includes `172.29.186.35`).

Proxied prefixes: `/` to `frontend:3000`; `/auth/`, `/session/`, `/agent/`, `/livekit/`, `/health` to `backend:8000`. There is no `/tuning/` location and no media proxy. The voice page on `localhost:3000` does not need nginx. A remote HTTPS page would still need `LIVEKIT_PUBLIC_URL` and `node_ip` changed to an address that browser can route; this Compose file does not do that.

## 6. Protocols on one turn

1. Browser → backend: HTTP `POST /livekit/token`, header `Authorization: Bearer <user jwt>`.
2. Backend → browser: JSON `{url, token, room}`. `token` is a LiveKit JWT, not the user JWT.
3. Browser → LiveKit: WebSocket signaling `ws://localhost:7880` with the LiveKit JWT.
4. Browser → LiveKit: WebRTC audio publish of the microphone. ICE host `127.0.0.1`, mux port `7881`.
5. LiveKit → worker: job assignment because `RoomAgentDispatch.agent_name == "voice"`. Job metadata is the JSON from section 3.3.
6. Worker → LiveKit: subscribe to the user track, publish TTS audio, publish transcriptions, set `lk.agent.state`.
7. Worker → Sarvam: streaming STT WebSocket (`wss://api.sarvam.ai/speech-to-text-realtime/ws` inside the plugin) and Bulbul TTS (`https://api.sarvam.ai/text-to-speech` and the plugin's TTS WebSocket).
8. Worker → backend: `POST /agent/respond` with the user JWT and `{session_id, text}`.
9. Backend → Sarvam: `POST https://api.sarvam.ai/v1/chat/completions`.
10. LiveKit → browser: subscribed audio track, played by an attached `HTMLAudioElement`. Transcription events update the two caption boxes.

## 7. Persistence

| Data | Where | Survives backend restart |
| --- | --- | --- |
| Users and password hashes | `users_db` in the auth process | No |
| Chat messages | `llm_service.sessions` | No |
| User JWT | Browser `localStorage.auth_token` | The string remains. It only works if `JWT_SECRET` is unchanged and you do not need the user row for login. Start checks the signature, not `users_db`. Login after a restart fails until you sign up again, because the user row is gone. |
| Voice tuning | `agent-backend/data/voice_tuning.json` | Yes |
| LiveKit room | LiveKit server memory | No. Stop or a server restart ends it. |

## 8. Failure behavior that is implemented

- No JWT on Start: the page sets `Please sign in before starting the voice session.` It does not call the backend.
- Bad JWT: HTTP 401 `{"detail":"Invalid token"}` or the expired-token detail. The page shows the raw body.
- Token route succeeds but metadata is missing in the job: worker returns. The browser stays in the room with no agent audio.
- Tuning GET fails: the call still starts with constructor defaults.
- `/agent/respond` fails or returns an empty `response`: the worker speaks the sorry sentence.
- Sarvam chat fails inside a successful `/agent/respond`: the backend returns the trouble sentence and that is what is spoken.
- `false_interruption_timeout` of 0 is passed as `None`.
- `user_away_timeout`, `max_user_words`, and `max_user_seconds` of 0 are passed as `None` (feature off).

## 9. Packages that define the voice behavior

- `livekit-agents==1.9.5` — `Agent`, `AgentSession`, `JobContext`, `cli.run_app`, `WorkerOptions`. Turn handling is the `turn_handling` dict, not the deprecated flat `min_endpointing_delay` arguments.
- `livekit-plugins-sarvam==1.9.5` — `STTRealtime`, `TTS`, `LLM`.
- `livekit-api==2.0.1` — `AccessToken`, `VideoGrants`, `RoomConfiguration`, `RoomAgentDispatch`.
- `livekit-client` 2.26.x — `Room`, `RoomEvent`, `Track`.

Changing those pins can change constructor names. `agent.py` is written against 1.9.5.

# LiveKit connection flow

Technical detail for the hop from the browser to the LiveKit worker: token request, signaling, media, room dispatch, and the worker joining the room. The turn after that join is in `Voice_flow.md`.

The running setup serves the local page on port `3000` and HTTPS on port `8443`, picks the LiveKit URL from the host the browser used, and publishes WebRTC media on TCP `7881` and UDP `7882`.

## What this hop does

```
Browser
  │ 1. POST /livekit/token   { "mode": "voice" | "autosuggest", "noise_cancellation_mode": "off" | "dfn3" | "voxlock" }
  │ 2. WebRTC signaling      ws://localhost:7880
  │                          or wss://<host>:8443/rtc
  │ 3. WebRTC media          TCP 7881, UDP 7882
  ▼
LiveKit server
  │ creates room voice-<session_id>
  │ dispatches agent "voice"
  ▼
LiveKit worker
  │ joins the room and receives microphone frames
  │ Off, DeepFilterNet3 (DFN3), or VoxLock, from the voice page
```

Nothing in this hop sends a WAV file. The browser publishes a WebRTC microphone track. The worker receives those frames inside the LiveKit room. The voice page has a three-way **Noise cancellation** control (Off / DFN3 / VoxLock), default Off, remembered in `localStorage.noise_cancellation_mode`. The frontend loads neither model. VoxLock ([arXiv 2610.40727](https://arxiv.org/pdf/2610.40727)) gets no voice sample: audio passes through until it has heard 3 s of speech, then it keeps that voice and removes the others.

The page also has three **Browser audio** switches, Echo cancellation, Noise suppression, and Auto gain, all on by default and stored in `localStorage.browser_audio_processing`. They control the browser's own `getUserMedia` processing and are independent of the worker mode.

## Where the browser opens the page

| Page | API base used by the page | LiveKit URL returned by the token |
| --- | --- | --- |
| `http://localhost:3000` | `http://localhost:8002` | `ws://localhost:7880` |
| `http://<lan-ip>:3000` | `http://<lan-ip>:8002` | `ws://<lan-ip>:7880` |
| `https://<host>:8443` | `https://<host>:8443` | `wss://<host>:8443` |
| `http://<host>:8080` | redirected by nginx | `https://<host>:8443` |

`frontend-ui/src/services/auth.js` chooses the API base. An HTTPS page always calls the same host and port, so `https://172.29.182.162:8443` posts to that origin. Nginx then forwards `/auth/`, `/livekit/`, and `/agent/` to the backend.

A page opened as `http://<lan-ip>:3000` is not a secure context. The browser can load the page and sign in, and it will refuse the microphone. A remote call uses `https://<lan-ip>:8443`.

The certificate in `nginx/ssl/` is self-signed. Chrome shows `ERR_CERT_AUTHORITY_INVALID` until **Proceed to &lt;host&gt; (unsafe)** is used. `nginx/generate-ssl.sh` writes a certificate for `LIVEKIT_NODE_IP`, plus `localhost` and `127.0.0.1`.

## Step 1. Start asks for a room token

`VoiceWidget.startListening` in `frontend-ui/src/components/VoiceWidget.jsx`:

1. Reads `localStorage.auth_token`. If it is missing, the page asks the user to sign in.
2. Sends:

```http
POST /livekit/token
Authorization: Bearer <user jwt>
Content-Type: application/json

{"mode":"voice","noise_cancellation":false,"noise_cancellation_mode":"off"}
```

`mode` is the Flow dropdown. Allowed values are `voice` and `autosuggest`. Any other value is stored as `voice`. `noise_cancellation_mode` is the voice-page control: `off`, `dfn3`, or `voxlock`. A missing or unknown value falls back to the old boolean `noise_cancellation` (true means `dfn3`), then `off`.

3. `agent-backend/app/routes/livekit.py` verifies the JWT through `get_current_user`. A bad signature returns `{"detail":"Invalid token"}`. An expired token returns `{"detail":"Token has expired"}`.
4. The backend creates `session_id` with `uuid4()` and an empty chat in `llm_service`.
5. The room name is `voice-<session_id>`.
6. Room metadata and the agent-dispatch metadata are the same JSON:

```json
{"user_token":"<user jwt>","session_id":"<uuid>","mode":"voice","noise_cancellation":false,"noise_cancellation_mode":"off","user_id":"<user id>"}
```

The user JWT is stored in room metadata so the worker can call the backend later. It is not written to the step logs.

7. The LiveKit token is minted with `livekit.api.AccessToken`:
   - identity and name are the user id
   - `room_join`, `can_publish`, and `can_subscribe` are true
   - `RoomAgentDispatch(agent_name="voice")` so the named worker receives the job
8. The response is `{url, token, room}`.

`url` is chosen by `_browser_livekit_url`:

- HTTPS request: `wss://<hostname>:8443`, port from `LIVEKIT_PUBLIC_HTTPS_PORT`
- `localhost` or `127.0.0.1` over HTTP: `LIVEKIT_PUBLIC_URL`, default `ws://localhost:7880`
- any other HTTP host: `ws://<hostname>:7880`

On success the backend logs `Step 2. Start creates the room successfully completed`.

## Step 2. The browser opens signaling and the microphone

After the token response, `VoiceWidget` does this:

1. `new Room()` from `livekit-client`.
2. Listens for remote audio, transcription, data messages, agent state, and disconnect.
3. `room.connect(roomInfo.url, roomInfo.token)`.
4. Publishes the current noise mode on data topic `noise_cancellation`.
5. `setMicrophoneEnabled(true, {echoCancellation, noiseSuppression, autoGainControl})` from the Browser audio switches, which calls `getUserMedia` and publishes the microphone track.
6. Every 200 ms, reads `localParticipant.audioLevel` for the orb.

If the noise mode changes during Connecting or Listening, the page saves `localStorage` and publishes `{"type":"noise_cancellation","mode":"dfn3","enabled":true}` on that same topic (`enabled` is kept for older workers). If a Browser audio switch changes mid-call, the page calls `LocalAudioTrack.applyConstraints`, and restarts the microphone track if the browser ignores the live change. Flow stays locked during a call. The noise and browser controls stay enabled.

`livekit-client` opens signaling at the returned URL. For `wss://<host>:8443` it uses the path `/rtc`. Nginx location `/rtc` upgrades that WebSocket and proxies it to `livekit:7880`.

If signaling fails, `livekit-client` raises `could not establish signal connection: ...` and the page shows that text. A common cause on another computer was a token URL of `ws://localhost:7880`, which points at that other computer.

## Step 3. LiveKit server, ports, and media address

Compose starts the server as:

```text
livekit-server --dev --bind 0.0.0.0 --node-ip ${LIVEKIT_NODE_IP}
```

| Host port | Protocol | Use |
| --- | --- | --- |
| 7880 | TCP | Signaling, published directly. Also the target of the nginx `/rtc` proxy |
| 7881 | TCP | WebRTC over TCP |
| 7881 | UDP | Published, kept for the earlier dev mapping |
| 7882 | UDP | WebRTC media for LiveKit 1.14 dev mode |

`LIVEKIT_NODE_IP` is the address LiveKit puts in ICE candidates. It must be an address the browser can route to. The current value is the LAN address of this machine. If that address changes, update `.env`, regenerate the certificate, and recreate `livekit`, `livekit-agent`, and `nginx`.

The other computer must be able to reach TCP `8443` for the HTTPS page and signaling, plus TCP `7881` and UDP `7882` for audio. Nginx does not carry the audio.

`LIVEKIT_KEYS` on the server is `"${LIVEKIT_API_KEY}: ${LIVEKIT_API_SECRET}"`, with a colon and a space. The backend and the worker use the same pair. The dev default is `devkey` / `secret`.

## Step 4. The worker is dispatched and joins

`livekit-agent/agent.py` registers with LiveKit as agent name `voice`. The room token's `RoomAgentDispatch` creates a job for that name. Without that dispatch, the worker stays registered and never joins the room.

The worker container uses `network_mode: "service:livekit"`, so it shares the LiveKit container's network. Inside that namespace, `127.0.0.1:7880` is the LiveKit process. The start command adds `127.0.0.1 livekit` to `/etc/hosts` when the name `livekit` does not resolve. `LIVEKIT_URL` is `ws://livekit:7880`. `BACKEND_URL` is `http://backend:8000`, which resolves on the Docker network that belongs to the LiveKit container.

`entrypoint`:

1. `await ctx.connect()`.
2. Reads metadata from the job, then from the room, with `_call_metadata`.
3. Requires `user_token` and `session_id`. If either is missing, it logs `Missing session metadata` and returns. The room stays up and silent.
4. Reads `mode`. Only `voice` and `autosuggest` are kept. Reads `noise_cancellation_mode`, falling back to the old boolean `noise_cancellation` (true means `dfn3`), default `off`.
5. `GET http://backend:8000/tuning` and selects the `voice` or `autosuggest` profile. If the fetch fails, the call uses the built-in defaults.
6. Builds Sarvam STT, Bulbul TTS, and turn handling from that profile.
7. Starts the noise processor from the prewarmed DeepFilterNet3 and VoxLock models and listens for live `noise_cancellation` data messages.
8. `await session.start(...)` with that processor on the audio input, so Sarvam receives the frames after the selected mode.
9. Logs `Step 3. The worker joins successfully completed`.

`session.start` returns after the session is up. The job stays alive until the room closes.

`agent.py` and `deepfilter.py` are bind-mounted read-only into the worker. A code change needs a container restart. A requirements or Dockerfile change needs an image rebuild. The worker image also caches the DeepFilterNet3 and VoxLock (`voxlock==1.3.1`, int8) ONNX models.

## What the worker does with the audio after it joins

- **DFN3**: DeepFilterNet3 enhances the microphone frames before Sarvam.
- **VoxLock**: a per-call `live()` stream runs on its own thread with `VOXLOCK_THREADS` ONNX threads (default 2; one thread is slower than real time on this machine). Frames are resampled 24 kHz to 16 kHz and back with `soxr`. Until VoxLock has heard 3 s of speech, the original frames go through. At the lock it replays the call so far (up to 30 s), so isolation starts a few seconds later. After that, input older than about 200 ms is dropped to keep the delay bounded, and the original frame is used whenever isolated audio is not ready.
- **Off**: the original frames go through.

Any model or frame failure passes the original audio through. LiveKit then delivers those frames to `sarvam.STTRealtime`. Defaults, unless the matching tuning profile changes them:

- model `saaras:v3-realtime`
- language `en-IN`
- `stream_type` `fast`
- recognition mode `transcribe`
- `endpointing` `vad`, so Sarvam decides when the utterance ended

There is no local Silero VAD (`vad=None`). Turn detection is `stt`. After Sarvam marks the end of speech, the worker waits `min_delay` (default 0.5 s) and at most `max_delay` (default 3 s).

A final non-empty transcript logs `Step 4. User speech goes to Sarvam successfully completed`.

Partial and final transcripts are published on the room. The browser `TranscriptionReceived` handler puts the local user's text in **Your message**. A final user segment sets the orb to thinking.

### Voice Bot

`BackendVoiceAgent.llm_node` takes the latest user text and posts:

```http
POST http://backend:8000/agent/respond
Authorization: Bearer <user jwt from room metadata>
{"session_id":"<uuid>","text":"<transcript>"}
```

The backend checks the JWT, loads the Voice Bot reply settings, and calls Sarvam chat completions. The worker yields the reply string. Bulbul speaks it. The audio is published as the worker's track. The browser attaches that track to an `<audio autoplay>` element.

When the spoken reply finishes and was not interrupted, the worker logs `Step 6. Speech comes back to the device successfully completed`.

### Autosuggest

The same STT transcript is sent as `user_query`:

```http
POST http://backend:8000/agent/autosuggest
Authorization: Bearer <user jwt from room metadata>
{"session_id":"<uuid>","text":"<transcript>"}
```

The backend calls `AI_SEARCH_URL` with the Autosuggest tuning values for model, city, area, and timeout. `chat_id` is the session id. The API body is returned as pretty-printed JSON. The worker publishes that text on the room data channel with topic `autosuggest`. The page writes it under **Search result**. This path does not yield text into TTS, so the result is not spoken. Preemptive generation is turned off for this mode.

## Tuning read on this hop

The worker reads tuning once, inside `entrypoint`, before `session.start`. The tuner page is `http://localhost:3001`.

`GET /tuning` returns two profiles:

- `voice`: `stt`, `tts`, `turn`, `llm`
- `autosuggest`: `stt`, `turn`, `search`

A call already connected keeps the profile it started with. The saved file is `agent-backend/data/voice_tuning.json` on the backend bind mount.

## Logs for this hop

| When | Where | Log |
| --- | --- | --- |
| Login succeeded | backend | `Step 1. Sign in, still on the device successfully completed` |
| Room token minted | backend | `Step 2. Start creates the room successfully completed` |
| Worker session started | worker | `Step 3. The worker joins successfully completed` |
| Final user transcript | worker | `Step 4. User speech goes to Sarvam successfully completed` |
| Voice Bot reply stored | backend | `Step 5. Reply text is written on the backend successfully completed` |
| Spoken reply finished | worker | `Step 6. Speech comes back to the device successfully completed` |

Worker logs are JSON and include `room`, `room_id`, `job_id`, and `agent_name`. The room name ends with the session id.

## Stop

Stop calls `room.disconnect()`. The worker job ends when the participant leaves and the room closes. Chat history stays in backend memory until `voice_agent_backend` restarts. Users are also only in that process memory.

## Files

| File | Role in this hop |
| --- | --- |
| `frontend-ui/src/components/VoiceWidget.jsx` | Flow dropdown, Off / DFN3 / VoxLock control, Browser audio switches, token request, room connect, microphone, captions, search result |
| `frontend-ui/src/services/auth.js` | API base for localhost, LAN HTTP, and HTTPS |
| `agent-backend/app/routes/livekit.py` | JWT check, room token, dispatch, browser LiveKit URL |
| `nginx/nginx.conf` | HTTPS page, API proxy, `/rtc` signaling proxy |
| `docker-compose.yml` | Published ports, `LIVEKIT_NODE_IP`, worker network |
| `livekit-agent/agent.py` | Worker join, STT, Voice Bot reply, Autosuggest result |
| `livekit-agent/deepfilter.py` | Off / DeepFilterNet3 / VoxLock on microphone frames before Sarvam, plus `/noise` scope data |
| `agent-backend/app/routes/agent.py` | `/agent/respond` and `/agent/autosuggest` |
| `agent-backend/app/services/voice_tuning.py` | Separate Voice Bot and Autosuggest profiles |

# Voice flow

One turn, from the microphone on the user device to the result on that same device.

On this machine, open `http://localhost:3000`. From another computer, open `https://<LAN-IP>:8443`. LiveKit advertises `LIVEKIT_NODE_IP` for media, currently the LAN address of this machine.

The Flow dropdown chooses the path. **Voice Bot** is the spoken reply. **Autosuggest** transcribes the speech, sends that text as `user_query`, and shows the search response.

**Noise cancellation** is a three-way control on the voice page: **Off**, **DFN3**, or **VoxLock**. The first visit is Off. Later visits restore the last choice from `localStorage.noise_cancellation_mode`; an old `noise_cancellation=true` becomes DFN3. The control stays usable during a live call. Both models run only in the LiveKit worker, after LiveKit delivers microphone frames and before Sarvam.

- **DFN3** is DeepFilterNet3. It removes background noise.
- **VoxLock** ([arXiv 2610.40727](https://arxiv.org/pdf/2610.40727)) keeps the caller's voice and removes other voices. No voice sample is given, so audio passes through unchanged until VoxLock has heard 3 s of speech. It then locks onto that voice. The lock first replays the call so far, up to 30 s, so isolation starts a few seconds after the 3 s of speech.

**Browser audio** has three separate switches: Echo cancellation, Noise suppression, and Auto gain. All are on by default and stored in `localStorage.browser_audio_processing`. They are passed to `getUserMedia` at connect and applied mid-call with `applyConstraints`, or a microphone restart if the browser ignores the live change. They are independent of the worker noise mode.

## Voice Bot

```
User device                         This machine
-----------                         ------------
Microphone
  │ getUserMedia
  ▼
Browser
  │ 1. POST /livekit/token   {"mode":"voice","noise_cancellation_mode":"off"}
  │ 2. WebRTC signaling      ws://localhost:7880
  │                          or wss://<host>:8443/rtc
  │ 3. WebRTC audio          TCP 7881, UDP 7882
  ▼
LiveKit server
  │ room + agent dispatch "voice"
  ▼
LiveKit worker
  │ Off, DFN3, or VoxLock
  ▼
Sarvam streaming STT
  │ final transcript
  ▼
Worker llm_node
  │ POST /agent/respond
  ▼
Agent backend
  │ Sarvam chat completion
  ▼
Reply text
  │
  ▼
Bulbul TTS
  │ audio frames into the room
  ▼
LiveKit server
  │ remote audio track
  ▼
Browser <audio>
  │
  ▼
Speaker
```

Captions travel beside the audio. LiveKit transcription events fill **Your message** and **Assistant says**. The orb follows the worker attribute `lk.agent.state`.

## Autosuggest

The same microphone, token, signaling, media, and STT path runs first. After the final transcript the worker does not speak:

```
Final transcript
  │ POST /agent/autosuggest
  ▼
Agent backend
  │ POST AI_SEARCH_URL
  │ user_query = transcript
  ▼
Search JSON
  │ LiveKit data topic "autosuggest"
  ▼
Browser "Search result"
```

## 1. Sign in, still on the device

`frontend-ui/src/pages/VoicePage.jsx` shows the login card until `localStorage` has `auth_token`.

`frontend-ui/src/services/auth.js` chooses the API base:

- HTTPS page: the same host and port, for example `https://172.29.182.162:8443`
- `localhost` or `127.0.0.1` over HTTP: `http://localhost:8002`
- any other HTTP host: `http://<host>:8002`

- `POST /auth/signup` stores the user in the backend process memory. The password is SHA-256.
- `POST /auth/login` checks that store and returns a JWT (`sub` = user id, HS256, 24 hours). The page saves `access_token` as `auth_token`.

Nothing is spoken yet. No LiveKit room exists. A successful login logs `Step 1. Sign in, still on the device successfully completed`.

## 2. Start creates the room

`VoiceWidget.startListening` in `frontend-ui/src/components/VoiceWidget.jsx`:

1. Reads the JWT. If it is missing, the page asks you to sign in.
2. `POST /livekit/token` with `Authorization: Bearer <jwt>` and `{"mode":"voice","noise_cancellation":false,"noise_cancellation_mode":"off"}` or the Autosuggest equivalent. `noise_cancellation_mode` is `off`, `dfn3`, or `voxlock`. If it is missing or unknown, the old boolean `noise_cancellation=true` means `dfn3`, otherwise `off`.
3. `agent-backend/app/routes/livekit.py` verifies the JWT. A bad or old token returns `{"detail":"Invalid token"}`.
4. The backend creates `session_id` (UUID) and an empty chat in `llm_service`.
5. It mints a LiveKit room JWT for room `voice-<session_id>`.
   - Identity is the user id.
   - Grants: join, publish, subscribe.
   - Room metadata and the agent dispatch metadata are the same JSON: `{"user_token","session_id","mode","noise_cancellation","noise_cancellation_mode","user_id"}`.
   - Dispatch name is `voice`, which is the worker's `agent_name`.
6. The response is `{url, token, room}`.
   - HTTPS page: `wss://<host>:8443`
   - localhost HTTP: `LIVEKIT_PUBLIC_URL`, default `ws://localhost:7880`
   - other HTTP host: `ws://<host>:7880`

The browser then:

1. `new Room()` from `livekit-client`.
2. Subscribes to remote audio, transcription, data messages, agent state, and disconnect.
3. `room.connect(url, token)`.
4. Publishes the noise mode, then `setMicrophoneEnabled(true, {echoCancellation, noiseSuppression, autoGainControl})` from the Browser audio switches, which calls `getUserMedia` and publishes a microphone track.
5. Every 200 ms, reads `localParticipant.audioLevel` for the orb.

On the HTTPS page, signaling goes to `/rtc`. Nginx upgrades that WebSocket and proxies it to LiveKit. Call audio uses TCP `7881` and UDP `7882` directly.

A successful token logs `Step 2. Start creates the room successfully completed`.

## 3. The worker joins

`livekit-agent/agent.py` is already registered with LiveKit as worker `voice`. The room token's `RoomAgentDispatch` gives it a job.

`entrypoint`:

1. `ctx.connect()`.
2. Reads `user_token`, `session_id`, `mode`, and `noise_cancellation_mode` from job metadata, then room metadata. Missing mode falls back to the old boolean `noise_cancellation` (true means DFN3), then off.
3. `GET http://backend:8000/tuning` and loads the `voice` or `autosuggest` profile. If the fetch fails, the call uses the built-in defaults.
4. Builds Sarvam STT, Bulbul TTS, and turn handling from that profile.
5. `AgentSession.start` with `BackendVoiceAgent`. Microphone frames go through the selected noise mode, then to Sarvam.
6. A later mode change arrives as a reliable data message `{"type":"noise_cancellation","mode":"voxlock","enabled":true}` on topic `noise_cancellation`. Room metadata stays the value from token mint.

The worker shares the LiveKit container's network, so `127.0.0.1:7880` is the LiveKit server and `backend:8000` is still the Compose backend. The browser uses the published host ports.

A successful session start logs `Step 3. The worker joins successfully completed`.

## 4. User speech goes to Sarvam

The microphone track is WebRTC audio, not a WAV file and not a browser WebSocket of PCM chunks.

In DFN3 mode the worker runs DeepFilterNet3 on those frames first (48 kHz inside the model, about 32 ms delay). In VoxLock mode a per-call VoxLock `live()` stream runs on its own thread: frames are resampled from 24 kHz to 16 kHz and back with `soxr`, and the original frame is used whenever isolated audio is not ready. Once locked, input older than about 200 ms is dropped so the delay stays bounded. VoxLock uses `VOXLOCK_THREADS` ONNX threads, default 2; one thread is slower than real time on this machine. In Off mode the original frames go through. A model or frame failure logs and passes the original audio through, so the call still runs.

LiveKit then delivers the frames to `sarvam.STTRealtime`:

- Model default `saaras:v3-realtime`
- Language `en-IN`
- `stream_type` `fast`
- `mode` `transcribe`
- `endpointing` `vad` (Sarvam decides when the utterance ended)

There is no local Silero VAD (`vad=None`). Turn detection mode is `stt`: the worker trusts Sarvam's end-of-speech, then waits `min_delay` (default 0.5 s) and at most `max_delay` (default 3 s) before treating the turn as finished.

Partial and final transcripts are published on the room. The browser `RoomEvent.TranscriptionReceived` handler:

- If the participant is the local user, the text goes to **Your message**. A final user segment also sets the orb to thinking.
- Otherwise the text goes to **Assistant says**.

A final non-empty transcript logs `Step 4. User speech goes to Sarvam successfully completed`.

## 5. Reply text, or the search result

### Voice Bot

`BackendVoiceAgent.llm_node` does not call Sarvam's LLM class for the words. It takes the latest user message from the LiveKit chat context and posts:

```http
POST http://backend:8000/agent/respond
Authorization: Bearer <the same user JWT stored in room metadata>
{"session_id":"<uuid>","text":"<transcript>"}
```

`agent-backend/app/routes/agent.py` checks the JWT again, then `llm_service.get_agent_response`:

1. Loads the Voice Bot reply settings (`system_prompt`, model, temperature, top_p, max_tokens, history length, timeout).
2. Builds messages: system prompt, the last N stored turns, then this user line.
3. `sarvam_client.call_llm` posts to `https://api.sarvam.ai/v1/chat/completions`.
4. `clean_assistant_reply` strips reasoning tags the model sometimes emits.
5. Appends the user line and the reply to the in-memory session.

The worker yields that string. LiveKit sends it to Bulbul. A successful stored reply logs `Step 5. Reply text is written on the backend successfully completed`.

### Autosuggest

The worker posts the same transcript to `/agent/autosuggest`. The backend calls `AI_SEARCH_URL` with:

- `chat_id` = session id
- `user_query` = transcript
- `model`, `city`, `area`, and timeout from the Autosuggest tuning profile

The API body comes back as pretty-printed JSON. The worker publishes it on the room data channel with topic `autosuggest`. The page writes it under **Search result**. This path does not yield text into TTS.

## 6. Speech comes back to the device

This step is Voice Bot only.

`sarvam.TTS` default:

- Model `bulbul:v3`
- Speaker `ritu`
- Language `en-IN`
- Pace `1.0`

Bulbul audio is published as the worker's audio track in the room. LiveKit forwards it to subscribers.

On the device, `RoomEvent.TrackSubscribed` sees `Track.Kind.Audio`, calls `track.attach()`, and appends the `<audio autoplay>` element. The browser plays it on the speakers.

While the worker is in `speaking`, it sets participant attribute `lk.agent.state`. The page maps that to the orb: `listening`, `thinking`, `speaking`.

When the spoken reply finishes and was not interrupted, the worker logs `Step 6. Speech comes back to the device successfully completed`.

## 7. Interrupt and stop

If interruptions are enabled (the default on Voice Bot), speech from the caller that lasts at least `min_interruption_seconds` (default 0.5) can stop the current reply. `min_interruption_words` defaults to 0, so sound alone can qualify. A false interruption can resume if the caller goes quiet inside `false_interruption_timeout` (default 2 s).

Stop on the page calls `room.disconnect()`. The worker job ends when the room closes. The chat history remains in backend memory until that process restarts.

## What does not travel this path

- The browser does not send WAV frames.
- The browser does not call `/agent/respond` or `/agent/autosuggest`.
- Nginx proxies LiveKit signaling on `/rtc` for the HTTPS page. Call audio uses ports `7881` and `7882`.
- Tuner changes do not alter a room that has already started. The worker reads tuning once inside `entrypoint`.
- The tuner has no noise-cancellation or browser audio control. Those live on the voice page.
- `/noise` shows the selected mode from the worker's `noise_scope` packets (`mode`, `enabled`, `voxlock_locked`). In VoxLock mode it says whether the worker is still learning the voice or is isolating the caller.
- Autosuggest does not speak the search result, and it does not write the Voice Bot step 5 or step 6 logs.

# Voice flow

One turn, from the microphone on the user device to the speaker on that same device.

The browser must be on the machine that runs Docker. LiveKit tells the browser to send and receive media at `127.0.0.1`.

```
User device                         This machine
-----------                         ------------
Microphone
  │ getUserMedia
  ▼
Browser (localhost:3000)
  │ 1. HTTPS/HTTP  POST /livekit/token
  │ 2. WebRTC signaling  ws://localhost:7880
  │ 3. WebRTC audio      UDP/TCP 7881
  ▼
LiveKit server
  │ room + agent dispatch "voice"
  ▼
LiveKit worker
  │ audio frames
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

Captions travel beside the audio. LiveKit transcription events fill "Your message" and "Assistant says". The orb follows the worker attribute `lk.agent.state`.

## 1. Sign in, still on the device

`frontend-ui/src/pages/VoicePage.jsx` shows the login card until `localStorage` has `auth_token`.

`frontend-ui/src/services/auth.js` posts to `http://localhost:8002` when the page host is `localhost` or `127.0.0.1`.

- `POST /auth/signup` stores the user in the backend process memory. The password is SHA-256, not bcrypt.
- `POST /auth/login` checks that store and returns a JWT (`sub` = user id, HS256, 24 hours). The page saves `access_token` as `auth_token`.

Nothing is spoken yet. No LiveKit room exists.

## 2. Start creates the room

`VoiceWidget.startListening` in `frontend-ui/src/components/VoiceWidget.jsx`:

1. Reads the JWT. If it is missing, the page asks you to sign in.
2. `POST http://localhost:8002/livekit/token` with `Authorization: Bearer <jwt>`.
3. `agent-backend/app/routes/livekit.py` verifies the JWT. A bad or old token returns `{"detail":"Invalid token"}`.
4. The backend creates `session_id` (UUID) and an empty chat in `llm_service`.
5. It mints a LiveKit room JWT for room `voice-<session_id>`.
   - Identity is the user id.
   - Grants: join, publish, subscribe.
   - Room metadata and the agent dispatch metadata are the same JSON: `{"user_token","session_id"}`.
   - Dispatch name is `voice`, which is the worker's `agent_name`.
6. The response is `{url, token, room}`. `url` is `LIVEKIT_PUBLIC_URL`, default `ws://localhost:7880`.

The browser then:

1. `new Room()` from `livekit-client`.
2. Subscribes to remote audio, transcription, agent state, and disconnect.
3. `room.connect(url, token)`.
4. `setMicrophoneEnabled(true)`, which calls `getUserMedia` and publishes a microphone track.
5. Every 200 ms, reads `localParticipant.audioLevel` for the orb.

## 3. The worker joins

`livekit-agent/agent.py` is already registered with LiveKit as worker `voice`. The room token's `RoomAgentDispatch` gives it a job.

`entrypoint`:

1. `ctx.connect()`.
2. Reads `user_token` and `session_id` from job metadata, then room metadata.
3. `GET http://backend:8000/tuning` and builds Sarvam STT, Bulbul TTS, and turn handling from that JSON. If the fetch fails, the call uses the built-in defaults.
4. `AgentSession.start` with `BackendVoiceAgent`.

The worker shares the LiveKit container's network, so `127.0.0.1:7880` is the LiveKit server and `backend:8000` is still the Compose backend. The browser uses the published host ports `7880` and `7881`.

## 4. User speech goes to Sarvam

The microphone track is WebRTC audio, not a WAV file and not a browser WebSocket of PCM chunks.

LiveKit delivers frames to `sarvam.STTRealtime`:

- Model default `saaras:v3-realtime`
- Language `en-IN`
- `stream_type` `fast`
- `mode` `transcribe`
- `endpointing` `vad` (Sarvam decides when the utterance ended)

There is no local Silero VAD (`vad=None`). Turn detection mode is `stt`: the worker trusts Sarvam's end-of-speech, then waits `min_delay` (default 0.5 s) and at most `max_delay` (default 3 s) before treating the turn as finished.

Partial and final transcripts are published on the room. The browser `RoomEvent.TranscriptionReceived` handler:

- If the participant is the local user, the text goes to "Your message". A final user segment also sets the orb to thinking.
- Otherwise the text goes to "Assistant says".

## 5. Reply text is written on the backend

`BackendVoiceAgent.llm_node` does not call Sarvam's LLM class for the words. It takes the latest user message from the LiveKit chat context and posts:

```http
POST http://backend:8000/agent/respond
Authorization: Bearer <the same user JWT stored in room metadata>
{"session_id":"<uuid>","text":"<transcript>"}
```

`agent-backend/app/routes/agent.py` checks the JWT again, then `llm_service.get_agent_response`:

1. Loads tuning (`system_prompt`, model, temperature, top_p, max_tokens, history length, timeout).
2. Builds messages: system prompt, the last N stored turns, then this user line.
3. `sarvam_client.call_llm` posts to `https://api.sarvam.ai/v1/chat/completions`.
4. `clean_assistant_reply` strips reasoning tags the model sometimes emits.
5. Appends the user line and the reply to the in-memory session.

The worker yields that string. LiveKit sends it to Bulbul.

## 6. Speech comes back to the device

`sarvam.TTS` default:

- Model `bulbul:v3`
- Speaker `ritu`
- Language `en-IN`
- Pace `1.0`

Bulbul audio is published as the worker's microphone/audio track in the room. LiveKit forwards it to subscribers.

On the device, `RoomEvent.TrackSubscribed` sees `Track.Kind.Audio`, calls `track.attach()`, and appends the `<audio autoplay>` element. The browser plays it on the speakers.

While the worker is in `speaking`, it sets participant attribute `lk.agent.state`. The page maps that to the orb: `listening`, `thinking`, `speaking`.

## 7. Interrupt and stop

If interruptions are enabled (the default), speech from the caller that lasts at least `min_interruption_seconds` (default 0.5) can stop the current reply. `min_interruption_words` defaults to 0, so sound alone can qualify. A false interruption can resume if the caller goes quiet inside `false_interruption_timeout` (default 2 s).

Stop on the page calls `room.disconnect()`. The worker job ends when the room closes. The chat history remains in backend memory until that process restarts.

## What does not travel this path

- The browser does not send WAV frames.
- The browser does not call `/agent/respond`.
- Nginx does not proxy ports `7880` or `7881`.
- Tuner changes do not alter a room that has already started. The worker reads tuning once inside `entrypoint`.

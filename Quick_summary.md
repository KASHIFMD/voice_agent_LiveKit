# Quick summary

A browser on this machine talks to a self-hosted LiveKit server. A Python worker in the same stack turns speech into text with Sarvam, asks the existing agent backend for the reply, and speaks that reply with Bulbul. The React page plays the worker's audio and shows the captions.

## What you open

| Page | URL | Role |
| --- | --- | --- |
| Voice | http://localhost:3000 | Sign in, press Start, talk |
| Tuner | http://localhost:3001 | Change hearing, turn-taking, voice, and reply settings |
| Backend docs | http://localhost:8002/docs | HTTP API |
| LiveKit | ws://localhost:7880 | WebRTC signaling for the browser |

Media uses TCP and UDP port `7881`. Nginx, if you use it, is on host ports `8080` and `8443`. It does not carry the voice media.

## Start

```bash
cd /home/justdial/Documents/projects_workspace/voice_agent_LiveKit
cp -n .env.example .env
# Set SARVAM_API_KEY in .env
docker compose up --build
```

Sign up on the voice page, log in, then press Start. Speak after the orb says Listening. Press Stop to leave the room.

Saved tuner values are in `agent-backend/data/voice_tuning.json`. They survive a restart. They apply to the next call, not the one already connected.

Accounts and chat history live in the backend process. Recreating that container clears them. Log out and sign up again if Start returns `Invalid token`.

## Pieces

- `frontend-ui` — React page. `livekit-client` joins the room and plays remote audio.
- `agent-backend` — signup, login, `POST /livekit/token`, `POST /agent/respond`, `GET/PUT /tuning`.
- `livekit` — `livekit/livekit-server`, dev keys, `node_ip` `127.0.0.1`.
- `livekit-agent` — worker named `voice`. Sarvam streaming STT and Bulbul TTS. Reply text comes from the backend.
- `frontend-ui/tuning` — Streamlit controls for the next call.

More detail: `Readme.md`, `Voice_flow.md`, `TESTING_GUIDE.md`, `DETAILED_IMPLEMENTATION_SUMMARY.md`.

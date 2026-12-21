# Quick summary

A browser talks to a self-hosted LiveKit server. A Python worker in the same stack turns speech into text with Sarvam. **Voice Bot** asks the agent backend for the reply and speaks that reply with Bulbul. **Autosuggest** sends the transcript as `user_query` and shows the search response.

## What you open

| Page | URL | Role |
| --- | --- | --- |
| Voice, this machine | http://localhost:3000 | Sign in, choose a flow, press Start, talk |
| Voice, another computer | https://\<LAN-IP\>:8443 | Same page over HTTPS. Accept the self-signed certificate |
| Tuner | http://localhost:3001 | Separate Voice Bot and Autosuggest settings |
| Backend docs | http://localhost:8002/docs | HTTP API |
| LiveKit, this machine | ws://localhost:7880 | WebRTC signaling |
| LiveKit, HTTPS page | wss://\<LAN-IP\>:8443/rtc | Signaling through nginx |

Call audio uses TCP `7881` and UDP `7882`. Nginx is on host ports `8080` and `8443`. It carries the page, the HTTP API, and LiveKit signaling. Call audio goes to LiveKit directly.

## Start

```bash
cd /home/justdial/Documents/projects_workspace/voice_agent_LiveKit
cp -n .env.example .env
# Set SARVAM_API_KEY in .env
# For Autosuggest, also set AI_SEARCH_API_KEY
# Keep LIVEKIT_NODE_IP equal to this machine's LAN address
docker compose up --build
```

Sign up on the voice page, log in, choose **Voice Bot** or **Autosuggest**, then press Start. Speak after the orb says Listening. Press Stop to leave the room.

Saved tuner values are in `agent-backend/data/voice_tuning.json`. They survive a restart. They apply to the next call of that flow.

Accounts and chat history live in the backend process. Recreating that container clears them. Log out and sign up again if Start returns `Invalid token`.

## Pieces

- `frontend-ui` — React page. `livekit-client` joins the room, plays remote audio, and shows the Autosuggest result.
- `agent-backend` — signup, login, `POST /livekit/token`, `POST /agent/respond`, `POST /agent/autosuggest`, `GET/PUT /tuning`.
- `livekit` — `livekit/livekit-server`, dev keys, `node_ip` from `LIVEKIT_NODE_IP`.
- `livekit-agent` — worker named `voice`. Sarvam streaming STT. Voice Bot also uses Bulbul TTS. Autosuggest publishes the search result on the room.
- `frontend-ui/tuning` — Streamlit controls for the next call of each flow.
- `nginx` — HTTPS on `8443`, including `/rtc` signaling.

More detail: `Readme.md`, `Voice_flow.md`, `LIVEKIT_CONNECTION_FLOW.md`, `TESTING_GUIDE.md`, `DETAILED_IMPLEMENTATION_SUMMARY.md`.

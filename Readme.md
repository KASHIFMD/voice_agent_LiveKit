# Voice assistant

The browser joins a LiveKit room. A worker listens with Sarvam. **Voice Bot** asks the agent backend for the words to say and speaks them with Bulbul. **Autosuggest** sends the transcript as `user_query` and shows the search response on the page.

Read next:

- `Quick_summary.md` — ports and the start command
- `Voice_flow.md` — one spoken turn, from the microphone back to the device
- `LIVEKIT_CONNECTION_FLOW.md` — token, signaling, media, and the worker join
- `TESTING_GUIDE.md` — how to check each hop
- `DETAILED_IMPLEMENTATION_SUMMARY.md` — services, tokens, code paths, and settings

## Run

Requirements: Docker, a Sarvam API key, and for Autosuggest an AI search key. On this machine, open `http://localhost:3000`. From another computer, open `https://<LAN-IP>:8443` after the certificate steps in `TESTING_GUIDE.md`.

```bash
cd /home/justdial/Documents/projects_workspace/voice_agent_LiveKit
cp -n .env.example .env
```

Set `SARVAM_API_KEY` in `.env`. For Autosuggest, also set `AI_SEARCH_API_KEY`. The LiveKit dev pair is `devkey` / `secret` unless you change `LIVEKIT_API_KEY` and `LIVEKIT_API_SECRET` together. The backend and the LiveKit server must use the same pair.

`LIVEKIT_NODE_IP` is the address LiveKit advertises for media. Keep it equal to the LAN address other computers will type. If that address changes, update `.env`, regenerate the certificate with `nginx/generate-ssl.sh`, and recreate `nginx`, `livekit`, and `livekit-agent`.

```bash
docker compose up --build
```

Open http://localhost:3000. Sign up, log in, choose **Voice Bot** or **Autosuggest**, allow the microphone, and press Start.

The tuner is http://localhost:3001. Voice Bot and Autosuggest keep separate settings. Save, then start a new call. A call that is already connected keeps the settings it started with.

## Services

| Compose service | Container | Host address |
| --- | --- | --- |
| frontend | `voice_agent_frontend` | http://localhost:3000 |
| tuning | `voice_agent_tuning` | http://localhost:3001 |
| backend | `voice_agent_backend` | http://localhost:8002 |
| livekit | `voice_agent_livekit` | ws://localhost:7880, TCP 7881, UDP 7882 |
| livekit-agent | `voice_agent_livekit_agent` | shares the LiveKit container network |
| nginx | `voice_agent_nginx` | http://localhost:8080, https://localhost:8443 |

```bash
docker compose ps
docker compose logs -f livekit livekit-agent backend
docker compose down
```

## Layout

```
voice_agent_LiveKit/
├── frontend-ui/          React voice page and Streamlit tuner
├── agent-backend/        Auth, reply text, search, LiveKit token, tuning file
├── livekit-agent/        Sarvam STT/TTS worker
├── nginx/                HTTPS proxy for the page, HTTP API, and LiveKit signaling
├── docker-compose.yml
└── .env
```

## HTTP API used by the page

- `POST /auth/signup` — create a user
- `POST /auth/login` — returns a JWT
- `POST /livekit/token` — Bearer JWT and `{"mode":"voice"|"autosuggest"}` in, `{url, token, room}` out
- `POST /agent/respond` — called by the worker for Voice Bot
- `POST /agent/autosuggest` — called by the worker for Autosuggest
- `GET /tuning` and `PUT /tuning` — used by the tuner

Interactive schema: http://localhost:8002/docs

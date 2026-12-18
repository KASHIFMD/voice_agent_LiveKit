# Voice assistant

The browser joins a LiveKit room on this machine. A worker listens with Sarvam, asks the agent backend for the words to say, and speaks them with Bulbul. The page plays that audio and shows the captions.

Read next:

- `Quick_summary.md` — ports and the start command
- `Voice_flow.md` — one spoken turn, from the microphone back to the speaker
- `TESTING_GUIDE.md` — how to check each hop
- `DETAILED_IMPLEMENTATION_SUMMARY.md` — services, tokens, code paths, and settings

## Run

Requirements: Docker, a Sarvam API key, and a browser on this same machine. LiveKit advertises `127.0.0.1`, so a browser on another computer will not receive the audio.

```bash
cd /home/justdial/Documents/projects_workspace/voice_agent_LiveKit
cp -n .env.example .env
```

Set `SARVAM_API_KEY` in `.env`. The LiveKit dev pair is `devkey` / `secret` unless you change `LIVEKIT_API_KEY` and `LIVEKIT_API_SECRET` together. The backend and the LiveKit server must use the same pair.

```bash
docker compose up --build
```

Open http://localhost:3000. Sign up, log in, allow the microphone, and press Start.

The tuner is http://localhost:3001. Save, then start a new call. A call that is already connected keeps the settings it started with.

## Services

| Compose service | Container | Host address |
| --- | --- | --- |
| frontend | `voice_agent_frontend` | http://localhost:3000 |
| tuning | `voice_agent_tuning` | http://localhost:3001 |
| backend | `voice_agent_backend` | http://localhost:8002 |
| livekit | `voice_agent_livekit` | ws://localhost:7880, TCP/UDP 7881 |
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
├── agent-backend/        Auth, reply text, LiveKit token, tuning file
├── livekit-agent/        Sarvam STT/TTS worker
├── nginx/                Optional HTTPS proxy for the page and HTTP API
├── docker-compose.yml
└── .env
```

## HTTP API used by the page

- `POST /auth/signup` — create a user
- `POST /auth/login` — returns a JWT
- `POST /livekit/token` — Bearer JWT in, `{url, token, room}` out
- `POST /agent/respond` — called by the worker, not by the browser
- `GET /tuning` and `PUT /tuning` — used by the tuner

Interactive schema: http://localhost:8002/docs

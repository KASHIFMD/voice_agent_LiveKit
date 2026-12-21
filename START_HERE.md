# Start here

## Setup

### 1. API keys

Create a Sarvam key at https://sarvam.ai/. Autosuggest also needs the AI search key.

### 2. Configure

```bash
cd /home/justdial/Documents/projects_workspace/voice_agent_LiveKit
cp -n .env.example .env
```

Set these in `.env`:

```bash
SARVAM_API_KEY=your_api_key_here
AI_SEARCH_API_KEY=your_ai_search_key_here
LIVEKIT_API_KEY=devkey
LIVEKIT_API_SECRET=secret
LIVEKIT_NODE_IP=172.29.182.162
LIVEKIT_PUBLIC_HTTPS_PORT=8443
```

Keep `LIVEKIT_NODE_IP` equal to this machine's LAN address:

```bash
ip -4 route get 1.1.1.1 | awk '{print $7}'
```

If that address differs from the certificate, follow the certificate steps in `TESTING_GUIDE.md`.

### 3. Run

```bash
docker compose up --build
```

Wait until the frontend, backend, LiveKit, worker, tuner, and nginx containers are up. The first build takes a few minutes.

### 4. Use

On this machine, open http://localhost:3000.

From another computer, open `https://<LAN-IP>:8443` and proceed past the self-signed certificate warning.

1. Click **Sign Up**
2. Enter a username, email, and password
3. Click **Login**
4. Choose **Voice Bot** or **Autosuggest**
5. Click **Start**
6. Say something

Voice Bot fills **Assistant says** and speaks the reply. Autosuggest fills **Search result** and does not speak.

## Already stuck?

### Voice needs a Sarvam key

The LiveKit worker calls Sarvam for speech-to-text. Voice Bot also calls Sarvam for the spoken reply. Set `SARVAM_API_KEY` in `.env` before `docker compose up --build`. Login and the orb still work if you only want to check the page.

Autosuggest needs `AI_SEARCH_API_KEY` as well. Without it, `/agent/autosuggest` returns `AI search is not configured`.

### Services not starting

```bash
docker compose logs
docker compose down
docker compose up --build
curl http://localhost:8002/health
```

### Backend not responding

```bash
docker compose logs backend
```

Common causes: `SARVAM_API_KEY` unset, `JWT_SECRET` missing, or a host port already in use.

## How to know it is working

### All services started

```bash
docker compose ps
```

Expect `voice_agent_frontend`, `voice_agent_backend`, `voice_agent_livekit`, `voice_agent_livekit_agent`, `voice_agent_tuning`, and `voice_agent_nginx`.

### Health check

```bash
curl http://localhost:8002/health
```

```json
{"status":"healthy","service":"agent-backend","version":"1.0.0"}
```

### Frontend loading

- Open http://localhost:3000
- See the login page
- Sign up and log in

### Voice Bot working

- Start succeeds
- Microphone permission is granted
- **Your message** shows the transcript
- **Assistant says** shows the reply
- The speakers play that reply

### Autosuggest working

- Flow is **Autosuggest**
- **Your message** shows the transcript
- **Search result** shows the search JSON
- The page does not speak that result

## Next steps

1. Architecture and ports → `Readme.md`
2. One spoken turn → `Voice_flow.md`
3. Token, signaling, and media → `LIVEKIT_CONNECTION_FLOW.md`
4. Checks for each hop → `TESTING_GUIDE.md`
5. Code paths and settings → `DETAILED_IMPLEMENTATION_SUMMARY.md`

## Need help?

1. **Microphone not working**
   - Check browser permissions
   - Use Chrome
   - On another computer, open the HTTPS page on port 8443. `http://<LAN-IP>:3000` cannot use the microphone.

2. **Voice room does not connect**
   - On localhost the token URL is `ws://localhost:7880`
   - On the HTTPS page the token URL is `wss://<LAN-IP>:8443`
   - Verify LiveKit is running: `docker compose ps`
   - Check the browser console

3. **STT/TTS not working**
   - Verify `SARVAM_API_KEY` is the real key in the root `.env`
   - Check `docker compose logs livekit-agent`

4. **Login fails**
   - Wait until the backend is healthy
   - After a backend recreate, sign up again. Accounts live in process memory.
   - Check `docker compose logs backend`

5. **Port conflicts**
   - Ports 3000, 3001, 8002, 7880, 7881, 7882, 8080, or 8443 in use
   - Change the mapping in `docker-compose.yml`

## Manual service start

Compose is the supported path. If you run pieces by hand:

### Backend

```bash
cd agent-backend
pip install -r requirements.txt
LIVEKIT_API_KEY=devkey LIVEKIT_API_SECRET=secret \
python -m uvicorn app.main:app --reload --port 8002
```

### LiveKit

```bash
docker run --rm -p 7880:7880 -p 7881:7881 -p 7881:7881/udp -p 7882:7882/udp \
  -e LIVEKIT_KEYS="devkey: secret" \
  livekit/livekit-server --dev --bind 0.0.0.0 --node-ip 172.29.182.162
```

Use this machine's current LAN address for `--node-ip`.

### LiveKit worker

```bash
cd livekit-agent
pip install -r requirements.txt
LIVEKIT_URL=ws://127.0.0.1:7880 \
LIVEKIT_API_KEY=devkey \
LIVEKIT_API_SECRET=secret \
BACKEND_URL=http://127.0.0.1:8002 \
SARVAM_API_KEY=your_api_key_here \
python agent.py dev
```

### Frontend

```bash
cd frontend-ui
npm install
npm start
```

The Compose frontend is a production build. A UI change in Docker needs `docker compose up --build frontend`.

## What is included

- React voice page with Voice Bot and Autosuggest
- FastAPI backend with auth, reply text, and search
- Self-hosted LiveKit and a named worker
- Sarvam STT, chat, and Bulbul TTS
- Streamlit tuner with separate settings for each flow
- Nginx HTTPS proxy for remote browsers
- Docker Compose for the stack

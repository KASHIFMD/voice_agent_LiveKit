# Testing guide

Checks for the LiveKit voice path. Run them from `/home/justdial/Documents/projects_workspace/voice_agent_LiveKit` after `docker compose up --build`.

Use a browser on this machine. Media is advertised as `127.0.0.1`.

## 1. Containers

```bash
docker compose ps
```

Expect `voice_agent_frontend`, `voice_agent_backend`, `voice_agent_livekit`, `voice_agent_livekit_agent`, `voice_agent_tuning`, and `voice_agent_nginx` to be up. The frontend and backend health checks should become healthy. The LiveKit server image has no health check in Compose; confirm it by the port and the worker log below.

```bash
curl -sS http://localhost:8002/health
curl -sS -o /dev/null -w 'frontend %{http_code}\n' http://localhost:3000/
curl -sS -o /dev/null -w 'tuner %{http_code}\n' http://localhost:3001/
```

Health body is `{"status":"healthy","service":"agent-backend","version":"1.0.0"}`. The page and the tuner return HTTP 200.

## 2. Worker registered

```bash
docker logs voice_agent_livekit_agent --tail 40
```

Look for `registered worker` and `"agent_name": "voice"`. If the log repeats connection failures, LiveKit is not reachable at `ws://livekit:7880` from the shared network, or `LIVEKIT_API_KEY` / `LIVEKIT_API_SECRET` do not match `LIVEKIT_KEYS` on the server.

## 3. Sign up and log in

On http://localhost:3000:

1. Sign up with a new username, email, and password.
2. Log in with the same username and password.
3. The voice card replaces the login card.

Accounts are stored only in the backend process. After `docker compose up` recreates `voice_agent_backend`, sign up again. An old `auth_token` in the browser produces `{"detail":"Invalid token"}` on Start when the JWT secret changed, and `Invalid credentials` on login when the user store was wiped.

Watch the backend while you click:

```bash
docker logs -f voice_agent_backend
```

You should see `POST /auth/signup` and `POST /auth/login` with status 200.

## 4. Room token

After login, in the browser console is not required. Start is the test. The backend log should show `POST /livekit/token` with status 200, not 401.

You can also mint a token by hand. Replace `TOKEN` with the `access_token` from login:

```bash
curl -sS -X POST http://localhost:8002/livekit/token \
  -H "Authorization: Bearer TOKEN" \
  -H "Content-Type: application/json"
```

A good body has `url` (`ws://localhost:7880`), `token`, and `room` starting with `voice-`.

## 5. Spoken turn

On the voice page press Start.

1. The browser asks for the microphone. Allow it.
2. The orb moves to Listening.
3. Say one short sentence, then pause.
4. "Your message" fills with the transcript.
5. The orb moves through Thinking to Speaking.
6. "Assistant says" shows the reply.
7. The speakers play that reply.

Then press Stop. The orb returns to Ready to talk. `docker logs voice_agent_livekit_agent` should show a job for that room and no `Missing session metadata`. `docker logs voice_agent_backend` should show `POST /agent/respond` with status 200.

If the room connects and nobody speaks back, the worker did not join or Sarvam rejected the audio. Check `SARVAM_API_KEY` on `livekit-agent` and the worker log for an HTTP error from Sarvam.

## 6. Tuner

Open http://localhost:3001. The form loads from `GET /tuning`.

```bash
curl -sS http://localhost:8002/tuning | python3 -c 'import json,sys; print(json.load(sys.stdin)["values"]["tts"]["speaker"])'
```

The default speaker is `ritu`.

Change Speaking pace, click **Save for the next call**, and repeat the curl. The saved number is in `agent-backend/data/voice_tuning.json`. Press Start again. The pace applies to that new call. A call that was already open does not change.

Restart the stack and curl `/tuning` again. The saved pace is still there. **Reset to the built-in defaults** writes the original values back.

## 7. What a failure usually means

| What you see | Where to look |
| --- | --- |
| Page does not load | `docker compose logs frontend` and port 3000 |
| Login cannot reach the server | Backend on 8002. The page on localhost always calls `http://localhost:8002` |
| `Invalid token` on Start | Log out, sign up, log in. The stored JWT does not match this backend |
| Start hangs on Connecting | `docker logs voice_agent_livekit`. Port 7880 must be free |
| Connected, no captions and no audio | `docker logs voice_agent_livekit_agent`. Worker name must be `voice` |
| Captions appear, no sound | Browser on another host, or UDP 7881 blocked. Media target is `127.0.0.1` |
| Text appears, speech errors | Sarvam TTS status in the worker log. Check speaker and model on the tuner |
| Reply is the fallback sentence | `POST /agent/respond` failed. Backend log and `SARVAM_API_KEY` on the backend |

The fallback sentence from the worker is `Sorry, I couldn't get an answer just now.` The backend's own fallback, when Sarvam chat fails but HTTP to the backend succeeded, is `I'm having trouble processing your request right now. Please try again.`

# Testing guide

Checks for the LiveKit voice path. Run them from `/home/justdial/Documents/projects_workspace/voice_agent_LiveKit` after `docker compose up --build`.

On this machine, open http://localhost:3000. From another computer, open `https://<LAN-IP>:8443` after the certificate steps below. A remote browser needs that HTTPS page so the microphone is allowed. The HTTPS page sends LiveKit signaling to `wss://<LAN-IP>:8443`.

## 1. Certificate for HTTPS

Nginx serves HTTPS on host port 8443 with the files in `nginx/ssl/`. Those files are a self-signed certificate for the LAN address in `LIVEKIT_NODE_IP`.

1. Put this machine's LAN address in `.env`. Use the address the other computer will type:

```bash
ip -4 route get 1.1.1.1 | awk '{print $7}'
```

Set the same value in `.env`:

```bash
LIVEKIT_NODE_IP=172.29.182.162
LIVEKIT_PUBLIC_HTTPS_PORT=8443
```

2. Generate the certificate. Run this from the project directory. `generate-ssl.sh` reads `LIVEKIT_NODE_IP`, and if that variable is unset it uses the first address from `hostname -I`.

```bash
cd nginx
LIVEKIT_NODE_IP=172.29.182.162 ./generate-ssl.sh
cd ..
```

This writes `nginx/ssl/cert.pem` and `nginx/ssl/key.pem`.

3. Confirm the certificate names that LAN address:

```bash
openssl x509 -in nginx/ssl/cert.pem -noout -subject -ext subjectAltName
```

`Subject Alternative Name` should include `IP Address:172.29.182.162`, plus `DNS:localhost` and `IP Address:127.0.0.1`.

4. Recreate nginx and LiveKit so they load the new certificate and the new `LIVEKIT_NODE_IP`:

```bash
docker compose up -d --force-recreate nginx livekit livekit-agent
```

5. Check that HTTPS answers. `-k` accepts the self-signed certificate:

```bash
curl -k -sS -o /dev/null -w 'https %{http_code}\n' https://172.29.182.162:8443/
```

Expect `https 200`.

6. On the other computer, open `https://172.29.182.162:8443`. Chrome shows **Your connection is not private** and `net::ERR_CERT_AUTHORITY_INVALID` because the certificate is self-signed. Click **Proceed to 172.29.182.162 (unsafe)**. The login page should load.

`http://172.29.182.162:8080` redirects to `https://172.29.182.162:8443`.

If the LAN address changes, update `LIVEKIT_NODE_IP`, generate the certificate again, and recreate `nginx`, `livekit`, and `livekit-agent`.

The other computer must be able to reach TCP 8443, TCP 7881, and UDP 7882. Nginx proxies the page, the HTTP API, and LiveKit signaling on 8443. Call audio uses 7881 and 7882 directly.

## 2. Containers

```bash
docker compose ps
```

Expect `voice_agent_frontend`, `voice_agent_backend`, `voice_agent_livekit`, `voice_agent_livekit_agent`, `voice_agent_tuning`, and `voice_agent_nginx` to be up. The frontend and backend health checks should become healthy. The LiveKit server image has no health check in Compose; confirm it by the port and the worker log below.

```bash
curl -sS http://localhost:8002/health
curl -sS -o /dev/null -w 'frontend %{http_code}\n' http://localhost:3000/
curl -sS -o /dev/null -w 'tuner %{http_code}\n' http://localhost:3001/
curl -k -sS -o /dev/null -w 'https %{http_code}\n' https://localhost:8443/
```

Health body is `{"status":"healthy","service":"agent-backend","version":"1.0.0"}`. The page, the tuner, and the HTTPS page return HTTP 200.

## 3. Worker registered

```bash
docker logs voice_agent_livekit_agent --tail 40
```

Look for `registered worker` and `"agent_name": "voice"`. If the log repeats connection failures, LiveKit is not reachable at `ws://livekit:7880` from the shared network, or `LIVEKIT_API_KEY` / `LIVEKIT_API_SECRET` do not match `LIVEKIT_KEYS` on the server.

```bash
docker logs voice_agent_livekit 2>&1 | awk '/nodeIP/'
```

The log should show `"nodeIP": "172.29.182.162"`, matching `LIVEKIT_NODE_IP`.

## 4. Sign up and log in

On http://localhost:3000, or on `https://<LAN-IP>:8443` after accepting the certificate:

1. Sign up with a new username, email, and password.
2. Log in with the same username and password.
3. The voice card replaces the login card.

On the HTTPS page, the browser calls the API on the same host and port, for example `https://172.29.182.162:8443/auth/login`.

Accounts are stored only in the backend process. After `docker compose up` recreates `voice_agent_backend`, sign up again. An old `auth_token` in the browser produces `{"detail":"Invalid token"}` on Start when the JWT secret changed, and `Invalid credentials` on login when the user store was wiped.

Watch the backend while you click:

```bash
docker logs -f voice_agent_backend
```

You should see `POST /auth/signup` and `POST /auth/login` with status 200. A successful login also logs `Step 1. Sign in, still on the device successfully completed`.

## 5. Room token

After login, the browser console is not required. Start is the test. The backend log should show `POST /livekit/token` with status 200, not 401, and `Step 2. Start creates the room successfully completed`.

You can also mint a token by hand. Replace `TOKEN` with the `access_token` from login:

```bash
curl -sS -X POST http://localhost:8002/livekit/token \
  -H "Authorization: Bearer TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"mode":"voice"}'
```

A good body has `url` (`ws://localhost:7880`), `token`, and `room` starting with `voice-`.

For the HTTPS page, send the request through nginx and keep the LAN host:

```bash
curl -k -sS -X POST https://172.29.182.162:8443/livekit/token \
  -H "Authorization: Bearer TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"mode":"voice"}'
```

That body should have `url` set to `wss://172.29.182.162:8443`.

## 6. Voice Bot turn

Leave Flow on **Voice Bot** and press Start.

1. The browser asks for the microphone. Allow it.
2. The orb moves to Listening.
3. Say one short sentence, then pause.
4. **Your message** fills with the transcript.
5. The orb moves through Thinking to Speaking.
6. **Assistant says** shows the reply.
7. The speakers play that reply.

Then press Stop. The orb returns to Ready to talk. `docker logs voice_agent_livekit_agent` should show a job for that room, `Step 3. The worker joins successfully completed`, `Step 4. User speech goes to Sarvam successfully completed`, and `Step 6. Speech comes back to the device successfully completed`. There should be no `Missing session metadata`. `docker logs voice_agent_backend` should show `POST /agent/respond` with status 200 and `Step 5. Reply text is written on the backend successfully completed`.

If the room connects and nobody speaks back, the worker did not join or Sarvam rejected the audio. Check `SARVAM_API_KEY` on `livekit-agent` and the worker log for an HTTP error from Sarvam.

## 7. Autosuggest turn

Choose **Autosuggest** and press Start. The Flow dropdown is locked while the call is connecting or listening.

1. Allow the microphone.
2. Say a search phrase, then pause.
3. **Your message** fills with the transcript.
4. **Search result** fills with the search JSON.
5. The speakers stay quiet.

`docker logs voice_agent_backend` should show `POST /agent/autosuggest` with status 200. Autosuggest does not write the Voice Bot step 5 or step 6 logs.

If the result is `Sorry, the search did not return a result.`, check `AI_SEARCH_API_KEY` and that this machine can reach `AI_SEARCH_URL`.

## 8. Tuner

Open http://localhost:3001. The form loads from `GET /tuning`. Voice Bot and Autosuggest are separate tabs.

```bash
curl -sS http://localhost:8002/tuning | python3 -c 'import json,sys; print(json.load(sys.stdin)["values"]["voice"]["tts"]["speaker"])'
```

The default speaker is `ritu`.

Change Speaking pace on the Voice Bot tab, click **Save for the next call**, and repeat the curl against `["values"]["voice"]["tts"]["pace"]`. The saved number is in `agent-backend/data/voice_tuning.json`. Press Start again. The pace applies to that new call. A call that was already open does not change.

On the Autosuggest tab, city, area, model, and timeout are the search fields. The API URL and key stay in `.env`.

Restart the stack and curl `/tuning` again. The saved values are still there. **Reset both flows to the built-in defaults** writes the original values back.

## 9. What a failure usually means

| What you see | Where to look |
| --- | --- |
| Page does not load | `docker compose logs frontend` and port 3000. For the other computer, `docker compose logs nginx` and port 8443 |
| Chrome says the connection is not private | The certificate is self-signed. Click **Proceed to \<LAN-IP\> (unsafe)**. If the name does not match, regenerate the certificate for the current `LIVEKIT_NODE_IP` |
| Login cannot reach the server | On localhost the page calls `http://localhost:8002`. On `https://<LAN-IP>:8443` it calls that same HTTPS host |
| `Invalid token` on Start | Log out, sign up, log in. The stored JWT does not match this backend |
| `could not establish signal connection` | The token `url` is still `ws://localhost:7880`, or port 8443 is blocked. An HTTPS page must receive `wss://<LAN-IP>:8443` |
| Start hangs on Connecting | `docker logs voice_agent_livekit`. Ports 7880, 7881, and 7882 must be free on this machine and reachable from the other computer |
| Connected, no captions and no audio | `docker logs voice_agent_livekit_agent`. Worker name must be `voice`. LiveKit `nodeIP` must be the LAN address |
| Captions appear, no sound | TCP 7881 or UDP 7882 is blocked, or `LIVEKIT_NODE_IP` is not the address the other computer can route to |
| Text appears, speech errors | Sarvam TTS status in the worker log. Check speaker and model on the tuner |
| Reply is the fallback sentence | `POST /agent/respond` failed. Backend log and `SARVAM_API_KEY` on the backend |
| Search result is the fallback sentence | `POST /agent/autosuggest` failed. Check `AI_SEARCH_API_KEY`, `AI_SEARCH_URL`, and the backend log |
| Sarvam returns 401 `invalid_subscription_key` | Root `.env` still has a placeholder key, or the worker was not recreated after the key changed |

The Voice Bot fallback sentence from the worker is `Sorry, I couldn't get an answer just now.` The backend's own fallback, when Sarvam chat fails but HTTP to the backend succeeded, is `I'm having trouble processing your request right now. Please try again.` The Autosuggest fallback from the worker is `Sorry, the search did not return a result.`

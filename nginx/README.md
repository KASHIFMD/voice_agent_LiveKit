# Nginx HTTPS reverse proxy

This directory holds the nginx configuration that serves the voice page over HTTPS and proxies LiveKit signaling.

## Overview

Compose publishes nginx on host ports `8080` (HTTP) and `8443` (HTTPS). Inside the container, nginx listens on `80` and `443`.

- HTTP `/health` is proxied to the backend for the container health check.
- Other HTTP requests redirect to `https://$host:8443`.
- HTTPS `/rtc` upgrades the LiveKit signaling WebSocket and proxies it to `livekit:7880`.
- HTTPS `/` serves the frontend.
- HTTPS `/auth/`, `/session/`, `/agent/`, `/livekit/`, and `/health` go to the backend.

Call audio does not pass through nginx. The browser sends media to LiveKit on TCP `7881` and UDP `7882`.

## SSL certificates

Self-signed certificates for development are stored in `nginx/ssl/`.

### Generating certificates

Run this from `nginx/`. The script reads `LIVEKIT_NODE_IP`. If that variable is unset, it uses the first address from `hostname -I`.

```bash
cd nginx
LIVEKIT_NODE_IP=172.29.182.162 ./generate-ssl.sh
```

This writes `ssl/cert.pem` and `ssl/key.pem`. The certificate names that LAN address, `localhost`, and `127.0.0.1`.

Chrome shows `ERR_CERT_AUTHORITY_INVALID` for this certificate. Click **Proceed to \<LAN-IP\> (unsafe)**.

If the LAN address changes, update `LIVEKIT_NODE_IP` in `.env`, generate the certificate again, and recreate `nginx`, `livekit`, and `livekit-agent`.

### Production certificates

For production, replace the self-signed files with certificates from a trusted CA and keep the paths in `nginx.conf`.

## Access URLs

After the services are up, with the current LAN address:

- HTTPS page: `https://172.29.182.162:8443`
- HTTP redirect: `http://172.29.182.162:8080`
- Local HTTPS: `https://localhost:8443`

The voice page on `http://localhost:3000` does not need nginx. A browser on another computer needs the HTTPS page so the microphone is allowed.

## Architecture

```
Browser (HTTPS :8443)
    ↓
Nginx (container 443)
    ├─→ Frontend (3000)
    ├─→ Backend API (8000)
    └─→ LiveKit signaling /rtc (7880)
```

## Troubleshooting

### Certificate errors

1. Click **Advanced**.
2. Click **Proceed to \<LAN-IP\> (unsafe)**.
3. If the name does not match, regenerate the certificate for the current `LIVEKIT_NODE_IP`.

### Signaling connection issues

```bash
docker compose logs nginx
```

On the HTTPS page the token URL is `wss://<host>:8443`. `livekit-client` then opens `/rtc`. A plain GET to `/rtc` without a WebSocket upgrade can return 404 from LiveKit. That is not a proxy failure.

### Port conflicts

Host `80` and `443` are often already used. Compose maps `8080` and `8443` instead. If those host ports are taken, change the mappings in `docker-compose.yml` and `LIVEKIT_PUBLIC_HTTPS_PORT`.

## Files

- `nginx.conf` — nginx configuration
- `Dockerfile` — nginx image
- `generate-ssl.sh` — self-signed certificate for `LIVEKIT_NODE_IP`
- `ssl/` — certificate files

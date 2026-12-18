# Nginx HTTPS Reverse Proxy Setup

This directory contains the nginx configuration for providing HTTPS access to the voice agent application.

## Overview

The nginx reverse proxy:
- Listens on ports 80 (HTTP) and 443 (HTTPS)
- Redirects all HTTP traffic to HTTPS
- Proxies requests to the frontend and the backend

## SSL Certificates

Self-signed SSL certificates are generated for development/testing. These are stored in `nginx/ssl/`.

### Generating Certificates

To regenerate SSL certificates:

```bash
cd nginx
./generate-ssl.sh
```

**Note:** Self-signed certificates will show a security warning in browsers. You'll need to accept the certificate to proceed.

### Production Certificates

For production, replace the self-signed certificates with proper SSL certificates:
- Use Let's Encrypt (free)
- Use certificates from a trusted CA
- Update the certificate paths in `nginx.conf`

## Access URLs

After starting the services:

- **HTTPS Frontend:** `https://172.29.186.35`
- **HTTP (redirects to HTTPS):** `http://172.29.186.35`

## Architecture

```
Browser (HTTPS)
    ↓
Nginx (Port 443)
    ├─→ Frontend (Port 3000)
    └─→ Backend API (Port 8000)
```

## Troubleshooting

### Certificate Errors

If you see certificate errors:
1. Click "Advanced" in your browser
2. Click "Proceed to 172.29.186.35 (unsafe)"
3. The certificate will be trusted for this session

### WebSocket Connection Issues

Check nginx logs:
```bash
docker-compose logs nginx
```

Verify WebSocket path is correct:
- Should be `wss://172.29.186.35/voice` when accessed via HTTPS

### Port Conflicts

If ports 80 or 443 are already in use:
1. Stop the conflicting service
2. Or modify `docker-compose.yml` to use different ports

## Files

- `nginx.conf` - Main nginx configuration
- `Dockerfile` - Docker image for nginx
- `generate-ssl.sh` - Script to generate self-signed certificates
- `ssl/` - Directory containing SSL certificates (gitignored)

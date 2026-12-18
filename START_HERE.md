# 🎯 START HERE

## ⏱️ 5-Minute Setup

### Step 1: Get API Key (2 min)
```bash
# Go to: https://sarvam.ai/
# Sign up → Create API key
# Copy it
```

### Step 2: Configure (1 min)
```bash
# Edit .env
nano .env

# Add:
SARVAM_API_KEY=your_api_key_here
LIVEKIT_API_KEY=devkey
LIVEKIT_API_SECRET=secret

# Save (Ctrl+O, Enter, Ctrl+X)
```

### Step 3: Run (2 min)
```bash
# Start all services
docker-compose up --build

# Wait until the frontend, backend, and LiveKit containers are up
# (takes a few minutes the first time)
```

### Step 4: Use (instant)
```
Open: http://localhost:3000

1. Click "Sign Up"
2. Enter: username, email, password (anything)
3. Click "Login"
4. Click "Start Listening"
5. Say something like "Hello"
6. AI responds
```

---

## 🤔 Already Stuck?

### Voice needs a Sarvam key

The LiveKit worker calls Sarvam for speech-to-text and text-to-speech. Set `SARVAM_API_KEY` in `.env` before `docker-compose up --build`. Login and the orb still work if you only want to check the page.

### Services Not Starting?
```bash
# Check what's wrong:
docker-compose logs

# Clean and restart:
docker-compose down
docker-compose up --build

# Check health:
curl http://localhost:8002/health
```

### Backend Not Responding?
```bash
# Check logs:
docker-compose logs backend

# Common issues:
# - SARVAM_API_KEY not set
# - JWT_SECRET missing
# - Port already in use
```

---

## ✅ How to Know It's Working

### All Services Started
```bash
$ docker ps
IMAGE                          NAMES
voice_agent_frontend           voice_agent_frontend
voice_agent_backend            voice_agent_backend
livekit/livekit-server         voice_agent_livekit
```

### Health Checks Passing
```bash
$ curl http://localhost:8002/health
{"status":"healthy","service":"agent-backend","version":"1.0.0"}
```

### Frontend Loading
```
✓ Open http://localhost:3000
✓ See login page
✓ Can click buttons
✓ Can type in forms
```

### Voice Working
```
✓ Login successful
✓ Can start listening
✓ Microphone permissions granted
✓ Say something
✓ See transcript appear
✓ AI responds with text
✓ Hear AI voice (if real Sarvam key)
```

---

## 📚 Next Steps

1. **Understand the architecture** → Read `Readme.md`
2. **See all the code** → Open `IMPLEMENTATION_SUMMARY.md`
3. **Command reference** → Use `QUICK_REFERENCE.md`
4. **Deploy to production** → See "Production Deployment" in `Readme.md`

---

## 🆘 Need Help?

1. **Microphone not working?**
   - Check browser permissions (click lock icon)
   - Try in Chrome instead of Safari
   - Use `USE_MOCK=True` to test UI only

2. **Voice room does not connect?**
   - The page uses the URL from `POST /livekit/token` (`ws://localhost:7880`)
   - Verify LiveKit is running: `docker ps`
   - Check browser console (F12)

3. **STT/TTS not working?**
   - Verify `SARVAM_API_KEY` is correct
   - Check service logs: `docker-compose logs livekit-agent`

4. **Login fails?**
   - Backend might not be ready
   - Wait 30 seconds and try again
   - Check logs: `docker-compose logs backend`

5. **Port conflicts?**
   - Port 3000, 8002, or 7880 in use?
   - Edit `docker-compose.yml` to use different ports
   - Or kill the process: `lsof -i :3000 | kill -9 PID`

---

## 🎯 Demo Conversation

Try saying these (if using real Sarvam API):

| User Says | AI Response |
|-----------|-------------|
| "Hello" | "Hi there! How can I help you?" |
| "What is AI?" | "AI is Artificial Intelligence..." |
| "Tell me a joke" | "Why did the AI go to school?..." |
| "What time is it?" | "I don't have access to the current time..." |

(Exact responses depend on LLM mood 😄)

---

## 🔧 Manual Service Start (No Docker)

### Prerequisites
```bash
# Python 3.11+
python --version

# Node.js 18+
node --version
```

### Backend
```bash
cd agent-backend
pip install -r requirements.txt
LIVEKIT_API_KEY=devkey LIVEKIT_API_SECRET=secret \
python -m uvicorn app.main:app --reload --port 8002
# Opens: http://localhost:8002
```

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

Start LiveKit itself with:

```bash
docker run --rm -p 7880:7880 -p 7881:7881 -p 7881:7881/udp \
  -e LIVEKIT_KEYS="devkey: secret" \
  livekit/livekit-server --dev --bind 0.0.0.0 --node-ip 127.0.0.1
```

### Frontend
```bash
cd frontend-ui
npm install
npm start
# Opens: http://localhost:3000
```

---

## 📊 What's Included

✅ **3 Production Services:**
- React web UI
- FastAPI backend with auth
- WebSocket voice runtime

✅ **Complete Integration:**
- Sarvam AI (STT, TTS, LLM)
- JWT authentication
- Session management
- Error handling

✅ **Dockerized:**
- docker-compose.yml
- All Dockerfiles included
- Network configured
- Health checks

✅ **Documentation:**
- This file (5-min start)
- README.md (full docs)
- IMPLEMENTATION_SUMMARY.md (technical details)
- QUICK_REFERENCE.md (cheat sheet)

---

## 🚀 Now Go Build!

The system is ready to use. Start talking to your voice assistant:

```bash
docker-compose up --build
# → http://localhost:3000
# → Click Start Listening
# → Say something
# → Magic happens! ✨
```

**Questions?** Check the docs or look at the code (it's well-commented).

**Want to modify?** Services are modular. See `IMPLEMENTATION_SUMMARY.md` for architecture.

**Ready to deploy?** See `Readme.md` "Deployment" section.

---

**Have fun! 🎉**

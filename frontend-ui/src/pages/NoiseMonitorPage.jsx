import React, { useEffect, useRef, useState } from "react";
import { Room, RoomEvent } from "livekit-client";
import authService from "../services/auth";
import "./NoiseMonitorPage.css";

const HISTORY = 480;

const IDLE_SCOPE = { mode: "off", locked: false };

const SCOPE_MODE_LABEL = {
  off: "Noise cancellation off",
  dfn3: "Noise cancellation: DFN3",
  voxlock: "Noise cancellation: VoxLock",
};

function scopeModeText({ mode, locked }) {
  if (mode !== "voxlock") return SCOPE_MODE_LABEL[mode];
  return locked
    ? `${SCOPE_MODE_LABEL.voxlock} (isolating the caller)`
    : `${SCOPE_MODE_LABEL.voxlock} (learning the voice, audio passes through)`;
}

function rms(samples) {
  if (!samples.length) return 0;
  let sum = 0;
  for (let i = 0; i < samples.length; i += 1) {
    const value = samples[i] / 32768;
    sum += value * value;
  }
  return Math.sqrt(sum / samples.length);
}

function appendHistory(history, samples) {
  const next = history.concat(samples);
  return next.length > HISTORY ? next.slice(next.length - HISTORY) : next;
}

function drawWaveform(canvas, samples, color) {
  if (!canvas) return;
  const width = canvas.clientWidth || 640;
  const height = canvas.clientHeight || 160;
  if (canvas.width !== width) canvas.width = width;
  if (canvas.height !== height) canvas.height = height;
  const ctx = canvas.getContext("2d");
  ctx.fillStyle = "#10131c";
  ctx.fillRect(0, 0, width, height);
  ctx.strokeStyle = "#2a3148";
  ctx.beginPath();
  ctx.moveTo(0, height / 2);
  ctx.lineTo(width, height / 2);
  ctx.stroke();
  if (!samples.length) return;
  ctx.strokeStyle = color;
  ctx.lineWidth = 1.5;
  ctx.beginPath();
  for (let i = 0; i < samples.length; i += 1) {
    const x = (i / Math.max(samples.length - 1, 1)) * width;
    const y = height / 2 - (samples[i] / 32768) * (height * 0.42);
    if (i === 0) ctx.moveTo(x, y);
    else ctx.lineTo(x, y);
  }
  ctx.stroke();
}

export default function NoiseMonitorPage() {
  const [status, setStatus] = useState("Waiting for a call");
  const [scopeMode, setScopeMode] = useState(IDLE_SCOPE);
  const [beforeLevel, setBeforeLevel] = useState(0);
  const [afterLevel, setAfterLevel] = useState(0);
  const [error, setError] = useState("");
  const beforeRef = useRef([]);
  const afterRef = useRef([]);
  const beforeCanvasRef = useRef(null);
  const afterCanvasRef = useRef(null);
  const roomRef = useRef(null);
  const lastPacketRef = useRef(0);
  const connectedAtRef = useRef(0);

  useEffect(() => {
    let stopped = false;
    let connecting = false;
    let pollTimer = null;
    let drawFrame = null;

    const draw = () => {
      drawWaveform(beforeCanvasRef.current, beforeRef.current, "#8eb4ff");
      drawWaveform(afterCanvasRef.current, afterRef.current, "#c084fc");
      drawFrame = requestAnimationFrame(draw);
    };
    drawFrame = requestAnimationFrame(draw);

    const disconnect = () => {
      const room = roomRef.current;
      roomRef.current = null;
      if (room) room.disconnect();
    };

    const connectMonitor = async () => {
      if (connecting || roomRef.current) return;
      const token = authService.getToken();
      if (!token) {
        setStatus("Sign in on the voice page first");
        return;
      }
      connecting = true;
      try {
        const response = await fetch(`${authService.backendUrl}/livekit/monitor-token`, {
          method: "POST",
          headers: {
            Authorization: `Bearer ${token}`,
            "Content-Type": "application/json",
          },
          body: JSON.stringify({}),
        });
        if (response.status === 404) {
          disconnect();
          lastPacketRef.current = 0;
          connectedAtRef.current = 0;
          beforeRef.current = [];
          afterRef.current = [];
          setBeforeLevel(0);
          setAfterLevel(0);
          setScopeMode(IDLE_SCOPE);
          setStatus("Waiting for a call");
          setError("");
          return;
        }
        if (!response.ok) {
          const detail = await response.text();
          throw new Error(detail || "Could not open the noise monitor");
        }
        const roomInfo = await response.json();
        if (stopped || roomRef.current) return;

        const room = new Room();
        roomRef.current = room;
        room.on(RoomEvent.DataReceived, (payload) => {
          try {
            const data = JSON.parse(new TextDecoder().decode(payload));
            if (data?.type !== "noise_scope") return;
            const before = Array.isArray(data.before) ? data.before : [];
            const after = Array.isArray(data.after) ? data.after : [];
            beforeRef.current = appendHistory(beforeRef.current, before);
            afterRef.current = appendHistory(afterRef.current, after);
            setBeforeLevel(rms(before));
            setAfterLevel(rms(after));
            lastPacketRef.current = Date.now();
            const mode = SCOPE_MODE_LABEL[data.mode] ? data.mode : data.enabled ? "dfn3" : "off";
            setScopeMode({ mode, locked: Boolean(data.voxlock_locked) });
            setStatus("Live");
          } catch (err) {
            console.error("Could not read the noise monitor signal", err);
          }
        });
        room.on(RoomEvent.Disconnected, () => {
          if (roomRef.current !== room) return;
          roomRef.current = null;
          lastPacketRef.current = 0;
          connectedAtRef.current = 0;
          beforeRef.current = [];
          afterRef.current = [];
          setBeforeLevel(0);
          setAfterLevel(0);
          setScopeMode(IDLE_SCOPE);
          setStatus("Waiting for a call");
        });
        await room.connect(roomInfo.url, roomInfo.token);
        if (stopped) {
          room.disconnect();
          return;
        }
        connectedAtRef.current = Date.now();
        lastPacketRef.current = 0;
        setError("");
        setStatus("Connected, waiting for microphone frames");
      } catch (err) {
        disconnect();
        setError(err.message || "Could not open the noise monitor");
      } finally {
        connecting = false;
      }
    };

    const poll = async () => {
      if (stopped) return;
      const now = Date.now();
      if (
        roomRef.current &&
        lastPacketRef.current &&
        now - lastPacketRef.current > 2500
      ) {
        disconnect();
        lastPacketRef.current = 0;
        connectedAtRef.current = 0;
        beforeRef.current = [];
        afterRef.current = [];
        setBeforeLevel(0);
        setAfterLevel(0);
        setScopeMode(IDLE_SCOPE);
        setStatus("Waiting for a call");
      } else if (
        roomRef.current &&
        !lastPacketRef.current &&
        connectedAtRef.current &&
        now - connectedAtRef.current > 8000
      ) {
        disconnect();
        connectedAtRef.current = 0;
        setScopeMode(IDLE_SCOPE);
        setStatus("Waiting for a call");
      }
      if (roomRef.current) {
        const token = authService.getToken();
        if (token) {
          try {
            const response = await fetch(`${authService.backendUrl}/livekit/monitor-token`, {
              method: "POST",
              headers: {
                Authorization: `Bearer ${token}`,
                "Content-Type": "application/json",
              },
              body: JSON.stringify({}),
            });
            if (response.status === 404) {
              disconnect();
              lastPacketRef.current = 0;
              connectedAtRef.current = 0;
              beforeRef.current = [];
              afterRef.current = [];
              setBeforeLevel(0);
              setAfterLevel(0);
              setScopeMode(IDLE_SCOPE);
              setStatus("Waiting for a call");
            }
          } catch (err) {
            console.error("Could not refresh the noise monitor", err);
          }
        }
      }
      if (!roomRef.current) {
        await connectMonitor();
      }
      pollTimer = setTimeout(poll, 1500);
    };
    poll();

    return () => {
      stopped = true;
      if (pollTimer) clearTimeout(pollTimer);
      if (drawFrame) cancelAnimationFrame(drawFrame);
      disconnect();
    };
  }, []);

  return (
    <div className="noise-monitor-page">
      <header className="noise-monitor-header">
        <div>
          <h1>Noise monitor</h1>
          <p>Live microphone signal before and after noise cancellation (DFN3 or VoxLock).</p>
        </div>
        <a href="/">Voice page</a>
      </header>

      <div className="noise-monitor-status">
        <span>{status}</span>
        <span>{scopeModeText(scopeMode)}</span>
      </div>

      {error && <div className="noise-monitor-error">{error}</div>}

      <section className="noise-scope">
        <div className="noise-scope-head">
          <h2>Before noise cancellation</h2>
          <span>{Math.round(beforeLevel * 100)}%</span>
        </div>
        <canvas ref={beforeCanvasRef} />
      </section>

      <section className="noise-scope">
        <div className="noise-scope-head">
          <h2>After noise cancellation</h2>
          <span>{Math.round(afterLevel * 100)}%</span>
        </div>
        <canvas ref={afterCanvasRef} />
      </section>
    </div>
  );
}

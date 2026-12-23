import React, { useState, useRef, useEffect } from "react";
import { Room, RoomEvent, Track } from "livekit-client";
import { VoiceOrb } from "react-ai-voice-visualizer";
import authService from "../services/auth";
import "./VoiceWidget.css";

const STATUS_LABEL = {
  idle: "Ready to talk",
  connecting: "Connecting",
  listening: "Listening",
  thinking: "Thinking",
  speaking: "Speaking",
};

const LEGACY_NOISE_CANCELLATION_KEY = "noise_cancellation";
const NOISE_MODE_KEY = "noise_cancellation_mode";
const BROWSER_AUDIO_KEY = "browser_audio_processing";
const VOICE_ROOM_KEY = "voice_room";

const NOISE_MODES = [
  { value: "off", label: "Off" },
  { value: "dfn3", label: "DFN3" },
  { value: "voxlock", label: "VoxLock" },
];

const BROWSER_AUDIO_OPTIONS = [
  { key: "echoCancellation", label: "Echo cancellation" },
  { key: "noiseSuppression", label: "Noise suppression" },
  { key: "autoGainControl", label: "Auto gain" },
];

const DEFAULT_BROWSER_AUDIO = {
  echoCancellation: true,
  noiseSuppression: true,
  autoGainControl: true,
};

function readNoiseMode() {
  const stored = localStorage.getItem(NOISE_MODE_KEY);
  if (NOISE_MODES.some((option) => option.value === stored)) return stored;
  const legacy = localStorage.getItem(LEGACY_NOISE_CANCELLATION_KEY);
  const migrated = legacy === "true" ? "dfn3" : "off";
  localStorage.setItem(NOISE_MODE_KEY, migrated);
  localStorage.removeItem(LEGACY_NOISE_CANCELLATION_KEY);
  return migrated;
}

function readBrowserAudio() {
  try {
    const stored = JSON.parse(localStorage.getItem(BROWSER_AUDIO_KEY) || "{}");
    const settings = { ...DEFAULT_BROWSER_AUDIO };
    BROWSER_AUDIO_OPTIONS.forEach(({ key }) => {
      if (typeof stored[key] === "boolean") settings[key] = stored[key];
    });
    return settings;
  } catch {
    return { ...DEFAULT_BROWSER_AUDIO };
  }
}

async function publishNoiseMode(room, mode) {
  if (!room?.localParticipant) return;
  const payload = new TextEncoder().encode(
    JSON.stringify({ type: "noise_cancellation", mode, enabled: mode !== "off" })
  );
  await room.localParticipant.publishData(payload, {
    reliable: true,
    topic: "noise_cancellation",
  });
}

async function applyBrowserAudio(room, settings) {
  const track = room?.localParticipant?.getTrackPublication(Track.Source.Microphone)?.track;
  if (!track) return;
  try {
    await track.applyConstraints(settings);
  } catch (err) {
    console.warn("Browser rejected the live audio change; restarting the microphone", err);
  }
  const current = track.mediaStreamTrack?.getSettings?.() || {};
  const mismatch = BROWSER_AUDIO_OPTIONS.some(
    ({ key }) => key in current && current[key] !== settings[key]
  );
  if (mismatch) {
    await track.restartTrack(settings);
  }
}

function segmentText(segments) {
  return segments
    .map((segment) => segment.text || "")
    .join(" ")
    .replace(/\s+/g, " ")
    .trim();
}

export default function VoiceWidget() {
  const [isListening, setIsListening] = useState(false);
  const [transcript, setTranscript] = useState("");
  const [response, setResponse] = useState("");
  const [error, setError] = useState("");
  const [isLoading, setIsLoading] = useState(false);
  const [isSpeaking, setIsSpeaking] = useState(false);
  const [isThinking, setIsThinking] = useState(false);
  const [volume, setVolume] = useState(0);
  const [mode, setMode] = useState("voice");
  const [noiseMode, setNoiseMode] = useState(readNoiseMode);
  const [browserAudio, setBrowserAudio] = useState(readBrowserAudio);
  const roomRef = useRef(null);
  const audioRef = useRef(null);
  const levelTimerRef = useRef(null);
  const noiseModeRef = useRef(noiseMode);
  noiseModeRef.current = noiseMode;
  const browserAudioRef = useRef(browserAudio);
  browserAudioRef.current = browserAudio;

  const notifyCallEnded = async (roomName) => {
    const token = authService.getToken();
    if (!token || !roomName) return;
    try {
      await fetch(`${authService.backendUrl}/livekit/end`, {
        method: "POST",
        headers: {
          Authorization: `Bearer ${token}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({ room: roomName }),
        keepalive: true,
      });
    } catch (err) {
      console.error("Could not end the voice room", err);
    }
  };

  const disconnectRoom = () => {
    if (levelTimerRef.current) {
      clearInterval(levelTimerRef.current);
      levelTimerRef.current = null;
    }
    const room = roomRef.current;
    roomRef.current = null;
    if (room) {
      room.disconnect();
    }
    if (audioRef.current) {
      audioRef.current.replaceChildren();
    }
    const roomName = localStorage.getItem(VOICE_ROOM_KEY);
    localStorage.removeItem(VOICE_ROOM_KEY);
    notifyCallEnded(roomName);
  };

  useEffect(() => {
    return () => {
      disconnectRoom();
    };
  }, []);

  const applyAgentState = (state) => {
    if (state === "speaking") {
      setIsSpeaking(true);
      setIsThinking(false);
    } else if (state === "thinking") {
      setIsSpeaking(false);
      setIsThinking(true);
    } else if (state === "listening" || state === "idle" || state === "initializing") {
      setIsSpeaking(false);
      setIsThinking(false);
    }
  };

  const orbState = !isListening
    ? isLoading
      ? "connecting"
      : "idle"
    : isSpeaking
      ? "speaking"
      : isThinking
        ? "thinking"
        : "listening";

  const startListening = async () => {
    try {
      setError("");
      setTranscript("");
      setResponse("");
      setIsSpeaking(false);
      setIsThinking(false);
      setVolume(0);
      setIsLoading(true);
      const previousRoom = localStorage.getItem(VOICE_ROOM_KEY);
      disconnectRoom();
      await notifyCallEnded(previousRoom);

      const token = authService.getToken();
      if (!token) {
        setError("Please sign in before starting the voice session.");
        setIsLoading(false);
        return;
      }

      const response = await fetch(`${authService.backendUrl}/livekit/token`, {
        method: "POST",
        headers: {
          Authorization: `Bearer ${token}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          mode,
          noise_cancellation: noiseModeRef.current !== "off",
          noise_cancellation_mode: noiseModeRef.current,
        }),
      });
      if (!response.ok) {
        const detail = await response.text();
        throw new Error(detail || "Could not start the voice room");
      }
      const roomInfo = await response.json();
      localStorage.setItem(VOICE_ROOM_KEY, roomInfo.room);

      const room = new Room();
      roomRef.current = room;

      room.on(RoomEvent.TrackSubscribed, (track) => {
        if (track.kind !== Track.Kind.Audio || !audioRef.current) return;
        const element = track.attach();
        element.autoplay = true;
        audioRef.current.appendChild(element);
      });

      room.on(RoomEvent.TrackUnsubscribed, (track) => {
        track.detach().forEach((element) => element.remove());
      });

      room.on(RoomEvent.DataReceived, (payload) => {
        try {
          const data = JSON.parse(new TextDecoder().decode(payload));
          if (data?.type === "autosuggest" && typeof data.text === "string" && data.text.trim()) {
            setResponse(data.text);
            setIsThinking(false);
          }
        } catch (err) {
          console.error("Could not read the search result", err);
        }
      });

      room.on(RoomEvent.TranscriptionReceived, (segments, participant) => {
        const text = segmentText(segments);
        if (!text) return;
        const isUser = participant?.identity === room.localParticipant.identity;
        const isFinal = segments.some((segment) => segment.final);
        if (isUser) {
          setTranscript(text);
          if (isFinal) setIsThinking(true);
        } else if (isFinal) {
          setResponse(text);
        } else {
          setResponse(text);
        }
      });

      const readAgent = (participant) => {
        applyAgentState(participant?.attributes?.["lk.agent.state"]);
      };
      room.on(RoomEvent.ParticipantAttributesChanged, (changed, participant) => {
        if (changed["lk.agent.state"]) readAgent(participant);
      });
      room.on(RoomEvent.ParticipantConnected, readAgent);

      room.on(RoomEvent.Disconnected, () => {
        if (roomRef.current !== room) return;
        setIsListening(false);
        setIsSpeaking(false);
        setIsThinking(false);
        setVolume(0);
        setIsLoading(false);
      });

      await room.connect(roomInfo.url, roomInfo.token);
      await publishNoiseMode(room, noiseModeRef.current);
      await room.localParticipant.setMicrophoneEnabled(true, { ...browserAudioRef.current });

      levelTimerRef.current = setInterval(() => {
        const level = room.localParticipant?.audioLevel || 0;
        setVolume(Math.max(0, Math.min(1, level)));
      }, 200);

      setIsListening(true);
      setIsLoading(false);
    } catch (err) {
      disconnectRoom();
      setError(err.message || "Could not connect");
      setIsListening(false);
      setIsLoading(false);
    }
  };

  const stopListening = () => {
    disconnectRoom();
    setIsListening(false);
    setIsSpeaking(false);
    setIsThinking(false);
    setVolume(0);
  };

  const onNoiseModeChange = async (nextMode) => {
    if (nextMode === noiseModeRef.current) return;
    setNoiseMode(nextMode);
    noiseModeRef.current = nextMode;
    localStorage.setItem(NOISE_MODE_KEY, nextMode);
    const room = roomRef.current;
    if (!room) return;
    try {
      await publishNoiseMode(room, nextMode);
    } catch (err) {
      console.error("Could not update the noise mode", err);
    }
  };

  const onBrowserAudioChange = async (key, enabled) => {
    const next = { ...browserAudioRef.current, [key]: enabled };
    setBrowserAudio(next);
    browserAudioRef.current = next;
    localStorage.setItem(BROWSER_AUDIO_KEY, JSON.stringify(next));
    const room = roomRef.current;
    if (!room) return;
    try {
      await applyBrowserAudio(room, next);
    } catch (err) {
      console.error("Could not update browser audio processing", err);
    }
  };

  return (
    <div className="voice-widget">
      <div className="widget-card">
        <div className="orb-wrap">
          <VoiceOrb
            state={orbState === "connecting" ? "idle" : orbState}
            volume={orbState === "listening" ? volume : 0}
            size={220}
            primaryColor="#7C9CFF"
            secondaryColor="#C084FC"
            glowIntensity={0.7}
          />
        </div>
        <p className={`orb-status ${orbState}`}>{STATUS_LABEL[orbState]}</p>

        <label className="mode-picker">
          Flow
          <select
            value={mode}
            onChange={(event) => setMode(event.target.value)}
            disabled={isListening || isLoading}
          >
            <option value="voice">Voice Bot</option>
            <option value="autosuggest">Autosuggest</option>
          </select>
        </label>

        <div className="noise-mode">
          <span className="noise-mode-label" id="noise-mode-label">
            Noise cancellation
          </span>
          <div className="noise-segments" role="radiogroup" aria-labelledby="noise-mode-label">
            {NOISE_MODES.map((option) => (
              <button
                key={option.value}
                type="button"
                role="radio"
                aria-checked={noiseMode === option.value}
                className={`noise-segment ${noiseMode === option.value ? "selected" : ""}`}
                onClick={() => onNoiseModeChange(option.value)}
              >
                {option.label}
              </button>
            ))}
          </div>
          {noiseMode === "voxlock" && (
            <p className="noise-hint">
              Audio passes through until VoxLock has heard 3 s of your speech, then other voices are removed.
            </p>
          )}
        </div>

        <div className="browser-audio">
          <span className="browser-audio-label">Browser audio</span>
          {BROWSER_AUDIO_OPTIONS.map(({ key, label }) => (
            <label key={key} className="noise-toggle">
              {label}
              <span className="noise-switch-wrap">
                <input
                  type="checkbox"
                  role="switch"
                  checked={browserAudio[key]}
                  onChange={(event) => onBrowserAudioChange(key, event.target.checked)}
                />
                <span className="noise-switch" aria-hidden="true" />
              </span>
            </label>
          ))}
        </div>

        {error && <div className="error-message">{error}</div>}

        <div className="transcript-box">
          <h3>Your message</h3>
          <p>{transcript || "Waiting for your voice..."}</p>
        </div>

        <div className="response-box">
          <h3>{mode === "autosuggest" ? "Search result" : "Assistant says"}</h3>
          <p>{response || "Waiting for response..."}</p>
        </div>

        <div ref={audioRef} hidden />

        <div className="button-group">
          <button
            className={`btn btn-primary ${isListening ? "active" : ""}`}
            onClick={isListening ? stopListening : startListening}
            disabled={isLoading}
          >
            {isLoading ? "Connecting..." : isListening ? "Stop" : "Start"}
          </button>
        </div>
      </div>
    </div>
  );
}

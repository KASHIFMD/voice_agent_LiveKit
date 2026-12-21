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
  const roomRef = useRef(null);
  const audioRef = useRef(null);
  const levelTimerRef = useRef(null);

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
      disconnectRoom();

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
        body: JSON.stringify({ mode }),
      });
      if (!response.ok) {
        const detail = await response.text();
        throw new Error(detail || "Could not start the voice room");
      }
      const roomInfo = await response.json();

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
      await room.localParticipant.setMicrophoneEnabled(true);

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

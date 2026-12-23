"""Noise handling for LiveKit microphone frames: off, DeepFilterNet3, or VoxLock caller isolation."""

from __future__ import annotations

import logging
import os
import queue
import threading
from typing import Any

import numpy as np
from livekit import rtc

logger = logging.getLogger("voice-agent")

MODES = ("off", "dfn3", "voxlock")

_model: Any = None
_model_failed = False
_model_lock = threading.Lock()

_vox: Any = None
_vox_failed = False
_vox_lock = threading.Lock()

VOX_RATE = 16000
# Isolated audio waiting to be played out. Anything older is dropped so the delay stays bounded.
VOX_MAX_PENDING_S = 0.25
# Microphone chunks waiting for VoxLock once it has locked; older ones are dropped.
VOX_MAX_QUEUED = 4


def normalize_mode(value: Any, legacy_enabled: Any = None) -> str:
    """Map a requested mode to off/dfn3/voxlock. An old boolean flag maps to dfn3."""
    text = str(value or "").strip().lower()
    if text in MODES:
        return text
    if legacy_enabled is not None and bool(legacy_enabled):
        return "dfn3"
    return "off"


def load_model() -> Any:
    """Load one shared DeepFilterNet3 ONNX session. A failure returns None."""
    global _model, _model_failed
    with _model_lock:
        if _model is not None:
            return _model
        if _model_failed:
            return None
        try:
            from deepfilter_stream import DeepFilterModel

            _model = DeepFilterModel(intra_op_num_threads=1)
            logger.info("DeepFilterNet3 model loaded")
            return _model
        except Exception:
            _model_failed = True
            logger.exception("DeepFilterNet3 model failed to load; audio will pass through")
            return None


def load_voxlock() -> Any:
    """Load one shared VoxLock model. A failure returns None."""
    global _vox, _vox_failed
    with _vox_lock:
        if _vox is not None:
            return _vox
        if _vox_failed:
            return None
        try:
            import voxlock

            threads = max(int(os.environ.get("VOXLOCK_THREADS", "2")), 1)
            _vox = voxlock.VoxLock(threads=threads)
            logger.info("VoxLock model loaded with %d threads", threads)
            return _vox
        except Exception:
            _vox_failed = True
            logger.exception("VoxLock model failed to load; audio will pass through")
            return None


def prewarm_deepfilter(proc: Any) -> None:
    proc.userdata["df_model"] = load_model()
    proc.userdata["vox_model"] = load_voxlock()


def _mono_samples(frame: rtc.AudioFrame) -> np.ndarray:
    samples = np.frombuffer(frame.data, dtype=np.int16).copy()
    channels = max(int(frame.num_channels), 1)
    if channels > 1:
        samples = samples.reshape(-1, channels).mean(axis=1).astype(np.int16)
    return samples


def _to_frame(out: np.ndarray, frame: rtc.AudioFrame) -> rtc.AudioFrame:
    pcm = np.clip(np.rint(out * 32768.0), -32768, 32767).astype(np.int16)
    channels = max(int(frame.num_channels), 1)
    if channels > 1:
        pcm = np.repeat(pcm, channels)
    return rtc.AudioFrame(
        data=pcm.tobytes(),
        sample_rate=frame.sample_rate,
        num_channels=frame.num_channels,
        samples_per_channel=frame.samples_per_channel,
    )


def scope_points(samples: np.ndarray, points: int = 160) -> list[int]:
    """Keep waveform peaks so a short packet still draws a live signal."""
    if samples.size == 0:
        return []
    if samples.size <= points:
        return samples.astype(int).tolist()
    edges = np.linspace(0, samples.size, points + 1, dtype=int)
    peaks: list[int] = []
    for index in range(points):
        chunk = samples[edges[index] : edges[index + 1]]
        if chunk.size == 0:
            peaks.append(0)
            continue
        peaks.append(int(chunk[int(np.argmax(np.abs(chunk)))]))
    return peaks


class _VoxLockRunner:
    """One call's VoxLock live stream on its own thread.

    When VoxLock locks onto the caller it first replays the call so far through the model, which takes seconds.
    Running it here keeps LiveKit's audio callback from stalling; frames pass through until isolated audio is ready.
    """

    def __init__(self, model: Any, sample_rate: int) -> None:
        import soxr

        self.sample_rate = sample_rate
        self._stream = model.live()
        self._down = soxr.ResampleStream(sample_rate, VOX_RATE, 1, dtype="float32")
        self._up = None
        self._soxr = soxr
        self._queue: queue.Queue = queue.Queue()
        self._lock = threading.Lock()
        self._pending = np.zeros(0, dtype=np.float32)
        self._locked = False
        self._failed = False
        self._max_pending = int(sample_rate * VOX_MAX_PENDING_S)
        self._thread = threading.Thread(target=self._run, name="voxlock", daemon=True)
        self._thread.start()

    @property
    def locked(self) -> bool:
        return self._locked

    @property
    def failed(self) -> bool:
        return self._failed

    def feed(self, floats: np.ndarray) -> None:
        if not self._failed:
            self._queue.put(floats)

    def take(self, count: int) -> np.ndarray | None:
        with self._lock:
            if not self._locked or self._pending.size < count:
                return None
            out = self._pending[:count]
            self._pending = self._pending[count:]
            return out

    def close(self) -> None:
        self._queue.put(None)

    def _run(self) -> None:
        while True:
            chunk = self._queue.get()
            if chunk is None:
                return
            if self._stream.locked and self._queue.qsize() > VOX_MAX_QUEUED:
                # VoxLock runs at about real time, so a backlog never drains by itself.
                while self._queue.qsize() > VOX_MAX_QUEUED:
                    chunk = self._queue.get()
                    if chunk is None:
                        return
                with self._lock:
                    self._pending = np.zeros(0, dtype=np.float32)
            try:
                down = self._down.resample_chunk(chunk)
                isolated = self._stream.push(down)
                if not self._stream.locked:
                    continue
                if self._up is None:
                    self._up = self._soxr.ResampleStream(VOX_RATE, self.sample_rate, 1, dtype="float32")
                    logger.info("VoxLock locked onto the caller")
                up = self._up.resample_chunk(np.asarray(isolated, dtype=np.float32))
                with self._lock:
                    self._pending = np.concatenate([self._pending, up])
                    if self._pending.size > self._max_pending:
                        self._pending = self._pending[-self._max_pending :]
                    self._locked = True
            except Exception:
                logger.exception("VoxLock stream failed; passing the original audio through")
                self._failed = True
                with self._lock:
                    self._locked = False
                    self._pending = np.zeros(0, dtype=np.float32)
                return


class DeepFilterProcessor(rtc.FrameProcessor[rtc.AudioFrame]):
    """Process one call's microphone frames in the chosen mode. Failures pass the original audio through."""

    def __init__(
        self,
        model: Any = None,
        vox_model: Any = None,
        mode: str = "off",
    ) -> None:
        self._model = model if model is not None else load_model()
        self._vox_model = vox_model
        self._mode = "off"
        self._stream = None
        self._pending = np.zeros(0, dtype=np.float32)
        self._vox: _VoxLockRunner | None = None
        self._scope_lock = threading.Lock()
        self._scope_before: list[np.ndarray] = []
        self._scope_after: list[np.ndarray] = []
        self.mode = mode

    @property
    def enabled(self) -> bool:
        # LiveKit skips _process when this is false. Keep it on so the monitor
        # still receives the before/after frames while noise handling is off.
        return True

    @enabled.setter
    def enabled(self, value: bool) -> None:
        return

    @property
    def mode(self) -> str:
        return self._mode

    @mode.setter
    def mode(self, value: str) -> None:
        wanted = normalize_mode(value)
        if wanted == "dfn3" and self._model is None:
            wanted = "off"
        if wanted == "voxlock" and self._vox_model is None:
            self._vox_model = load_voxlock()
            if self._vox_model is None:
                wanted = "off"
        if wanted == self._mode:
            return
        self._reset_dfn3()
        self._close_vox()
        self._mode = wanted
        if wanted == "dfn3":
            self._open_dfn3()

    @property
    def vox_locked(self) -> bool:
        return self._vox is not None and self._vox.locked

    def _open_dfn3(self) -> None:
        try:
            self._stream = self._model.new_stream()
        except Exception:
            logger.exception("DeepFilterNet3 stream failed to start; audio will pass through")
            self._stream = None
            self._mode = "off"

    def _reset_dfn3(self) -> None:
        self._pending = np.zeros(0, dtype=np.float32)
        stream = self._stream
        self._stream = None
        if stream is None:
            return
        try:
            stream.reset()
        except Exception:
            logger.exception("DeepFilterNet3 stream reset failed")

    def _close_vox(self) -> None:
        runner = self._vox
        self._vox = None
        if runner is not None:
            runner.close()

    def _record_scope(self, before: np.ndarray, after: np.ndarray) -> None:
        with self._scope_lock:
            self._scope_before.append(before)
            self._scope_after.append(after)
            # Keep about one second if the publisher falls behind.
            while len(self._scope_before) > 24:
                self._scope_before.pop(0)
                self._scope_after.pop(0)

    def drain_scope(self) -> tuple[np.ndarray, np.ndarray, str] | None:
        with self._scope_lock:
            if not self._scope_before:
                return None
            before = np.concatenate(self._scope_before)
            after = np.concatenate(self._scope_after)
            self._scope_before.clear()
            self._scope_after.clear()
        return before, after, self._mode

    def _process(self, frame: rtc.AudioFrame) -> rtc.AudioFrame:
        before = _mono_samples(frame)
        mode = self._mode
        try:
            if mode == "dfn3" and self._stream is not None:
                enhanced = self._enhance_dfn3(frame, before)
            elif mode == "voxlock":
                enhanced = self._isolate_vox(frame, before)
            else:
                enhanced = None
        except Exception:
            logger.exception("Noise processing failed; passing the original audio through")
            enhanced = None
        if enhanced is None:
            self._record_scope(before, before)
            return frame
        self._record_scope(before, _mono_samples(enhanced))
        return enhanced

    def _enhance_dfn3(self, frame: rtc.AudioFrame, samples: np.ndarray) -> rtc.AudioFrame | None:
        floats = samples.astype(np.float32) / 32768.0
        enhanced = self._stream.process(floats, sr=frame.sample_rate)
        if enhanced is None:
            enhanced = np.zeros(0, dtype=np.float32)
        enhanced = np.asarray(enhanced, dtype=np.float32).reshape(-1)
        self._pending = np.concatenate([self._pending, enhanced])
        needed = int(frame.samples_per_channel)
        if self._pending.size < needed:
            return None
        out = self._pending[:needed]
        self._pending = self._pending[needed:]
        return _to_frame(out, frame)

    def _isolate_vox(self, frame: rtc.AudioFrame, samples: np.ndarray) -> rtc.AudioFrame | None:
        runner = self._vox
        if runner is None or runner.sample_rate != frame.sample_rate:
            self._close_vox()
            runner = _VoxLockRunner(self._vox_model, frame.sample_rate)
            self._vox = runner
        if runner.failed:
            return None
        runner.feed(samples.astype(np.float32) / 32768.0)
        out = runner.take(int(frame.samples_per_channel))
        if out is None:
            return None
        return _to_frame(out, frame)

    def _close(self) -> None:
        self._reset_dfn3()
        self._close_vox()
        self._mode = "off"

"""Interruptible, server-side playback for one Studio simulation."""

from collections import OrderedDict
from contextlib import contextmanager
from hashlib import sha256
import http.client
import json
import os
import re
import subprocess
import sys
from tempfile import NamedTemporaryFile, TemporaryFile
from threading import Condition, Event, Lock, Thread
from time import monotonic
from urllib.parse import quote
from urllib.request import Request, urlopen
from uuid import uuid4

from virtualhuman.voice import MacOSVoice


PROVIDERS = ("macos", "elevenlabs")
SPEEDS = (1, 1.25, 1.5)
TTS_MODEL = "eleven_flash_v2_5"
TTS_TIMEOUT = 6
MAX_AUDIO = 2 * 1024 * 1024
TURN_PAUSE = 0.5
AUDIO_PLAYER = "/usr/bin/afplay"
_AUDIO_CACHE = OrderedDict()
_CACHE_LOCK = Lock()
_RUNS = {}
_RUNS_LOCK = Lock()
_SPEAKER_LOCK = Lock()


def _elevenlabs_audio(key, voice_id, utterance, canceled):
    body = json.dumps({"model_id": TTS_MODEL, "text": utterance}).encode()
    cache_key = sha256(voice_id.encode() + b"\x00" + body).digest()
    with _CACHE_LOCK:
        if cache_key in _AUDIO_CACHE:
            _AUDIO_CACHE.move_to_end(cache_key)
            return _AUDIO_CACHE[cache_key]
    request = Request(
        f"https://api.elevenlabs.io/v1/text-to-speech/{quote(voice_id, safe='')}?output_format=mp3_44100_128",
        data=body, headers={"xi-api-key": key, "Content-Type": "application/json", "Accept": "audio/mpeg"},
    )
    deadline = monotonic() + TTS_TIMEOUT
    if canceled.is_set():
        return None
    audio = bytearray()
    with urlopen(request, timeout=TTS_TIMEOUT) as response:
        while not canceled.is_set():
            if monotonic() >= deadline:
                raise TimeoutError("Speech download timed out")
            chunk = response.read1(65536)
            if not chunk:
                break
            audio.extend(chunk)
            if len(audio) > MAX_AUDIO:
                raise ValueError("Speech download exceeded the size limit")
    if canceled.is_set():
        return None
    if not audio:
        raise ValueError("Empty speech response")
    data = bytes(audio)
    with _CACHE_LOCK:
        _AUDIO_CACHE[cache_key] = data
        _AUDIO_CACHE.move_to_end(cache_key)
        if len(_AUDIO_CACHE) > 24:
            _AUDIO_CACHE.popitem(last=False)
    return data


class Playback:
    """Control speech without passing anything except utterances to synthesis."""

    def __init__(self, provider, speed):
        if provider not in PROVIDERS:
            raise ValueError("voice_provider must be macos or elevenlabs")
        if isinstance(speed, bool) or speed not in SPEEDS:
            raise ValueError("voice_speed must be 1, 1.25 or 1.5")
        self.provider = provider
        self.speed = speed
        self.paused = False
        self.disabled = False
        self.notice = ""
        self._condition = Condition()
        self._turn = None
        self._process = None
        self._macos = None
        self._key = os.environ.get("ELEVENLABS_API_KEY")
        self._voice_ids = {role: os.environ.get(f"ELEVENLABS_{role.upper()}_VOICE_ID")
                           for role in ("agent", "patient")}
        if provider == "elevenlabs":
            if not self._key or not all(self._voice_ids.values()):
                self._fallback("ElevenLabs needs an API key and both voice IDs.")
            elif sys.platform != "darwin" or not os.access(AUDIO_PLAYER, os.X_OK):
                self._fallback("The macOS audio player is unavailable.")

    def _fallback(self, reason):
        with self._condition:
            self.provider = "macos"
            self.notice = f"{reason} Falling back to macOS."

    def status(self):
        with self._condition:
            return {"provider": self.provider, "speed": self.speed, "paused": self.paused,
                    "disabled": self.disabled, "active": self._turn is not None,
                    "notice": self.notice}

    def control(self, action, speed=None):
        with self._condition:
            if action in ("pause", "resume"):
                self.paused = action == "pause" and not self.disabled
            elif action in ("skip_turn", "skip_remaining"):
                if action == "skip_remaining":
                    self.disabled = True
                    self.paused = False
                if self._turn is not None:
                    self._turn.set()
                if self._process is not None:
                    try:
                        self._process.kill()
                    except ProcessLookupError:
                        pass
            elif action == "speed" and not isinstance(speed, bool) and speed in SPEEDS:
                self.speed = speed
            else:
                raise ValueError("Unknown playback action or unsupported speed")
            self._condition.notify_all()
            return self.status()

    def _play(self, command, canceled, stdin=None):
        with self._condition:
            self._condition.wait_for(lambda: not self.paused or canceled.is_set())
            if canceled.is_set():
                return
            process = subprocess.Popen(
                command, stdin=stdin, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            self._process = process
        try:
            if process.wait(timeout=120) != 0 and not canceled.is_set():
                raise OSError("Speech player failed")
        finally:
            with self._condition:
                self._process = None
            if process.poll() is None:
                try:
                    process.kill()
                except ProcessLookupError:
                    pass
                process.wait()

    def _download(self, role, utterance, canceled):
        result = []
        done = Event()

        def fetch_audio():
            try:
                result.append(_elevenlabs_audio(self._key, self._voice_ids[role], utterance, canceled))
            except (OSError, http.client.HTTPException, ValueError):
                result.append(None)
            finally:
                done.set()

        # Cancellation lets the simulation advance even if a request already on the wire is still unwinding.
        Thread(target=fetch_audio, daemon=True).start()
        deadline = monotonic() + TTS_TIMEOUT
        while not done.wait(0.04):
            if canceled.is_set():
                return None
            if monotonic() >= deadline:
                break
        return result[0] if result else None

    def _play_elevenlabs(self, role, utterance, canceled):
        audio = self._download(role, utterance, canceled)
        if canceled.is_set():
            return
        if audio is None:
            raise OSError("ElevenLabs speech request failed or timed out")
        with NamedTemporaryFile(suffix=".mp3") as clip:
            clip.write(audio)
            clip.flush()
            self._play([AUDIO_PLAYER, "-r", str(self.status()["speed"]), clip.name], canceled)

    def _play_macos(self, role, utterance, canceled):
        if self._macos is None:
            self._macos = MacOSVoice(patient_voice="Zoe (Premium)", agent_voice="Daniel")
        command = self._macos.command(role, self.status()["speed"])
        if command is None:
            raise OSError("macOS speech is unavailable")
        with TemporaryFile() as text:
            text.write(utterance.encode("utf-8"))
            text.seek(0)
            self._play(command, canceled, stdin=text)

    def speak(self, role, utterance):
        if not utterance.strip():
            return
        canceled = Event()
        with self._condition:
            if self.disabled:
                return
            self._turn = canceled
            self._condition.wait_for(lambda: not self.paused or canceled.is_set())
        try:
            if canceled.is_set():
                return
            if self.provider == "elevenlabs":
                try:
                    self._play_elevenlabs(role, utterance, canceled)
                except (OSError, subprocess.SubprocessError):
                    if not canceled.is_set():
                        self._fallback("ElevenLabs speech failed or timed out.")
            if self.provider == "macos" and not canceled.is_set():
                try:
                    self._play_macos(role, utterance, canceled)
                except (OSError, subprocess.SubprocessError):
                    with self._condition:
                        if not canceled.is_set():
                            self.disabled = True
                            self.notice = (self.notice + " macOS speech is unavailable. Continuing silently.").strip()
                    return
            canceled.wait(TURN_PAUSE)
        finally:
            with self._condition:
                self._turn = None


@contextmanager
def voice_run(run_id, provider, speed):
    if run_id is not None and (not isinstance(run_id, str) or not re.fullmatch(r"[a-zA-Z0-9-]{1,64}", run_id)):
        raise ValueError("Invalid voice_run_id")
    playback = Playback(provider, speed)
    run_id = run_id or uuid4().hex
    with _RUNS_LOCK:
        if run_id in _RUNS:
            raise ValueError("Voice run is already active")
        _RUNS[run_id] = playback
    acquired = False
    try:
        while not playback.status()["disabled"] and not acquired:
            acquired = _SPEAKER_LOCK.acquire(timeout=0.1)
        yield playback
    finally:
        playback.control("skip_remaining")
        if acquired:
            _SPEAKER_LOCK.release()
        with _RUNS_LOCK:
            del _RUNS[run_id]


def active_playback(run_id):
    with _RUNS_LOCK:
        return _RUNS.get(run_id)


def stop_all_playback():
    with _RUNS_LOCK:
        runs = list(_RUNS.values())
    for playback in runs:
        playback.control("skip_remaining")

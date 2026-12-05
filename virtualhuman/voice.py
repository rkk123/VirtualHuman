"""Synchronous local playback for transcript utterances."""

import re
import subprocess
import sys
from time import sleep


SAY = "/usr/bin/say"


def _warn(message):
    print(f"Warning: {message}", file=sys.stderr, flush=True)


def installed_voices():
    """Return the macOS voice listing, or None if discovery fails."""
    if sys.platform != "darwin":
        _warn("macOS speech synthesis is unavailable on this platform.")
        return None
    try:
        result = subprocess.run(
            [SAY, "-v", "?"], shell=False, check=True, capture_output=True,
            text=True, encoding="utf-8", timeout=10,
        )
    except (OSError, subprocess.SubprocessError, UnicodeError):
        _warn("Could not list macOS voices. Check that the say command is available.")
        return None
    return result.stdout


class MacOSVoice:
    """Speak one utterance at a time and disable playback on synthesis failure."""

    def __init__(
        self, *, patient_voice="default", agent_voice="Alex",
        patient_rate=155, agent_rate=175, turn_pause=0.5,
    ):
        listing = installed_voices()
        self._enabled = listing is not None
        self._pause = turn_pause
        self._settings = {}
        if not self._enabled:
            return

        # Each row ends with a locale column and a sample preceded by '#'.
        voices = set(re.findall(r"^(.+?)\s+\S+\s+#", listing, re.MULTILINE))
        for role, voice, rate in (
            ("patient", patient_voice, patient_rate),
            ("agent", agent_voice, agent_rate),
        ):
            args = [SAY, "-r", str(rate), "-f", "-"]
            if voice.casefold() != "default":
                if voice in voices:
                    args.extend(["-v", voice])
                else:
                    _warn(f"{role.title()} voice {voice!r} is unavailable. Using the system default.")
            self._settings[role] = args

    def command(self, role, speed=1):
        """Use the validated voice settings with either synchronous or interruptible playback."""
        if not self._enabled:
            return None
        args = self._settings[role].copy()
        args[2] = str(round(int(args[2]) * speed))
        return args

    def speak(self, role, utterance):
        args = self.command(role)
        if args is None:
            return
        try:
            subprocess.run(
                args, input=utterance, shell=False, check=True,
                text=True, encoding="utf-8", capture_output=True,
            )
        except (OSError, subprocess.SubprocessError, UnicodeError):
            self._enabled = False
            _warn("macOS speech playback failed. Continuing in text mode.")
            return
        if self._pause:
            sleep(self._pause)

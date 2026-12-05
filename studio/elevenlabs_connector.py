"""ElevenLabs agent as a target for Krishna's simulation loop (virtualhuman.simulator).

Implements the TargetAgent contract from virtualhuman/connectors.py:
start() -> first agent message, send_message(text) -> next agent message, close().

The conversation runs in text-only chat mode over the ElevenLabs Agents WebSocket,
so no audio is generated. It still uses the agent's LLM and counts toward your
ElevenLabs usage. The API key is read from ELEVENLABS_API_KEY and never logged.

Text-only needs either `conversation.text_only: true` on the agent, or conversation
overrides enabled in the agent's Security tab (this connector sends the override).
Needs the `websockets` package (pip install websockets); mock runs don't.
"""

import json
import os
import time
import urllib.parse
import urllib.request

API = "https://api.elevenlabs.io/v1/convai"
WSS = "wss://api.elevenlabs.io/v1/convai/conversation"


class ElevenLabsConnector:
    def __init__(self, agent_id, *, api_key=None, reply_timeout=30.0, quiet=1.2, connect=None):
        self.agent_id = agent_id
        self._key = api_key if api_key is not None else os.environ.get("ELEVENLABS_API_KEY")
        self.reply_timeout = reply_timeout
        self.quiet = quiet  # seconds of silence that end one agent turn
        self._connect = connect  # injectable for tests
        self._ws = None
        self.conversation_id = None

    # --- connection -------------------------------------------------------
    def _url(self):
        if not self._key:
            return f"{WSS}?agent_id={urllib.parse.quote(self.agent_id)}"
        req = urllib.request.Request(
            f"{API}/conversation/get-signed-url?agent_id={urllib.parse.quote(self.agent_id)}",
            headers={"xi-api-key": self._key},
        )
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.load(r)["signed_url"]

    def _open(self):
        connect = self._connect
        if connect is None:
            from websockets.sync.client import connect  # optional dependency
        self._ws = connect(self._url())
        self._send({
            "type": "conversation_initiation_client_data",
            "conversation_config_override": {"conversation": {"text_only": True}},
        })

    def _send(self, obj):
        self._ws.send(json.dumps(obj))

    def _recv(self, timeout):
        try:
            raw = self._ws.recv(timeout=timeout)
        except TimeoutError:
            return None
        return json.loads(raw)

    def _agent_turn(self):
        """Collect agent_response events until the agent goes quiet."""
        parts, deadline = [], time.monotonic() + self.reply_timeout
        while True:
            wait = self.quiet if parts else max(0.1, deadline - time.monotonic())
            ev = self._recv(wait)
            if ev is None:
                if parts or time.monotonic() >= deadline:
                    break
                continue
            t = ev.get("type")
            if t == "ping":
                self._send({"type": "pong", "event_id": ev.get("ping_event", {}).get("event_id")})
            elif t == "conversation_initiation_metadata":
                self.conversation_id = ev.get("conversation_initiation_metadata_event", {}).get("conversation_id")
            elif t == "agent_response":
                text = ev.get("agent_response_event", {}).get("agent_response", "")
                if text:
                    parts.append(text.strip())
            elif t == "agent_response_correction":
                fixed = ev.get("agent_response_correction_event", {}).get("corrected_agent_response")
                if fixed and parts:
                    parts[-1] = fixed.strip()
        if not parts:
            raise RuntimeError("The ElevenLabs agent did not reply in time.")
        return " ".join(parts)

    # --- TargetAgent contract ----------------------------------------------
    def start(self):
        if self._ws is not None:
            raise RuntimeError("The ElevenLabs connection is already open.")
        self._open()
        return self._agent_turn()

    def send_message(self, message):
        if self._ws is None:
            raise RuntimeError("The ElevenLabs connection is closed.")
        self._send({"type": "user_message", "text": message})
        return self._agent_turn()

    def close(self):
        if self._ws is not None:
            try:
                self._ws.close()
            finally:
                self._ws = None

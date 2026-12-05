"""Target-agent boundary. Each connector instance represents one run."""

from typing import Protocol

from .agent import ScriptedAgent


class TargetAgent(Protocol):
    def start(self) -> str:
        """Open the conversation and return the agent's initial outreach."""

    def send_message(self, message: str) -> str:
        """Send a patient utterance and return the next agent message."""

    def close(self) -> None:
        """Release resources, including after a partially successful start."""


class MockConnector:
    def __init__(self, agent_name):
        self.agent_name = agent_name
        self._agent = None

    def start(self):
        if self._agent is not None:
            raise RuntimeError("The mock connection is already open.")
        self._agent = ScriptedAgent(self.agent_name)
        return self._agent.next_message()

    def send_message(self, message):
        if self._agent is None:
            raise RuntimeError("The mock connection is closed.")
        return self._agent.next_message(message)

    def close(self):
        self._agent = None

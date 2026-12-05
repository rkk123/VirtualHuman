"""patient_simulator: one simulated patient reply per call.

Public interface (stable):

    from patient_simulator import start_patient_session, patient_reply

    session_id = start_patient_session(patient_id="synthetic-dm-001", scenario_id="wrong_person_reading", seed=42)
    result = patient_reply(session_id=session_id, agent_message="Do you have a reading to share?")
    # {"utterance": str, "ended": bool, "debug": {...}}   (JSON-serializable)

Only `utterance` may be sent to the healthcare agent. `debug` is private to the
simulator and evaluator.
"""
from __future__ import annotations

from typing import Any

from patient_simulator import session as _session
from patient_simulator.backstory import load_backstory
from patient_simulator.config import configure, get_config, reset_config
from patient_simulator.registry import UnknownPatientError, all_patients
from patient_simulator.scenarios import (REGISTRY as _SCENARIOS, IncompatibleScenarioError, UnknownScenarioError,
                                         get_scenario)
from patient_simulator.session import SessionEndedError, UnknownSessionError

__all__ = [
    "start_patient_session", "patient_reply", "end_patient_session", "cleanup_sessions",
    "list_patients", "list_scenarios", "compatible_scenarios", "get_transcript", "configure", "get_config",
    "list_demo_cases", "get_agent_briefing",
    "UnknownPatientError", "UnknownScenarioError", "UnknownSessionError", "IncompatibleScenarioError",
    "SessionEndedError",
]


def start_patient_session(patient_id: str, scenario_id: str = "normal", seed: int = 0) -> str:
    """Create an isolated in-memory session and return its id.

    Raises UnknownPatientError, UnknownScenarioError, IncompatibleScenarioError.
    """
    if not isinstance(seed, int):
        raise TypeError("seed must be an int")
    return _session.start(patient_id, scenario_id, seed)


def patient_reply(session_id: str, agent_message: str) -> dict[str, Any]:
    """Generate exactly one patient reply to the agent's latest message.

    Returns {"utterance": str, "ended": bool, "debug": dict}.
    Raises UnknownSessionError, SessionEndedError (reply after the session ended).
    """
    return _session.reply(session_id, agent_message)


def end_patient_session(session_id: str) -> bool:
    """Drop a session from memory (finished or not). Returns True if it existed."""
    return _session.end(session_id)


def cleanup_sessions(finished_only: bool = True) -> int:
    """Drop all ended sessions (or every session). Returns how many were removed."""
    return _session.cleanup(finished_only)


def get_transcript(session_id: str) -> list[dict]:
    """Copy of the session's turns [{role, text, action?}] for the simulator/evaluator (actions are private)."""
    return [dict(t) for t in _session.get(session_id).history]


def list_patients() -> list[dict]:
    """[{patient_id, display_name, conditions, source, compatible_scenarios}] (no private fields)."""
    out = []
    for pid, rec in sorted(all_patients().items()):
        p = rec["profile"]
        out.append({"patient_id": pid, "display_name": p["display_name"], "conditions": p["clinical"]["conditions"],
                    "source": rec["source"], "compatible_scenarios": compatible_scenarios(pid)})
    return out


def list_scenarios() -> list[dict]:
    return [s.describe() for s in _SCENARIOS.values()]


def compatible_scenarios(patient_id: str) -> list[str]:
    pats = all_patients()
    if patient_id not in pats:
        raise UnknownPatientError(f"unknown patient_id {patient_id!r}")
    prof = pats[patient_id]["profile"]
    bs = load_backstory(patient_id)
    return [sid for sid, s in _SCENARIOS.items() if s.compatible(prof, bs)[0]]


def list_demo_cases() -> list[dict]:
    """Clinical-study demo selection: [{patient_id, label, scenario_id, other_scenario_ids}]."""
    from patient_simulator.study import demo_cases
    return demo_cases()


def get_agent_briefing(patient_id: str) -> dict:
    """What an outreach agent may know for this patient: fictional study fact sheet + referral note."""
    from patient_simulator.study import agent_briefing
    return agent_briefing(patient_id)

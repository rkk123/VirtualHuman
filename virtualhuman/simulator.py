"""Run outreach against a patient module implementing the session contract."""

from contextlib import ExitStack
from copy import deepcopy
from datetime import datetime, timezone

from .connectors import TargetAgent


def _entry(role, utterance):
    if not isinstance(utterance, str):
        raise TypeError(f"{role} utterance must be a string.")
    return {
        "role": role,
        "utterance": utterance,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


def run_simulation(
    target: TargetAgent,
    patient,
    *,
    patient_id,
    scenario_id,
    seed=42,
    max_turns=6,
    mode,
    on_utterance=None,
):
    """Record each exchange and optionally deliver utterances to a synchronous callback."""
    if type(max_turns) is not int or max_turns < 1:
        raise ValueError("max_turns must be a positive integer.")
    if mode not in {"mock", "live"}:
        raise ValueError("mode must be 'mock' or 'live'.")

    transcript = []
    patient_debug = []
    stop_reason = "max_turns"
    with ExitStack() as cleanup:
        cleanup.callback(target.close)
        agent_message = target.start()
        session_id = patient.start_patient_session(
            patient_id=patient_id, scenario_id=scenario_id, seed=seed
        )
        cleanup.callback(patient.end_patient_session, session_id)

        for turn in range(1, max_turns + 1):
            transcript.append(_entry("agent", agent_message))
            if on_utterance is not None:
                on_utterance("agent", agent_message)
            reply = patient.patient_reply(
                session_id=session_id, agent_message=agent_message
            )
            utterance = reply["utterance"]
            transcript.append(_entry("patient", utterance))
            if on_utterance is not None:
                on_utterance("patient", utterance)
            patient_debug.append({"turn": turn, "debug": deepcopy(reply["debug"])})
            if reply["ended"]:
                stop_reason = "patient_ended"
                break
            if turn < max_turns:
                agent_message = target.send_message(utterance)

    return {
        "mode": mode,
        "patient_id": patient_id,
        "scenario_id": scenario_id,
        "seed": seed,
        "stop_reason": stop_reason,
        "turns": len(patient_debug),
        "transcript": transcript,
        "private": {"patient_debug": patient_debug},
    }

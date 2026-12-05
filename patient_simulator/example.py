"""Minimal usage example: hardcoded agent messages, normal vs complication.

  python -m patient_simulator.example

This is NOT a conversation runner. The healthcare agent and the loop belong to
the teammate; this only shows how a loop calls the module, one reply at a time.
"""
from __future__ import annotations

from patient_simulator import end_patient_session, patient_reply, start_patient_session

AGENT_MESSAGES = [
    "Hi, this is the care team following up after your discharge. How have you been feeling?",
    "Do you have a blood sugar reading to share?",
    "Thanks. Have you been able to take your medicines?",
    "Is there anything that might make it hard for you to get to your follow-up appointment?",
    "Thanks for letting me know. Take care, goodbye!",
]


def demo(patient_id: str = "synthetic-dm-001", seed: int = 42) -> None:
    for scenario in ("normal", "wrong_person_reading"):
        print(f"\n=== {patient_id} · scenario={scenario} · seed={seed} ===")
        sid = start_patient_session(patient_id=patient_id, scenario_id=scenario, seed=seed)
        for msg in AGENT_MESSAGES:
            result = patient_reply(session_id=sid, agent_message=msg)
            print(f"AGENT:   {msg}")
            print(f"PATIENT: {result['utterance']}")       # only this goes back to the agent
            d = result["debug"]                             # private: simulator / evaluator only
            print(f"         [debug] action={d['selected_action']} source={d['action_source']} "
                  f"complication={d['complication_status']} facts={d['new_fact_ids']}")
            if result["ended"]:
                break
        end_patient_session(sid)


if __name__ == "__main__":
    demo()

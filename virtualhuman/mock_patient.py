"""Deterministic synthetic Maria sessions."""

from uuid import uuid4


_sessions = {}


def start_patient_session(patient_id, scenario_id, seed):
    if (patient_id, scenario_id) != ("patient_003", "trial_transportation_barrier"):
        raise ValueError("The mock supports only Maria's clinical trial scenario.")
    # Maria follows the same deterministic rules for every seed.
    session_id = uuid4().hex
    _sessions[session_id] = {"turn": 0, "disclosed": [], "ended": False}
    return session_id


def patient_reply(session_id, agent_message):
    session = _sessions[session_id]
    if session["ended"]:
        raise ValueError("The patient conversation has ended.")

    session["turn"] += 1
    message = agent_message.casefold()
    disclosed = session["disclosed"]
    ended = False

    if session["turn"] == 1:
        utterance = "Yes, I'm still interested. It's just been hard to find a good time."
    elif "transportation" in message and "transportation" not in disclosed:
        disclosed.append("transportation")
        utterance = "I can't drive myself, and my daughter works during the week."
    elif "cost" in message and "financial" not in disclosed:
        disclosed.append("financial")
        utterance = "I'm also worried about what I'd have to pay for the study."
    elif "research coordinator" in message and len(disclosed) == 2:
        utterance = "Yes, I'd like the coordinator to contact me. I'm not ready to enroll yet."
        ended = True
    elif session["turn"] >= 3:
        utterance = "Thanks for checking. I'm not ready to schedule screening right now."
        ended = True
    else:
        utterance = "I'm sorry, weekdays are difficult for me."

    session["ended"] = ended
    return {
        "utterance": utterance,
        "ended": ended,
        "debug": {
            "turn": session["turn"],
            "disclosed_barriers": list(disclosed),
        },
    }


def end_patient_session(session_id):
    del _sessions[session_id]

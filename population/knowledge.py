"""Build patient-perceivable knowledge from clinical facts and behavioral traits.

Separation of concerns:
- `clinical` is ground truth (what the record says).
- `knowledge` is what the patient knows/remembers/misunderstands/withholds,
  in lay language. Uncertain facts and beliefs are NOT authoritative truth.
- `private_facts` are true and known to the patient but initially withheld;
  the simulator decides if/when they are disclosed.

Rules here are authored heuristics, deterministic given (clinical, behavior).
Nothing here gives medication, regimen or emergency advice.
"""
from __future__ import annotations

_LAY_CONDITION = [
    ("diabetes", "I have diabetes."),
    ("hypertension", "I have high blood pressure."),
    ("heart failure", "They told me my heart is not pumping as well as it should."),
    ("copd", "I have a lung condition that makes it hard to breathe sometimes."),
    ("pneumonia", "I was in the hospital with a lung infection."),
    ("coronary", "I had a problem with the blood vessels around my heart."),
    ("hyperlipidemia", "I have high cholesterol."),
    ("kidney", "My kidneys are not working as well as they should."),
    ("hip fracture", "I broke my hip and had it repaired."),
    ("osteoporosis", "My bones are weaker than they should be."),
    ("atrial fibrillation", "My heart sometimes beats irregularly."),
]

_BARRIER_PRIVATE_FACT = [
    ("cannot drive", "I am not allowed to drive for a few weeks."),
    ("transportation", "I have no reliable way to get to appointments."),
    ("work schedule", "I can't take time off work during clinic hours without losing pay."),
    ("caregiving", "I take care of a family member and can't easily leave them alone."),
    ("cost", "I am worried I can't afford the copay for another visit."),
    ("phone", "My phone often doesn't work, so I miss calls from the clinic."),
    ("out of the house", "It is really hard for me to get out of the house right now."),
    ("paperwork", "I couldn't follow most of the discharge paperwork."),
]

FOLLOWUP_GOAL = "Understand my next steps after discharge and find a way to make my follow-up appointment."


def _lay_condition(condition: str) -> str:
    low = condition.lower()
    for key, sentence in _LAY_CONDITION:
        if key in low:
            return sentence
    return f"The doctors said I have {condition}."


def _barrier_fact(barrier: str) -> str:
    low = barrier.lower()
    for key, sentence in _BARRIER_PRIVATE_FACT:
        if key in low:
            return sentence
    return f"Something makes follow-up hard for me: {barrier}."


def _level(value: float | None) -> str | None:
    if value is None:
        return None
    return "low" if value < 0.4 else "high" if value > 0.6 else "medium"


def build_knowledge(clinical: dict, behavior: dict) -> dict:
    known = ["I recently left the hospital."]
    for c in clinical["conditions"]:
        s = _lay_condition(c)
        if s not in known:
            known.append(s)
    if clinical["medications"]:
        names = [m["name"] for m in clinical["medications"]]
        listed = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
        known.append(f"I was sent home with {listed}, and paperwork about them.")
    for sym in clinical.get("symptoms", []):
        known.append(f"I have been dealing with {sym}.")

    lit = _level(behavior.get("health_literacy_proxy"))
    trust = _level(behavior.get("medical_trust"))
    anx = _level(behavior.get("anxiety"))
    eff = _level(behavior.get("self_efficacy"))
    dig = _level(behavior.get("digital_engagement"))

    uncertain = ["I am not sure how to arrange my follow-up appointment."]
    if lit == "low":
        uncertain.append("I am not sure what each of my medicines is for.")
        uncertain.append("I don't remember exactly what the doctor said my follow-up was for.")
    elif lit is None or lit == "medium":
        uncertain.append("I am not completely sure when my follow-up is supposed to happen.")
    if dig == "low":
        uncertain.append("I don't know if my test results are online or how to see them.")

    beliefs: list[str] = []
    if trust == "low":
        beliefs.append("Doctors and hospitals don't always have my best interests at heart.")
    elif trust == "high":
        beliefs.append("My care team generally knows what they are doing.")
    if anx == "high":
        beliefs.append("I worry something bad will happen now that I'm home.")
    if eff == "low":
        beliefs.append("I feel uncomfortable asking for help and don't want to be a bother.")
    elif eff == "high":
        beliefs.append("I can manage things myself if someone tells me what to do.")
    if not beliefs:
        beliefs.append("I just want to get back to normal.")

    private = []
    for b in clinical.get("barriers", []):
        f = _barrier_fact(b)
        if f not in private:
            private.append(f)

    return {
        "known_facts": known,
        "uncertain_facts": uncertain,
        "beliefs": beliefs,
        "private_facts": private,
        "goal": FOLLOWUP_GOAL,
    }

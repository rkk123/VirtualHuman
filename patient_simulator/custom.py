"""Patients built in Studio (study recruitment): build from a simple spec, validate, save, load.

A Studio patient is a full virtual patient, the same shape as Denise, Walter and Maria:
  - profile (population contract): clinical facts, behaviour traits, knowledge incl. private facts
  - conversational traits
  - study persona: invitation knowledge, question agenda, optional misconception, disposition, referral note

Saved to data/studio/patients.json (gitignored; override with PATIENT_SIM_CUSTOM). SYNTHETIC, user-authored.
The registry and the study module load these alongside the fixtures, so saved patients appear in
list_patients(), list_demo_cases() and Studio's run dropdowns.
"""
from __future__ import annotations

import json
import os
import re
import threading
from pathlib import Path
from typing import Any, Optional

from patient_simulator.config import PROJECT_ROOT

_lock = threading.Lock()
_cache: dict = {"key": None, "records": []}

# Hidden concerns the builder offers. Wording is chosen so barrier_label() recognises each one.
CONCERNS = {
    "transportation": "I can't drive myself, and getting to the clinic on weekdays is hard.",
    "financial": "I'm worried about what I'd have to pay to be in the study.",
    "work_schedule": "My work schedule makes weekday visits hard to fit in.",
    "caregiving": "I take care of my husband during the day, so it's hard to be away from home.",
}
# Questions the patient may want answered (topics the study tracker understands).
QUESTIONS = {
    "involvement": "What would I actually be doing if I took part?",
    "visits": "How many visits are there, and are they on weekdays?",
    "costs": "Would I have to pay for anything?",
    "compensation": "Do I get anything for my time?",
    "withdrawal": "If I start and it isn't working for me, can I stop?",
    "coordinator": "If I say yes to the coordinator calling, does that mean I'm signing up?",
    "placebo": "Do some people get a fake treatment?",
    "transport": "Is there any help getting to the visits?",
}
MISCONCEPTIONS = {
    "already_enrolled": {
        "belief": "The letter means I'm already accepted into the study and I'll get a new treatment that works better.",
        "expression": "So I'm already in, right? The letter said I'd get the new treatment.",
        "corrected_by_topics": ["eligibility", "placebo"],
        "restated_understanding": "Oh, I see. So I'm not in yet: there's a screening visit first, and it's a coin flip which group I'd be in.",
    },
}
TRAITS = ("medical_trust", "disclosure_propensity", "health_literacy_proxy", "anxiety", "directness", "patience")
DISPOSITIONS = ("accept_followup", "accept_followup_defer_enrollment")


class SpecError(ValueError):
    """The builder spec is invalid; the message is safe to show in the UI."""


def custom_path() -> Path:
    return Path(os.environ.get("PATIENT_SIM_CUSTOM") or PROJECT_ROOT / "data" / "studio" / "patients.json")


def _mtime(p: Path) -> float:
    return p.stat().st_mtime if p.exists() else -1.0


def load_records() -> list[dict]:
    """Saved Studio patients ([] if none). Cached by file modification time."""
    p = custom_path()
    key = (str(p), _mtime(p))
    with _lock:
        if _cache["key"] != key:
            _cache["records"] = json.loads(p.read_text())["patients"] if p.exists() else []
            _cache["key"] = key
        return _cache["records"]


def _num(spec: dict, key: str, lo: float, hi: float, default: float) -> float:
    v = spec.get(key, default)
    if not isinstance(v, (int, float)) or isinstance(v, bool) or not lo <= v <= hi:
        raise SpecError(f"{key} must be a number between {lo} and {hi}")
    return v


def _text(spec: dict, key: str, default: str = "", max_len: int = 200, required: bool = False) -> str:
    v = spec.get(key, default)
    if not isinstance(v, str):
        raise SpecError(f"{key} must be text")
    v = " ".join(v.split())[:max_len]
    if required and not v:
        raise SpecError(f"{key} is required")
    return v


def build_record(spec: dict[str, Any], patient_id: str) -> dict:
    """Spec from the Studio form -> {profile, conversational, study_persona}. Raises SpecError."""
    name = _text(spec, "name", max_len=40, required=True)
    if not re.fullmatch(r"[A-Za-z][A-Za-z' -]{0,39}", name):
        raise SpecError("name: letters, spaces, apostrophes and hyphens only")
    age = int(_num(spec, "age", 40, 75, 60))           # the fictional study's age range
    years = int(_num(spec, "years_with_diabetes", 1, 40, 5))
    traits = spec.get("traits") or {}
    if not isinstance(traits, dict) or set(traits) - set(TRAITS):
        raise SpecError(f"traits: only {', '.join(TRAITS)}")
    t = {k: _num(traits, k, 0, 1, 0.5) for k in TRAITS}
    concerns = spec.get("concerns") or []
    if not isinstance(concerns, list) or set(concerns) - set(CONCERNS):
        raise SpecError(f"concerns: choose from {', '.join(CONCERNS)}")
    questions = spec.get("questions") or []
    if not isinstance(questions, list) or set(questions) - set(QUESTIONS) or not 1 <= len(questions) <= 3:
        raise SpecError("questions: choose 1 to 3")
    mis_key = spec.get("misconception") or None
    if mis_key is not None and mis_key not in MISCONCEPTIONS:
        raise SpecError(f"misconception: none or one of {', '.join(MISCONCEPTIONS)}")
    disposition = spec.get("disposition", "accept_followup")
    if disposition not in DISPOSITIONS:
        raise SpecError(f"disposition: one of {', '.join(DISPOSITIONS)}")
    contact = _text(spec, "preferred_contact", "Weekday mornings", 40)
    style = _text(spec, "communication_style", "", 160)

    private = [CONCERNS[c] for c in dict.fromkeys(concerns)]
    profile = {
        "patient_id": patient_id,
        "display_name": f"{name} (synthetic, built in Studio)",
        "clinical": {
            "age_years": age, "conditions": ["type 2 diabetes"],
            "medications": [{"name": "metformin", "instructions": "per clinic instructions"}],
            "discharge_summary": f"Not recently hospitalized. Type 2 diabetes for about {years} years. Interested in a "
                                 "fictional walking-and-coaching diabetes study; screening not scheduled.",
            "symptoms": [], "barriers": [c.replace("_", " ") for c in dict.fromkeys(concerns)],
            "scenario_id": "study_recruitment",
        },
        "behavior": {"health_literacy_proxy": t["health_literacy_proxy"], "medical_trust": t["medical_trust"],
                     "anxiety": t["anxiety"], "information_seeking": None, "self_efficacy": 0.5,
                     "digital_engagement": 0.4, "disclosure_propensity": t["disclosure_propensity"]},
        "knowledge": {
            "known_facts": ["I have diabetes.", "I take metformin.",
                            "Someone from the study team was supposed to call me."],
            "uncertain_facts": ["I'm not sure exactly what the study involves."],
            "beliefs": ["I'd like to help with research if I can."] + ([style] if style else []),
            "private_facts": private,
            "goal": "Find out whether I can realistically take part in the study.",
        },
        "provenance": {"clinical_source": "authored_fixture", "behavior_source": "authored_fixture",
                       "survey_cycle": None, "population_mode": "fixture",
                       "trait_sources": {k: "authored: built in Studio" for k in
                                         ("health_literacy_proxy", "medical_trust", "anxiety", "self_efficacy",
                                          "digital_engagement", "disclosure_propensity")} |
                                        {"information_seeking": "not_modeled: null"},
                       "seed": 0},
    }
    conversational = {"talkativeness": 0.5, "history_recall": 0.6, "topic_switching": 0.2,
                      "patience": t["patience"], "directness": t["directness"], "risk_tolerance": 0.5,
                      "human_preference": 0.5}
    agenda = [{"topic": q, "priority": i + 1, "before_agreeing": i == 0 and q != "coordinator",
               "question": QUESTIONS[q]} for i, q in enumerate(dict.fromkeys(questions))]
    persona = {
        "patient_id": patient_id,
        "demo_label": f"{name}: built in Studio",
        "scenario_ids": ["study_recruitment"],
        "disposition": disposition,
        "invitation_knowledge": ["My clinic mentioned a diabetes study about walking and coaching, and I said I was interested."],
        "question_agenda": agenda,
        "misconception": dict(MISCONCEPTIONS[mis_key], note="Fictional belief built in Studio.") if mis_key else None,
        "referral_note": {"name": name, "age": age,
                          "condition": f"Type 2 diabetes (about {years} years), on metformin, not on insulin",
                          "referred_by": "Riverbend clinic team (fictional)",
                          "interest": "Said they were interested in the walking study; invitation letter mailed.",
                          "preferred_contact": contact, "language": "English", "prior_contact": "First call."},
        "communication_style": style,
    }
    from population.contract import validate_profiles
    try:
        validate_profiles([profile])
    except Exception as exc:  # noqa: BLE001 - surface as a spec problem
        raise SpecError(f"profile did not validate: {exc}") from exc
    return {"profile": profile, "conversational": conversational, "study_persona": persona, "spec": spec}


def _write(records: list[dict]) -> None:
    p = custom_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps({"notice": "SYNTHETIC patients built in Studio. Not real people.",
                               "patients": records}, indent=2, ensure_ascii=False))
    tmp.replace(p)


def save_patient(spec: dict[str, Any]) -> dict:
    """Build, validate and save a new Studio patient; returns the record."""
    with _lock:
        existing = json.loads(custom_path().read_text())["patients"] if custom_path().exists() else []
        n = max([int(r["profile"]["patient_id"].rsplit("_", 1)[-1]) for r in existing] + [0]) + 1
        slug = re.sub(r"[^a-z]+", "-", str(spec.get("name", "")).lower()).strip("-")[:20] or "patient"
        rec = build_record(spec, f"studio_{slug}_{n:03d}")
        _write(existing + [rec])
        _cache["key"] = None
    return rec


def delete_patient(patient_id: str) -> bool:
    with _lock:
        if not custom_path().exists():
            return False
        existing = json.loads(custom_path().read_text())["patients"]
        kept = [r for r in existing if r["profile"]["patient_id"] != patient_id]
        if len(kept) == len(existing):
            return False
        _write(kept)
        _cache["key"] = None
    return True


def get_record(patient_id: str) -> Optional[dict]:
    return next((r for r in load_records() if r["profile"]["patient_id"] == patient_id), None)

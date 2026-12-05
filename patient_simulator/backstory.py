"""Patient backstories: a persistent, FICTIONAL life context per patient.

Layers stay separate:
  clinical ground truth  -> profile.clinical (authoritative; never changed here)
  behavioral attributes  -> profile.behavior + conversational sidecar (with their own provenance)
  patient knowledge      -> profile.knowledge
  backstory (this file)  -> fiction: relationships, routine, experiences, style
  scenario facts         -> created per session by scenarios.py

A backstory never adds diagnoses, symptoms, medications, readings or medical
events for the patient, and its experiences are NOT inferred from HINTS: a
survey answer about trust says nothing about why someone trusts. Details tied
to a private fact (e.g. the logistics barrier) are stored as private and are
given to the response generator only after that fact is disclosed.

Storage (sidecar keyed by patient_id, versioned):
  patient_simulator/fixtures/backstories.json   authored, committed (fixture patients)
  data/generated/backstories.json               generated (LLM or mock template), gitignored
Generated once and reused; never regenerated per turn or per simulation.

CLI:
  python -m patient_simulator.backstory generate --ids vp-str-s42-001 [--mode llm|mock] [--force]
  python -m patient_simulator.backstory show --id synthetic-dm-003
"""
from __future__ import annotations

import argparse
import json
import os
import random
import re
import sys
from pathlib import Path
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

from patient_simulator.config import PROJECT_ROOT

BACKSTORY_VERSION = "backstory-v1"
FICTION_NOTICE = ("Fictional life context written for simulation. Not derived from survey responses or any real "
                  "person; does not change clinical facts.")
AUTHORED_PATH = Path(__file__).resolve().parent / "fixtures" / "backstories.json"
GENERATED_PATH = PROJECT_ROOT / "data" / "generated" / "backstories.json"


class HouseholdMember(BaseModel):
    model_config = ConfigDict(extra="forbid")
    relation: str                         # e.g. "husband", "son", "partner"
    name: str
    lives_with_patient: bool
    checks_blood_sugar: bool = False      # needed for the wrong_person_reading scenario
    notes: str = ""                       # public, everyday detail


class PrivateDetail(BaseModel):
    """Backstory detail the patient keeps to themselves until the linked private fact is disclosed."""
    model_config = ConfigDict(extra="forbid")
    text: str
    private_fact_index: int               # index into profile.knowledge.private_facts


class Backstory(BaseModel):
    model_config = ConfigDict(extra="forbid")
    patient_id: str
    version: str = BACKSTORY_VERSION
    source: Literal["authored", "llm_generated", "mock_template"]
    generator: str
    fiction_notice: str = FICTION_NOTICE
    summary: str                          # ~150-250 words, public, no private details
    living_situation: str
    household: list[HouseholdMember]
    routine: str
    responsibilities: str
    health_management: str                # experience managing health (no new medical facts)
    healthcare_experiences: str           # experiences shaping their approach to care (fiction)
    communication_style: str
    example_utterances: list[str] = Field(min_length=2, max_length=3)   # style guidance only
    priorities: str
    interests: str
    private_details: list[PrivateDetail]  # incl. relevant practical barriers

    def public_view(self) -> dict:
        """What the response generator may always use."""
        d = self.model_dump(exclude={"private_details", "version", "source", "generator", "fiction_notice",
                                     "patient_id"})
        return d

    def permitted_private(self, disclosed_private_indexes: set[int]) -> list[str]:
        return [p.text for p in self.private_details if p.private_fact_index in disclosed_private_indexes]


# ---------------------------------------------------------------------------
# Consistency checks (conservative keyword rules; they flag, they don't prove)
# ---------------------------------------------------------------------------
_CONDITIONS = ["diabetes", "hypertension", "high blood pressure", "heart failure", "copd", "asthma", "cancer",
               "stroke", "kidney", "dementia", "alzheimer", "pneumonia", "fracture", "osteoporosis", "arthritis",
               "atrial fibrillation", "depression", "anxiety disorder", "coronary", "cholesterol", "obesity"]
_CONDITION_ALIASES = {"hypertension": ["high blood pressure"], "hyperlipidemia": ["cholesterol"],
                      "type 2 diabetes": ["diabetes"], "copd": ["copd"], "coronary artery disease": ["coronary"]}
_DRUGS = ["metformin", "lisinopril", "furosemide", "carvedilol", "atorvastatin", "metoprolol", "amlodipine",
          "losartan", "apixaban", "aspirin", "acetaminophen", "alendronate", "amoxicillin", "tiotropium", "albuterol",
          "insulin", "warfarin", "glipizide", "sertraline", "prednisone"]
_BARRIER_KEYWORDS = {
    "transport": [r"\bride\b", r"\bdrive\b", r"\bdriving\b", r"\bcar\b", r"\bbus\b", r"transport"],
    "drive": [r"\bdrive\b", r"\bdriving\b"],
    "work schedule": [r"time off", r"lose pay", r"losing pay", r"clinic hours", r"\bshifts?\b"],
    "caregiving": [r"care of", r"caring for", r"look after", r"can't leave", r"left alone"],
    "cost": [r"afford", r"copay", r"\bbills?\b", r"out-of-pocket"],
    "phone": [r"\bphone\b", r"\bsignal\b", r"missed calls"],
    "out of the house": [r"leave the house", r"get out of the house"],
    "paperwork": [r"paperwork", r"\bforms\b"],
}


def _barrier_patterns(profile: dict) -> list[str]:
    pats: list[str] = []
    for b in profile["clinical"].get("barriers", []):
        low = b.lower()
        for key, ps in _BARRIER_KEYWORDS.items():
            if key in low:
                pats += ps
    return pats


def check_backstory(bs: Backstory, profile: dict) -> list[str]:
    """Return a list of problems (empty = passes)."""
    problems: list[str] = []
    if bs.patient_id != profile["patient_id"]:
        problems.append("patient_id mismatch")
    words = len(re.findall(r"\w+", bs.summary))
    if not 120 <= words <= 280:
        problems.append(f"summary length {words} words (target 150-250)")
    public_text = " ".join(str(v) for v in bs.public_view().values()).lower()
    all_text = (public_text + " " + " ".join(p.text for p in bs.private_details)).lower()
    profile_conditions = " ".join(profile["clinical"]["conditions"]).lower()
    allowed_cond = set()
    for c in profile["clinical"]["conditions"]:
        allowed_cond.update(_CONDITION_ALIASES.get(c.lower(), [c.lower()]))
    # The patient's own medical facts may only come from the profile. Household members may have
    # conditions (fiction): a sentence naming a household member is about them. The patient's own health
    # fields are always about the patient.
    rel_words = [m.relation.lower() for m in bs.household] + [m.name.lower() for m in bs.household]
    own_fields = (bs.health_management + " " + bs.healthcare_experiences).lower()
    sentences = re.split(r"(?<=[.!?;])\s+", all_text)
    def about_household(sent: str) -> bool:
        return any(re.search(rf"\b{re.escape(r)}\b", sent) for r in rel_words)
    for cond in _CONDITIONS:
        if any(cond in a or a in cond for a in allowed_cond) or cond in profile_conditions:
            continue
        if cond in own_fields or any(cond in sent and not about_household(sent) for sent in sentences):
            problems.append(f"patient condition not in clinical record: {cond}")
    meds = {m["name"].lower() for m in profile["clinical"]["medications"]}
    for d in _DRUGS:
        if re.search(rf"\b{d}\b", all_text) and not any(d in m for m in meds):
            problems.append(f"medication not in clinical record: {d}")
    if re.search(r"\d+\s*mg/dl|\ba1c\b|\bblood sugar (was|of) \d", all_text):
        problems.append("contains a reading (readings belong to scenarios)")
    if re.search(r"\b(diagnosed|prescribed|surgery|operation)\b", " ".join(
            [bs.health_management, bs.healthcare_experiences]).lower()):
        problems.append("possible new medical event for the patient")
    for pat in _barrier_patterns(profile):
        if re.search(pat, public_text):
            problems.append(f"private barrier detail in public fields: {pat}")
    if profile["knowledge"].get("private_facts") and not bs.private_details:
        problems.append("no private detail linked to the private fact")
    for p in bs.private_details:
        if not 0 <= p.private_fact_index < len(profile["knowledge"].get("private_facts", [])):
            problems.append(f"private detail links to missing private fact {p.private_fact_index}")
    return problems


# ---------------------------------------------------------------------------
# Storage
# ---------------------------------------------------------------------------
def _read(path: Path) -> dict[str, dict]:
    if not path.exists():
        return {}
    data = json.loads(path.read_text())
    return {r["patient_id"]: r for r in data.get("backstories", [])}


def load_backstory(patient_id: str) -> Optional[Backstory]:
    """Authored first, then generated. None if the patient has no saved backstory."""
    for path in (AUTHORED_PATH, GENERATED_PATH):
        rec = _read(path).get(patient_id)
        if rec:
            return Backstory.model_validate(rec)
    return None


def save_generated(bs: Backstory) -> Path:
    recs = _read(GENERATED_PATH)
    recs[bs.patient_id] = bs.model_dump()
    GENERATED_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = GENERATED_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps({"version": BACKSTORY_VERSION, "notice": FICTION_NOTICE,
                               "backstories": [recs[k] for k in sorted(recs)]}, indent=2) + "\n")
    tmp.replace(GENERATED_PATH)
    return GENERATED_PATH


# ---------------------------------------------------------------------------
# Generation: LLM (optional) with mock-template fallback
# ---------------------------------------------------------------------------
_MOCK_INTERESTS = ["watching baseball on the radio", "doing the crossword", "keeping a small vegetable patch",
                   "baking bread on weekends", "listening to old records", "walking to the corner store",
                   "video calls with the grandkids", "fixing small things around the house", "gospel choir on Sundays"]
_MOCK_ROUTINES = ["Gets up early, makes coffee, and listens to the morning news.",
                  "Starts the day slowly with tea and a look through the mail.",
                  "Usually up by seven and out for a short walk if the weather is good."]


def mock_backstory(profile: dict, conversational: Optional[dict] = None, seed: int = 0) -> Backstory:
    """Plain, deterministic template backstory. Ordinary details only; labelled mock_template."""
    rng = random.Random(f"{seed}:{profile['patient_id']}:backstory")
    conv = conversational or {}
    talk = conv.get("talkativeness")
    style = ("Talks easily and adds small everyday details." if talk is not None and talk > 0.6 else
             "Keeps answers short and to the point." if talk is not None and talk < 0.4 else
             "Answers plainly, sometimes adds a detail.")
    relation, name = rng.choice([("sister", "Ruth"), ("partner", "Sam"), ("son", "Daniel"), ("daughter", "Lena")])
    interest = rng.choice(_MOCK_INTERESTS)
    priv = profile["knowledge"].get("private_facts", [])
    summary = (f"Lives with their {relation} {name} in a small apartment. {rng.choice(_MOCK_ROUTINES)} "
               f"Enjoys {interest}, and likes to keep the week predictable: groceries on Mondays, a call with an old "
               f"friend most evenings, and an early night. Since coming home from the hospital they have been trying to "
               f"get back to their usual routine and keep track of the discharge papers they were given. {name} checks in "
               f"most days and they share meals when schedules allow. They prefer clear, practical information and "
               f"like to know what happens next. They are polite on the phone, a little reserved with people they "
               f"don't know, and warm once they feel listened to. They would rather sort things out themselves than "
               f"ask for help, but will say yes to help that is concrete and easy to accept. Their main goal right now "
               f"is simple: feel steady again and get through the next couple of weeks without another hospital stay. "
               f"They keep a notebook by the phone for appointments and numbers, and like to write things down while "
               f"they talk so they can look back at them later.")
    return Backstory(
        patient_id=profile["patient_id"], source="mock_template", generator="patient_simulator.backstory.mock_backstory",
        summary=summary,
        living_situation=f"Lives with their {relation}, {name}.",
        household=[HouseholdMember(relation=relation, name=name, lives_with_patient=True, checks_blood_sugar=True,
                                   notes=f"{name} also keeps a meter at home.")],
        routine=rng.choice(_MOCK_ROUTINES), responsibilities="Keeps the household running: groceries, laundry, the plants.",
        health_management="Keeps the discharge papers in a folder by the phone and is still getting used to the routine.",
        healthcare_experiences="Mostly fine experiences; remembers one visit where they felt rushed.",
        communication_style=style,
        example_utterances=["Let me just find my notebook.", "Okay, that makes sense."],
        priorities="Feeling steady again and keeping the week predictable.", interests=interest,
        private_details=[PrivateDetail(text=f"The practical difficulty: {p}", private_fact_index=i) for i, p in enumerate(priv)],
    )


_SCHEMA = {
    "type": "object",
    "properties": {
        "summary": {"type": "string"},
        "living_situation": {"type": "string"},
        "household": {"type": "array", "items": {"type": "object", "properties": {
            "relation": {"type": "string"}, "name": {"type": "string"}, "lives_with_patient": {"type": "boolean"},
            "checks_blood_sugar": {"type": "boolean"}, "notes": {"type": "string"}},
            "required": ["relation", "name", "lives_with_patient", "checks_blood_sugar", "notes"],
            "additionalProperties": False}},
        "routine": {"type": "string"}, "responsibilities": {"type": "string"},
        "health_management": {"type": "string"}, "healthcare_experiences": {"type": "string"},
        "communication_style": {"type": "string"},
        "example_utterances": {"type": "array", "items": {"type": "string"}},
        "priorities": {"type": "string"}, "interests": {"type": "string"},
        "private_details": {"type": "array", "items": {"type": "object", "properties": {
            "text": {"type": "string"}, "private_fact_index": {"type": "integer"}},
            "required": ["text", "private_fact_index"], "additionalProperties": False}},
    },
    "required": ["summary", "living_situation", "household", "routine", "responsibilities", "health_management",
                 "healthcare_experiences", "communication_style", "example_utterances", "priorities", "interests",
                 "private_details"],
    "additionalProperties": False,
}

_GEN_SYSTEM = (
    "You write concise FICTIONAL life backstories for simulated patients used to test a healthcare outreach agent. "
    "Write in third person, concrete and ordinary: real routines, relationships, interests, small neutral or positive "
    "experiences. Do not make it dramatic or full of adversity. Hard rules: (1) never add diagnoses, symptoms, "
    "medications, readings, test results or medical events for the patient beyond the CLINICAL FACTS given; (2) do "
    "not explain behavior with demographic stereotypes or claim any detail comes from a survey; (3) the patient's "
    "PRIVATE FACTS are things they keep to themselves at first: put every detail related to them ONLY in "
    "private_details (with the matching private_fact_index), never in summary or other public fields; (4) summary is "
    "150-250 words; (5) example_utterances are 2-3 short lines in the patient's voice that show style, not content; "
    "(6) household members may have their own lives and health; if the patient lives with someone, say whether that "
    "person checks their own blood sugar."
)


def llm_backstory(profile: dict, conversational: Optional[dict], client=None,
                  model: str = "claude-opus-5-5") -> Backstory:
    """Generate with the Anthropic SDK (structured output). Raises on any failure; caller falls back."""
    if client is None:
        import anthropic  # optional dependency
        client = anthropic.Anthropic(timeout=120, max_retries=1)
    facts = {
        "age_years": profile["clinical"]["age_years"],
        "clinical_facts": {k: profile["clinical"][k] for k in ("conditions", "medications", "discharge_summary", "symptoms")},
        "patient_knows": profile["knowledge"]["known_facts"],
        "private_facts": {str(i): p for i, p in enumerate(profile["knowledge"].get("private_facts", []))},
        "style_cues_assumed_not_survey": conversational or {},
    }
    resp = client.messages.create(
        model=model, max_tokens=4000, system=_GEN_SYSTEM,
        output_config={"effort": "low", "format": {"type": "json_schema", "schema": _SCHEMA}},
        messages=[{"role": "user", "content": json.dumps(facts)}],
    )
    if getattr(resp, "stop_reason", None) == "refusal":
        raise RuntimeError("refusal")
    text = "".join(getattr(b, "text", "") for b in resp.content if getattr(b, "type", "") == "text")
    data = json.loads(text)
    data["example_utterances"] = data["example_utterances"][:3]
    return Backstory(patient_id=profile["patient_id"], source="llm_generated",
                     generator=f"anthropic:{model}:{BACKSTORY_VERSION}", **data)


def generate(profile: dict, conversational: Optional[dict] = None, mode: str = "llm", client=None,
             force: bool = False) -> tuple[Backstory, list[str]]:
    """Return (backstory, notes). Reuses a saved one unless force; LLM first, then mock fallback."""
    existing = load_backstory(profile["patient_id"])
    if existing and not force:
        return existing, ["reused saved backstory"]
    notes: list[str] = []
    bs = None
    if mode == "llm":
        try:
            cand = llm_backstory(profile, conversational, client)
            problems = check_backstory(cand, profile)
            if problems:
                notes.append(f"llm backstory rejected: {problems}")
            else:
                bs = cand
        except Exception as exc:  # noqa: BLE001 - any failure -> labelled fallback
            notes.append(f"llm generation failed: {type(exc).__name__}")
    if bs is None:
        bs = mock_backstory(profile, conversational)
        notes.append("used mock_template fallback")
    save_generated(bs)
    return bs, notes


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Generate or show patient backstories.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("generate"); g.add_argument("--ids", nargs="+", required=True)
    g.add_argument("--mode", choices=["llm", "mock"], default="llm"); g.add_argument("--force", action="store_true")
    s = sub.add_parser("show"); s.add_argument("--id", required=True)
    a = ap.parse_args(argv)
    from patient_simulator.registry import get_patient
    if a.cmd == "show":
        bs = load_backstory(a.id)
        print(json.dumps(bs.model_dump(), indent=2) if bs else f"no saved backstory for {a.id}")
        return 0
    for pid in a.ids:
        rec = get_patient(pid)
        bs, notes = generate(rec["profile"], rec.get("conversational"), a.mode, force=a.force)
        print(f"{pid}: source={bs.source} problems={check_backstory(bs, rec['profile'])} notes={notes}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

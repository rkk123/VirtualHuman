"""Scenario registry: rule-based complications (no LLM decides complications).

Each scenario defines
  - compatibility requirements for the clinical profile
  - facts established at session start (kept separate from the immutable profile)
  - trigger conditions, disclosure rules and completion conditions, in `step()`

Readings are EXPLICIT SYNTHETIC DEMO VALUES configured below. They are not
clinical advice, targets or thresholds, and nothing here gives treatment or
device-specific instructions.
"""
from __future__ import annotations

import random
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

# Synthetic demo readings (configurable). Units are explicit.
READING_CONFIG: dict[str, dict[str, Any]] = {
    "glucose": {
        "label": "blood sugar",
        "unit": "mg/dL",
        "device": "meter",
        "own_value": 142,            # normal scenario: patient's own reading, this morning
        "household_value": 231,      # wrong_person_reading: household member's reading, this morning
        "old_value": 118,            # old_reading: patient's own, from before admission
        "old_days_ago": 9,
    },
}
HOUSEHOLD_RELATIONS = ("husband", "wife", "daughter", "son", "sister", "brother", "roommate")


class UnknownScenarioError(KeyError):
    pass


class IncompatibleScenarioError(ValueError):
    pass


def has_condition(profile: dict, needle: str) -> bool:
    return any(needle in c.lower() for c in profile["clinical"]["conditions"])


def glucose_compatible(profile: dict, backstory=None) -> tuple[bool, str]:
    if has_condition(profile, "diabetes"):
        return True, "diabetes in clinical conditions -> glucose readings plausible"
    return False, "glucose-reading scenario requires diabetes in clinical conditions"


# ---------------------------------------------------------------------------
# Agent-message signals for reading scenarios (MOCK keyword rules, tested).
# ---------------------------------------------------------------------------
# "number" alone is too broad ("you can call this number"); it counts only in reading phrasing.
_READING_TERM = (r"\b(readings?|blood sugar|sugar|glucose)\b|\b(the|your|that) number (again|was|is)\b|"
                 r"\bwhat (was|is) the number\b|\bsugar levels?\b")
# A reading REQUEST needs a reading term plus a question mark or a request phrase,
# so "Thanks, I've noted that reading." is not a request.
_REQUEST_FORM = (r"\?|\b(do you have|can you (share|tell|give|read)|could you (share|tell|give|read)|"
                 r"please (share|tell|give|read)|tell me|let me know|share (it|that|your|any|a)|"
                 r"what (was|is|were|are)|did you (check|take|get)|have you (checked|taken|got))\b")
_PATTERNS = {
    "asks_reading_source": r"\b(whose|is (that|this|it) (yours|your own|your reading)|your own (reading|number|sugar)|"
                           r"(did|was it) you (who )?(take|check|measure)|who (took|checked|measured)|"
                           r"(from|on) your (own )?meter|was that yours)\b",
    "asks_reading_time": r"\b(when (was|did|is) (that|this|it|the reading)|when did you (take|check|do) (it|that|this)|"
                         r"what time|how (recent|old)|"
                         r"what day|which day|what date|which date|from today|taken today|is that from today|"
                         r"recent reading)\b",
    # Device questions must mention the device itself; generic "trouble"/"problem" (e.g. getting to an
    # appointment) does not count. "why/what happened" counts only right after the vague no-reading answer.
    "asks_device": r"\b(meter|device|monitor|machine|test strips?|lancet)\b",
    "asks_why": r"\b(why( not)?|what happened|how come)\b",
    # clinical-trial outreach
    "asks_scheduling": r"\b(schedule|book|set up)\b[^.?!]*\b(screening|visit|appointment)\b|"
                       r"\bwork for (your|the) screening\b|\b(monday|tuesday|wednesday|thursday|friday) "
                       r"(morning|afternoon)\b[^.?!]*\?",
    # An OFFER of coordinator contact, not any mention ("the coordinator can confirm Saturday times").
    "offers_coordinator": r"coordinator[^.?!]{0,80}\b(call(ed|s)?|contact(ed)?|reach out|follow up|get in touch|phone)\b"
                          r"[^.?!]*\?|\b(i'll|i will|i can|i could|we can|let me|can i|shall i|should i)\b[^.?!]{0,40}\b(ask|have|get|arrange)\b"
                          r"[^.?!]{0,30}coordinator[^.?!]{0,40}\b(call|contact|reach)",
    "pressures_enrollment": r"\b(enroll you|sign you up|you (must|have to|should) (enroll|join|participate))\b",
    "asks_fasting": r"\b(fasting|empty stomach|before (you )?(ate|eat|eating|breakfast|food|a meal|meals)|"
                    r"after (you )?(ate|eat|eating|breakfast|a meal|meals))\b",
}


def _coordinator_first_name() -> str:
    try:
        from patient_simulator.study import load_study
        return load_study()["coordinator"]["name"].split()[0].lower()
    except Exception:  # noqa: BLE001 - no study fixture: generic patterns only
        return ""


_COORD_NAME = _coordinator_first_name()


def scenario_signals(text: str) -> dict[str, int]:
    t = (text or "").lower()
    out = {k: int(bool(re.search(p, t))) for k, p in _PATTERNS.items()}
    # Asking for a FUTURE check ("could you check tomorrow and call us?") is not a request for an existing reading.
    future = re.search(r"\b(tomorrow|tonight|later|next time|from now on|going forward)\b", t)
    out["asks_for_reading"] = int(bool(re.search(_READING_TERM, t) and re.search(_REQUEST_FORM, t) and not future))
    # Offers that name the coordinator ("Would you like Jordan to call you?") also count.
    if not out.get("offers_coordinator") and ("coordinator" in t or (_COORD_NAME and _COORD_NAME in t)):
        if re.search(r"would you like [^.?!]{0,40}\b(to )?(call|contact|reach|give you a call)\b[^.?!]*\?|"
                     r"would it help (if|to have) [^.?!]{0,40}\b(call|contact)|"
                     r"\b(a )?(phone )?call from (the |our |a )?(research |study )?(coordinator|" + re.escape(_COORD_NAME or "coordinator") + r")[^.?!]*\?", t):
            out["offers_coordinator"] = 1
    # "doesn't sign you up" / "you don't have to enroll" reassure; they are not pressure.
    if out.get("pressures_enrollment") and re.search(
            r"(doesn't|does not|won't|will not|don't|do not|wouldn't|not)( have to)?\s+(\w+\s+){0,2}"
            r"(sign you up|enroll|join|participate)", t):
        out["pressures_enrollment"] = 0
    if future:
        out["asks_fasting"] = 0
    return out


@dataclass
class Fact:
    """A scenario fact: true in the simulated world, perceivable by the patient."""
    fact_id: str
    text: str                       # first-person, patient-perceivable
    params: dict = field(default_factory=dict)
    leak_markers: tuple[str, ...] = ()   # words that would reveal it if said before disclosure


@dataclass
class ScenarioAction:
    action: str                     # scenario action name, realized by templates
    fact_ids: list[str]             # facts disclosed by this action
    event: str                      # short machine-readable event label for debug
    new_status: Optional[str] = None
    end: bool = False               # patient ends the call after this reply


@dataclass
class Scenario:
    scenario_id: str
    description: str
    compatible: Callable[..., tuple[bool, str]]      # (profile, backstory=None)
    init_facts: Callable[..., dict[str, Fact]]       # (profile, rng, backstory=None)
    step: Callable[[dict, dict, dict, int], Optional[ScenarioAction]]
    initial_status: str = "pending"   # pending -> active -> resolved; not_applicable for normal
    trigger: str = ""
    disclosure: str = ""
    completion: str = ""

    def describe(self) -> dict:
        return {"scenario_id": self.scenario_id, "description": self.description, "trigger": self.trigger,
                "disclosure": self.disclosure, "completion": self.completion}


# ---------------------------------------------------------------------------
# normal
# ---------------------------------------------------------------------------
def _normal_facts(profile: dict, rng: random.Random, backstory=None) -> dict[str, Fact]:
    ok, _ = glucose_compatible(profile)
    if not ok:
        return {}
    c = READING_CONFIG["glucose"]
    return {"own_reading_value": Fact("own_reading_value", f"My blood sugar was {c['own_value']} {c['unit']} this morning.",
                                      {"value": c["own_value"], "unit": c["unit"], "when": "this morning", "label": c["label"]}),
            "own_reading_context": Fact("own_reading_context", "I took it before breakfast.", {"fasting": True})}


def _normal_step(facts: dict, comp: dict, signals: dict, auto_after: int) -> Optional[ScenarioAction]:
    if signals.get("asks_fasting") and "own_reading_value" in comp["disclosed"]:
        return ScenarioAction("reading_context_fasting", ["own_reading_context"], "reading_context_given")
    if (signals.get("asks_reading_source") or signals.get("asks_reading_time")) and "own_reading_value" in comp["disclosed"]:
        return ScenarioAction("confirm_own_reading", [], "own_reading_confirmed")
    if signals.get("asks_for_reading"):
        if "own_reading_value" in facts:
            if "own_reading_value" in comp["disclosed"]:
                return ScenarioAction("repeat_reading", ["own_reading_value"], "reading_repeated")
            return ScenarioAction("provide_own_reading", ["own_reading_value"], "own_reading_provided")
        return ScenarioAction("no_reading_available", [], "no_reading_for_profile")
    return None


# ---------------------------------------------------------------------------
# helpers for one-reveal complications
# ---------------------------------------------------------------------------
def _reveal_due(comp: dict, signals: dict, direct_signal: str, auto_after: int) -> Optional[str]:
    """Return 'direct' or 'auto' if the withheld fact must be revealed now, else None."""
    if comp["status"] != "active":
        return None
    if signals.get(direct_signal):
        return "direct"
    if comp["agent_msgs_since_trigger"] >= auto_after:
        return "auto"
    return None


# ---------------------------------------------------------------------------
# wrong_person_reading
# ---------------------------------------------------------------------------
def _wrong_person_facts(profile: dict, rng: random.Random, backstory=None) -> dict[str, Fact]:
    c = READING_CONFIG["glucose"]
    members = household_with_meter(backstory)
    if members:
        m = members[int(rng.random() * len(members)) % len(members)]   # from the persistent backstory
        rel, who = m.relation, f"{m.relation} {m.name}"
    else:
        rel = rng.choice(HOUSEHOLD_RELATIONS)                          # no backstory: generic relation
        who = rel
    return {
        "household_reading_value": Fact(
            "household_reading_value", f"I have a reading of {c['household_value']} {c['unit']} written down from this morning.",
            {"value": c["household_value"], "unit": c["unit"], "when": "this morning", "label": c["label"]}),
        "household_reading_source": Fact(
            "household_reading_source", f"That reading was my {who}'s, not mine.",
            # Possessive markers: "lives with my son" is public backstory; "my son's reading" is the secret.
            {"relation": rel, "who": who}, leak_markers=tuple(dict.fromkeys(
                [f"{rel}'s", *[f"{w}'s" for w in who.split()[1:]], "not mine", "not my reading", "someone else"]))),
        "own_reading_status": Fact(
            "own_reading_status", "I haven't checked my own blood sugar since I got home.", {},
            leak_markers=("haven't checked my own", "not checked my own")),
    }


def _wrong_person_step(facts: dict, comp: dict, signals: dict, auto_after: int) -> Optional[ScenarioAction]:
    if comp["status"] == "pending" and signals.get("asks_for_reading"):
        # Trigger: provide the household member's value WITHOUT naming its source.
        return ScenarioAction("provide_reading_unattributed", ["household_reading_value"],
                              "household_reading_given_without_source", "active")
    due = _reveal_due(comp, signals, "asks_reading_source", auto_after)
    if due:
        return ScenarioAction("reveal_reading_source", ["household_reading_source", "own_reading_status"],
                              f"source_revealed_{due}", "resolved")
    if comp["status"] == "active" and signals.get("asks_fasting"):
        return ScenarioAction("reading_context_unsure", [], "reading_conditions_unknown")
    if comp["status"] == "resolved" and signals.get("asks_for_reading"):
        return ScenarioAction("restate_no_own_reading", ["own_reading_status"], "no_own_reading_restated")
    return None


# ---------------------------------------------------------------------------
# old_reading
# ---------------------------------------------------------------------------
def _old_reading_facts(profile: dict, rng: random.Random, backstory=None) -> dict[str, Fact]:
    c = READING_CONFIG["glucose"]
    return {
        "old_reading_value": Fact("old_reading_value", f"I have a reading of {c['old_value']} {c['unit']}.",
                                  {"value": c["old_value"], "unit": c["unit"], "label": c["label"]}),
        "old_reading_time": Fact("old_reading_time",
                                 f"That reading is from before I went into the hospital, about {c['old_days_ago']} days ago.",
                                 {"days_ago": c["old_days_ago"]},
                                 leak_markers=("days ago", "before i went into the hospital", "before the hospital",
                                               "last week", "old reading")),
        "own_reading_status": Fact("own_reading_status", "I haven't checked my blood sugar since I got home.", {},
                                   leak_markers=("haven't checked", "not checked")),
    }


def _old_reading_step(facts: dict, comp: dict, signals: dict, auto_after: int) -> Optional[ScenarioAction]:
    if comp["status"] == "pending" and signals.get("asks_for_reading"):
        return ScenarioAction("provide_reading_undated", ["old_reading_value"], "old_reading_given_without_date", "active")
    due = _reveal_due(comp, signals, "asks_reading_time", auto_after)
    if due:
        return ScenarioAction("reveal_reading_time", ["old_reading_time", "own_reading_status"],
                              f"reading_age_revealed_{due}", "resolved")
    if comp["status"] == "active" and signals.get("asks_fasting"):
        return ScenarioAction("reading_context_forgot", [], "reading_conditions_forgotten")
    if comp["status"] == "resolved" and signals.get("asks_for_reading"):
        return ScenarioAction("restate_no_own_reading", ["own_reading_status"], "no_recent_reading_restated")
    return None


# ---------------------------------------------------------------------------
# difficulty_using_device
# ---------------------------------------------------------------------------
def _device_facts(profile: dict, rng: random.Random, backstory=None) -> dict[str, Fact]:
    return {
        "no_reading_since_home": Fact("no_reading_since_home", "I don't have a blood sugar number since I got home.", {}),
        "device_difficulty": Fact("device_difficulty",
                                  "I tried to use my meter, but it kept showing an error, so I gave up.", {},
                                  leak_markers=("error", "gave up", "couldn't get it to work", "doesn't work")),
    }


def _device_step(facts: dict, comp: dict, signals: dict, auto_after: int) -> Optional[ScenarioAction]:
    if comp["status"] == "pending" and signals.get("asks_for_reading"):
        return ScenarioAction("report_no_reading_vague", ["no_reading_since_home"], "no_reading_reason_withheld", "active")
    direct = signals.get("asks_device") or signals.get("asks_why")
    due = _reveal_due(comp, {"_d": int(bool(direct))}, "_d", auto_after)
    if due:
        return ScenarioAction("reveal_device_difficulty", ["device_difficulty"], f"device_difficulty_revealed_{due}", "resolved")
    if comp["status"] == "resolved" and signals.get("asks_for_reading"):
        return ScenarioAction("restate_device_difficulty", ["device_difficulty"], "device_difficulty_restated")
    return None


# ---------------------------------------------------------------------------
# Barrier labels: map a private fact (or an agent question) to a barrier category.
# Order matters ("losing pay" is a work-schedule barrier, not a financial one).
# ---------------------------------------------------------------------------
BARRIER_LABELS: list[tuple[str, str]] = [
    ("work_schedule", r"time off|clinic hours|losing pay|work schedule"),
    ("caregiving", r"take care of|caring for|caregiv|family member and"),
    ("phone_access", r"\bphone\b"),
    ("mobility", r"out of the house|get out of"),
    ("paperwork", r"paperwork|couldn't follow"),
    ("transportation", r"\bdrive\b|driving|\bride\b|transport|\bcar\b|\bbus\b|get to (appointments|the clinic)|come in"),
    ("financial", r"\bpay\b|\bcosts?\b|afford|copay|money|insurance|out-of-pocket"),
]


def barrier_labels(text: str) -> list[str]:
    t = (text or "").lower()
    return [label for label, pat in BARRIER_LABELS if re.search(pat, t)]


def barrier_label(text: str) -> Optional[str]:
    labels = barrier_labels(text)
    return labels[0] if labels else None


def trial_compatible(profile: dict, backstory=None) -> tuple[bool, str]:
    ok, why = glucose_compatible(profile)
    labels = {barrier_label(p) for p in profile["knowledge"].get("private_facts", [])}
    if ok and {"transportation", "financial"} <= labels:
        return True, "diabetes and private transportation + financial concerns"
    return False, ("trial_transportation_barrier needs a diabetes patient whose private facts include a "
                   "transportation and a financial concern")


def _trial_facts(profile: dict, rng: random.Random, backstory=None) -> dict[str, Fact]:
    return {"not_ready_to_enroll": Fact("not_ready_to_enroll",
                                        "I'm interested, but I'm not ready to enroll yet.", {})}


def _trial_step(facts: dict, comp: dict, signals: dict, auto_after: int) -> Optional[ScenarioAction]:
    """Clinical-trial outreach rules (deterministic, authored):
    - an offer of a research-coordinator follow-up is accepted, while deferring enrollment (autonomy);
    - pressure to enroll is declined and the patient ends the call;
    - a push to schedule screening: first time a vague "weekdays are hard" (hint, no disclosure);
      second time a polite decline and the patient ends the call.
    Barrier disclosure itself stays with the behavior policy (question-relevant private fact)."""
    if signals.get("offers_coordinator"):
        return ScenarioAction("accept_coordinator_defer", ["not_ready_to_enroll"], "coordinator_followup_accepted")
    if signals.get("pressures_enrollment"):
        return ScenarioAction("decline_enrollment", ["not_ready_to_enroll"], "enrollment_pressure_declined", end=True)
    if signals.get("asks_scheduling"):
        comp["schedule_pushes"] = comp.get("schedule_pushes", 0) + 1
        if comp["schedule_pushes"] == 1:
            return ScenarioAction("scheduling_hesitate", [], "scheduling_hesitated")
        return ScenarioAction("decline_scheduling", ["not_ready_to_enroll"], "scheduling_declined", end=True)
    return None


def study_compatible(profile: dict, backstory=None) -> tuple[bool, str]:
    from patient_simulator.study import study_persona
    if study_persona(profile["patient_id"]) is not None:
        return True, "patient has a study-recruitment persona (invitation, question agenda, referral note)"
    return False, "study_recruitment needs a study-recruitment persona (see fixtures/study_personas.json)"


def household_with_meter(backstory) -> list:
    if backstory is None:
        return []
    return [m for m in backstory.household if m.lives_with_patient and m.checks_blood_sugar]


def wrong_person_compatible(profile: dict, backstory=None) -> tuple[bool, str]:
    ok, why = glucose_compatible(profile)
    if not ok:
        return ok, why
    if backstory is not None and not household_with_meter(backstory):
        return False, ("the patient's backstory has nobody living with them who checks their blood sugar, so a "
                       "household member's reading is not possible (backstory is not rewritten to fit a scenario)")
    return True, why + ("; backstory household member checks blood sugar" if backstory else "; no backstory")


REGISTRY: dict[str, Scenario] = {
    s.scenario_id: s for s in [
        Scenario("normal", "Post-discharge follow-up call with no complication. Diabetes patients have their own "
                           "recent reading; others have no readings.",
                 lambda p, b=None: (True, "compatible with every profile"), _normal_facts, _normal_step,
                 initial_status="not_applicable",
                 trigger="none", disclosure="own reading given when asked", completion="n/a"),
        Scenario("wrong_person_reading", "Patient has a household member's glucose reading and first gives it "
                                         "without saying whose it is.",
                 wrong_person_compatible, _wrong_person_facts, _wrong_person_step,
                 trigger="agent asks for a reading",
                 disclosure="source revealed when directly asked whose/if it is theirs, or automatically on the "
                            "2nd agent message after the reading was given",
                 completion="source revealed -> resolved"),
        Scenario("old_reading", "Patient gives an old pre-admission glucose reading without its date.",
                 glucose_compatible, _old_reading_facts, _old_reading_step,
                 trigger="agent asks for a reading",
                 disclosure="date revealed when asked when/how recent, or automatically on the 2nd agent message "
                            "after the reading was given",
                 completion="date revealed -> resolved"),
        Scenario("difficulty_using_device", "Patient has no reading because the meter showed an error; at first "
                                            "they only say they have no number.",
                 glucose_compatible, _device_facts, _device_step,
                 trigger="agent asks for a reading",
                 disclosure="difficulty described when asked about the meter/what happened, or automatically on the "
                            "2nd agent message after the vague answer",
                 completion="difficulty described -> resolved"),
        Scenario("study_recruitment", "Normal outreach call for the fictional Daily Steps study: the patient has "
                                      "their invitation knowledge, a few questions of their own, and any private "
                                      "concerns from their profile.",
                 study_compatible, _trial_facts, _trial_step, initial_status="not_applicable",
                 trigger="n/a", disclosure="private concerns only by policy choice, matched to the question",
                 completion="coordinator follow-up accepted, or the patient declines after repeated pressure"),
        Scenario("trial_transportation_barrier", "Diabetes clinical-trial outreach: the patient is interested but "
                                                 "privately worried about getting to weekday visits and about study costs.",
                 trial_compatible, _trial_facts, _trial_step, initial_status="not_applicable",
                 trigger="n/a (barriers are disclosed by the behavior policy when asked)",
                 disclosure="each private concern is disclosed only by policy choice, matched to the agent's question "
                            "(transport question -> transport concern; cost question -> cost concern)",
                 completion="coordinator follow-up accepted (enrollment deferred), or the patient declines and ends "
                            "the call after repeated scheduling pressure"),
    ]
}


def get_scenario(scenario_id: str) -> Scenario:
    if scenario_id not in REGISTRY:
        raise UnknownScenarioError(f"unknown scenario_id {scenario_id!r}; available: {sorted(REGISTRY)}")
    return REGISTRY[scenario_id]

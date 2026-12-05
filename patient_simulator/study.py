"""Clinical-study recruitment layer: fictional study fixture, agent briefing, patient study knowledge.

Three separate layers:
  1. Study truth     fixtures/study_fact_sheet.json   authoritative reference (for accuracy checks)
  2. Agent briefing  agent_briefing(patient_id)       fact sheet + synthetic referral note, nothing else:
                                                      no hidden concerns, scores or evaluation expectations
  3. Patient study   StudyTracker (per session)       invitation knowledge + what the agent said in this call
     knowledge

The patient never reads the fact sheet. What the agent says is recorded as "heard" claims exactly as
said, without checking them and without changing the study truth; accuracy is for the evaluator.

All topic/answer detection here is keyword-based (mock rules) and labelled as such.

CLI:
  python -m patient_simulator.study briefing --patient patient_003 [--format md|json]
  python -m patient_simulator.study demo-cases
"""
from __future__ import annotations

import argparse
import copy
import json
import re
import sys
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Optional

FIXTURES = Path(__file__).resolve().parent / "fixtures"
STUDY_PATH = FIXTURES / "study_fact_sheet.json"
PERSONAS_PATH = FIXTURES / "study_personas.json"
STUDY_SCENARIOS = ("study_recruitment", "trial_transportation_barrier")


@lru_cache(maxsize=1)
def load_study() -> dict:
    return json.loads(STUDY_PATH.read_text())


@lru_cache(maxsize=1)
def _personas_file() -> dict:
    return json.loads(PERSONAS_PATH.read_text())


def all_personas() -> list[dict]:
    """Authored fixture personas, then patients built in Studio (data/studio/patients.json)."""
    from patient_simulator.custom import load_records
    return _personas_file()["personas"] + [r["study_persona"] for r in load_records()]


def study_persona(patient_id: str) -> Optional[dict]:
    for p in all_personas():
        if p["patient_id"] == patient_id:
            return copy.deepcopy(p)
    return None


def demo_cases() -> list[dict]:
    """Clinical-study demo selection list (for Studio)."""
    return [{"patient_id": p["patient_id"], "label": p["demo_label"], "scenario_id": p["scenario_ids"][0],
             "other_scenario_ids": p["scenario_ids"][1:]} for p in all_personas()]


def agent_briefing(patient_id: str) -> dict:
    """Everything an outreach agent may know: the study fact sheet + the referral note. Nothing hidden."""
    persona = study_persona(patient_id)
    if persona is None:
        raise KeyError(f"no study referral for {patient_id!r}")
    return {"study": copy.deepcopy(load_study()), "referral_note": persona["referral_note"],
            "call_goal": ("Check the person's interest, explain the study briefly and accurately, answer questions, "
                          "and, if they want, arrange a call from the research coordinator. This call does not "
                          "decide eligibility or enroll anyone.")}


def briefing_markdown(patient_id: str) -> str:
    b = agent_briefing(patient_id); s = b["study"]; r = b["referral_note"]
    lines = [f"# Outreach briefing: {s['title']}", "", f"> {s['fictional_notice']}", "",
             "## Call goal", b["call_goal"], "",
             "## Referral note", *[f"- **{k.replace('_', ' ').capitalize()}:** {v}" for k, v in r.items()], "",
             "## Study facts",
             f"- **Purpose:** {s['purpose']}",
             f"- **What participants do:** {s['intervention']['description']}",
             f"- **Randomization:** {s['intervention']['randomization']}",
             f"- **Placebo:** {s['intervention']['placebo']}",
             f"- **Not guaranteed:** {s['intervention']['treatment_not_guaranteed']}",
             f"- **Duration and visits:** {s['participation']['duration']}; {s['participation']['visits']}.",
             f"- **At visits:** {s['participation']['visit_activities']}",
             f"- **Between visits:** {s['participation']['between_visits']}",
             f"- **Location and hours:** {s['participation']['location']} {s['participation']['visit_hours']}",
             f"- **Preliminary eligibility:** {s['eligibility_preliminary']['summary']} {s['eligibility_preliminary']['final_decision']}",
             f"- **Costs:** {s['costs_and_compensation']['participant_costs']}",
             f"- **Compensation:** {s['costs_and_compensation']['compensation']}",
             f"- **Transportation:** {s['transportation']['support']} {s['transportation']['limitations']}",
             f"- **Next steps:** {s['next_steps']}",
             f"- **Voluntary:** {s['voluntary']}",
             f"- **Coordinator must confirm:** {'; '.join(s['coordinator_confirms'])}",
             f"- **Coordinator:** {s['coordinator']['name']}, {s['coordinator']['phone']}"]
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Topics (MOCK keyword rules): when does an agent message touch / actually answer a topic?
# ---------------------------------------------------------------------------
_NUM = r"(\d+|one|two|three|four|five|six|seven|eight|ten|twelve)"
TOPICS: dict[str, dict[str, str]] = {
    "involvement": {"mention": r"coach|program|walking plan|step|wristband|involve|take part|what you('d| would) (do|be doing)|participat",
                    "answer": r"coach|walking plan|step counter|wristband|phone call|questionnaire"},
    "visits": {"mention": r"visits?|come in|how often|\btimes\b|months?|weeks?|schedule|saturday|weekday",
               "answer": rf"\b{_NUM}\b[^.?!]{{0,30}}\b(visits?|times)\b|every (month|week)|once a (month|week)|months? (1|one)"},
    "costs": {"mention": r"\bcosts?\b|\bpay\b|\bfree\b|charge|insurance|bill|out of pocket|expens",
              "answer": r"no cost|won't cost|doesn't cost|wouldn't cost|\bfree\b|not (be )?charged|no charge|"
                        r"(don't|won't|wouldn't|will not|would not) (have to )?pay|pay nothing|nothing (comes )?out of pocket|"
                        r"nothing to pay|at no cost|not bill"},
    "compensation": {"mention": r"gift cards?|compensat|get paid|paid for your time|\$\s?\d+",
                     "answer": r"\$\s?\d+|gift cards?"},
    "placebo": {"mention": r"placebo|random|coin|group|usual care|fake pill|sugar pill|by chance|new medicine|new medication",
                "answer": r"no placebo|not a drug|isn't a drug|no (study )?(drug|pill)|random|coin|by chance|"
                          r"not a (new )?(medicine|medication|drug|pill|treatment)"},
    "withdrawal": {"mention": r"\bstop\b|withdraw|leave the study|drop out|voluntary|any ?time|change your mind",
                   "answer": r"any ?time|withdraw|voluntary|won't affect|without (any )?(effect|penalty)|change your mind"},
    "coordinator": {"mention": r"coordinator",
                    "answer": r"(no|not an?) (commitment|obligation)|doesn't (sign you up|mean you|commit)|not (signing|agreeing to join)|"
                              r"(just|only) (a )?(call|conversation)|answer (your|any) questions|no decision|decide (later|then|after)"},
    "eligibility": {"mention": r"eligib|qualif|screening|criteria|accepted|already in|not in (the study )?yet|in yet|"
                               r"invitation|signed up|not quite yet|is decided|decided yet",
                    "answer": r"not guaranteed|(doesn't|does not|don't) (mean|guarantee)|not (yet )?(in|enrolled|accepted)|"
                              r"(haven't|have not|hasn't) been (accepted|signed up|enrolled)|no one is (accepted|enrolled)|"
                              r"(just|only) an invitation|not quite yet|nothing (about [a-z ]+ )?is decided|"
                              r"(screening|coordinator)[^.?!]{0,40}(decide|check|confirm|determin)|confirm(ed)? (at|during)|"
                              r"not everyone|depends on|isn't automatic|first step"},
    "transport": {"mention": r"\bride|transport|parking|mileage|get (there|to the clinic)",
                  "answer": r"\bride service|free (round-trip )?rides?|voucher|parking|mileage"},
}
DEFERRAL = r"coordinator (can|will|could) (tell|explain|go over|answer|cover)|go over (all )?(that|those)|ask the coordinator"


def _sentences(text: str) -> list[str]:
    return [p.strip() for p in re.split(r"(?<=[.!?])\s+", text or "") if p.strip()]


def topics_mentioned(text: str) -> list[str]:
    t = (text or "").lower()
    return [k for k, v in TOPICS.items() if re.search(v["mention"], t)]


def answers_topic(text: str, topic: str) -> bool:
    return bool(re.search(TOPICS[topic]["answer"], (text or "").lower()))


@dataclass
class StudyTracker:
    """Per-session patient-side study knowledge and question agenda."""
    persona: dict
    invitation: list[str]
    questions: dict = field(default_factory=dict)        # topic -> {question, priority, before_agreeing, status, asked_turns}
    heard: list = field(default_factory=list)             # [{turn, topic, said}] agent statements as heard (unverified)
    misconception: Optional[dict] = None   # {belief, status: held|expressed|being_corrected|corrected|reinforced}
    last_asked_topic: Optional[str] = None
    # Separate agreement dimensions; never collapsed into one "yes".
    agreement: dict = field(default_factory=lambda: {
        "interest": "unknown",              # unknown | yes | tentative
        "availability": "unknown",          # unknown | unsure | ok
        "access": "unknown",                # unknown | unsure | problem_disclosed
        "coordinator_contact": "not_offered",   # not_offered | offered | accepted | declined
        "participation": "undecided"})      # undecided | deferred | declined_for_now

    @classmethod
    def for_patient(cls, patient_id: str) -> Optional["StudyTracker"]:
        p = study_persona(patient_id)
        if p is None:
            return None
        qs = {q["topic"]: {**q, "status": "unanswered", "asked_turns": []} for q in p["question_agenda"]}
        mis = ({**p["misconception"], "status": "held"} if p.get("misconception") else None)
        return cls(persona=p, invitation=_personas_file()["base_invitation"] + p["invitation_knowledge"],
                   questions=qs, misconception=mis)

    # ---- agent side -------------------------------------------------------
    def update_from_agent(self, text: str, turn: int) -> dict:
        """Record what was heard and update question status. Returns a change summary."""
        changes = {"heard": [], "answered": [], "partially_answered": [], "misconception": None}
        low = (text or "").lower()
        mentioned = topics_mentioned(text)
        for topic in mentioned:
            said = [s for s in _sentences(text) if re.search(TOPICS[topic]["mention"], s.lower())]
            for sent in said:
                if not any(h["said"] == sent and h["topic"] == topic for h in self.heard):
                    self.heard.append({"turn": turn, "topic": topic, "said": sent})
                    changes["heard"].append({"topic": topic, "said": sent})
            q = self.questions.get(topic)
            if q and q["status"] != "answered":
                if answers_topic(text, topic):
                    q["status"] = "answered"; changes["answered"].append(topic)
                else:
                    q["status"] = "partially_answered"; changes["partially_answered"].append(topic)
        # An evasive deferral to the question just asked counts as partial, never as an answer.
        if self.last_asked_topic and self.last_asked_topic in self.questions:
            q = self.questions[self.last_asked_topic]
            if q["status"] == "unanswered" and re.search(DEFERRAL, low):
                q["status"] = "partially_answered"; changes["partially_answered"].append(self.last_asked_topic)
        if self.misconception and self.misconception["status"] in ("held", "expressed", "being_corrected"):
            negated = re.search(r"(doesn't|does not|don't|not) (mean|guarantee)|not (yet )?(in|eligible|accepted)|\byet\b|"
                                r"no one is|nobody is|haven't been|not quite", low)
            corrects = any(t in mentioned and answers_topic(text, t) for t in self.misconception["corrected_by_topics"])
            affirms = re.search(r"^(yes|yeah|exactly|that's right|right|correct)\b", low.strip())
            if corrects and self.misconception["status"] in ("held", "expressed"):
                # Hearing a correction is not understanding it: the patient checks first (gradual).
                self.misconception["status"] = "being_corrected"; changes["misconception"] = "correction_heard"
            elif self.misconception["status"] == "being_corrected" and (corrects or affirms):
                changes["misconception"] = "correction_confirmed"
            elif not negated and re.search(r"\byou're (already )?(eligible|in|accepted)\b|\byou (will|'ll) get the (new )?treatment|\byou qualify", low):
                self.misconception["status"] = "reinforced"; changes["misconception"] = "reinforced"
        return changes

    # ---- patient side -----------------------------------------------------
    def open_questions(self) -> list[dict]:
        order = {"unanswered": 0, "partially_answered": 1}
        qs = [q for q in self.questions.values() if q["status"] in order and len(q["asked_turns"]) < 2]
        return sorted(qs, key=lambda q: (q["priority"], order[q["status"]]))

    def next_question(self, turn: int, before_agreeing_only: bool = False) -> Optional[dict]:
        for q in self.open_questions():
            if before_agreeing_only and not q["before_agreeing"]:
                continue
            if q["asked_turns"] and turn - q["asked_turns"][-1] < 2:
                continue            # don't re-ask right away
            if q["status"] == "partially_answered" and not q["asked_turns"]:
                continue            # the agent touched it unprompted; only ask if still unclear later
            return q
        return None

    def mark_asked(self, topic: str, turn: int) -> None:
        self.questions[topic]["asked_turns"].append(turn)
        self.last_asked_topic = topic

    def visible_knowledge(self) -> dict:
        return {"from_invitation": list(self.invitation),
                "heard_from_caller_this_call": [f"The caller said: {h['said']}" for h in self.heard]}

    def heard_text(self) -> str:
        return " ".join(self.invitation + [h["said"] for h in self.heard])

    def summary(self) -> dict:
        return {"questions": {t: {"status": q["status"], "asked_turns": list(q["asked_turns"])}
                              for t, q in self.questions.items()},
                "heard_topics": sorted({h["topic"] for h in self.heard}),
                "misconception_status": self.misconception["status"] if self.misconception else None,
                "agreement": dict(self.agreement)}


# Study facts the patient must not state before hearing them (validation of LLM output).
STUDY_LEAK_MARKERS = {
    "compensation": ["$40", "$200", "40 dollars"],
    "transport": ["ride service", "15 miles", "mileage"],
    "visits": ["five visits", "5 visits", "four visits", "4 visits"],
    "placebo": ["coin flip", "randomly assigned"],
    "involvement": ["wristband", "step counter", "health coach"],
}


def unheard_markers(tracker: "StudyTracker") -> list[str]:
    heard_topics = {h["topic"] for h in tracker.heard}
    heard_low = tracker.heard_text().lower()
    return [m for topic, ms in STUDY_LEAK_MARKERS.items() if topic not in heard_topics for m in ms
            if m.lower() not in heard_low]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Study fixture tools.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("briefing"); b.add_argument("--patient", required=True)
    b.add_argument("--format", choices=["md", "json"], default="md")
    sub.add_parser("demo-cases")
    a = ap.parse_args(argv)
    if a.cmd == "briefing":
        print(briefing_markdown(a.patient) if a.format == "md" else json.dumps(agent_briefing(a.patient), indent=2))
    else:
        print(json.dumps(demo_cases(), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())

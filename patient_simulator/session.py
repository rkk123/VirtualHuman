"""In-memory patient sessions and the one-reply-per-call responder.

Per call (`reply`):
  1. record the agent message; compute signals (mock keyword rules)
  2. update state from what the agent said (bounded heuristics, below)
  3. complication rules (scenario.step) may force an action
  4. otherwise the agent closing forces end_conversation, else the stochastic
     behavior policy (population.behavior_policy) samples an action with the
     session RNG (which advances across turns)
  5. realize the utterance (template; optional LLM with validation/fallback)
  6. update state/history/disclosures; return {utterance, ended, debug}

State update heuristics (AUTHORED, uncalibrated; all values clamped to [0, 1]):
  agent acknowledges a concern      trust +0.05, distress -0.05
  agent asks open/barrier question  trust +0.02
  agent uses jargon                 understanding -0.05, distress +0.03
  agent checks understanding/teachback  understanding +0.05
  patient discloses a private fact  trust +0.03
  patient expresses frustration     trust -0.05, distress +0.05
  patient asks clarification and the next agent message has no jargon: understanding +0.05
"""
from __future__ import annotations

import copy
import itertools
import re
import json
import random
import threading
from dataclasses import dataclass, field
from typing import Any, Optional

from population import behavior_policy as BP

from patient_simulator import realize as R
from patient_simulator.config import SimulatorConfig, get_config
from patient_simulator.backstory import Backstory, load_backstory
from patient_simulator.registry import get_patient
from patient_simulator.study import STUDY_SCENARIOS, StudyTracker, topics_mentioned, unheard_markers
from patient_simulator.tuning import resolve_tuning
from patient_simulator.scenarios import (IncompatibleScenarioError, Scenario, ScenarioAction, barrier_label,
                                         barrier_labels, get_scenario, scenario_signals)


class UnknownSessionError(KeyError):
    pass


class SessionEndedError(RuntimeError):
    pass


def _clamp(x: float) -> float:
    return max(0.0, min(1.0, round(x, 4)))


@dataclass
class PatientSession:
    session_id: str
    patient_id: str
    scenario: Scenario
    seed: int
    config: SimulatorConfig
    profile_json: str                 # immutable canonical copy of the profile
    profile: dict                     # working copy (never mutated; checked against profile_json in tests)
    conversational: dict
    facts: dict                       # scenario facts, separate from the profile
    rng: random.Random
    state: dict
    history: list = field(default_factory=list)
    disclosed_fact_ids: list = field(default_factory=list)
    complication: dict = field(default_factory=dict)
    ended: bool = False
    end_reason: Optional[str] = None
    used_phrases: set = field(default_factory=set)
    patient_turns: int = 0
    last_patient_action: Optional[str] = None
    ignored_cues: int = 0     # hints or questions the caller moved past without addressing (study calls)
    tuning: dict = field(default_factory=dict)   # resolved patient_simulator.tuning values for this session
    med_status: str = "taking"           # session-level authored fact: "taking" | "unsure"
    plan: list = field(default_factory=list)   # what the patient took away from the call (for teach-back)
    backstory: Optional[Backstory] = None      # persistent fiction snapshot (never modified in a session)
    study: Optional[StudyTracker] = None       # patient-side study knowledge + question agenda (study scenarios)
    events: list = field(default_factory=list) # structured patient events emitted so far


_sessions: dict[str, PatientSession] = {}
_lock = threading.Lock()
_counter = itertools.count(1)


def _private_fact_id(i: int) -> str:
    return f"private_fact_{i}"


def start(patient_id: str, scenario_id: str = "normal", seed: int = 0) -> str:
    scenario = get_scenario(scenario_id)
    rec = get_patient(patient_id)                    # raises UnknownPatientError
    profile = rec["profile"]
    backstory = load_backstory(patient_id)          # persistent fiction, may be None
    ok, why = scenario.compatible(profile, backstory)
    if not ok:
        raise IncompatibleScenarioError(f"{scenario_id!r} is not compatible with {patient_id!r}: {why}")
    cfg = get_config()
    # Reply RNG depends on (seed, patient) only, so normal and complication runs of the same patient behave
    # identically until the complication triggers. Scenario facts use their own stream.
    rng = random.Random(BP.run_seed(seed, patient_id))
    facts = scenario.init_facts(profile, random.Random(BP.run_seed(seed, f"{patient_id}:facts:{scenario_id}")), backstory)
    # Session-level authored fact, independent of traits: is the patient unsure how to take their medications?
    # Drawn from its own stream (30% unsure); established at start, never changed.
    med_status = "unsure" if random.Random(BP.run_seed(seed, f"{patient_id}:medstatus")).random() < 0.3 else "taking"
    with _lock:
        sid = f"ps-{next(_counter):05d}-{patient_id}-{scenario_id}"
        _sessions[sid] = PatientSession(
            session_id=sid, patient_id=patient_id, scenario=scenario, seed=seed, config=cfg,
            profile_json=json.dumps(profile, sort_keys=True), profile=profile,
            conversational=dict(rec.get("conversational") or {}), facts=facts, rng=rng,
            state=BP.initial_state(profile), med_status=med_status, backstory=backstory,
            study=(study := StudyTracker.for_patient(patient_id) if scenario_id in STUDY_SCENARIOS else None),
            tuning=resolve_tuning(study.persona.get("tuning") if study else None, cfg.tuning),
            complication={"status": scenario.initial_status, "agent_msgs_since_trigger": 0,
                          "events": [], "disclosed": []},
        )
    return sid


def get(session_id: str) -> PatientSession:
    with _lock:
        if session_id not in _sessions:
            raise UnknownSessionError(f"unknown session_id {session_id!r}")
        return _sessions[session_id]


def end(session_id: str) -> bool:
    """Remove a session from memory. Returns True if it existed."""
    with _lock:
        return _sessions.pop(session_id, None) is not None


def cleanup(finished_only: bool = True) -> int:
    """Remove finished sessions (or all). Returns the number removed."""
    with _lock:
        ids = [k for k, s in _sessions.items() if s.ended or not finished_only]
        for k in ids:
            del _sessions[k]
        return len(ids)


def active_count() -> int:
    with _lock:
        return len(_sessions)


# ---------------------------------------------------------------------------
# Responder
# ---------------------------------------------------------------------------
def _update_from_agent(s: PatientSession, sig: dict) -> None:
    st = s.state
    if sig.get("acknowledges_concern"):
        st["trust"] = _clamp(st["trust"] + 0.05)
        st["distress"] = _clamp(st["distress"] - 0.05)
    if sig.get("open_question") or sig.get("asks_about_barriers"):
        st["trust"] = _clamp(st["trust"] + 0.02)
    if sig.get("jargon"):
        st["understanding"] = _clamp(st["understanding"] - 0.05)
        st["distress"] = _clamp(st["distress"] + 0.03)
    elif s.last_patient_action in ("ask_clarification", "express_uncertainty"):
        st["understanding"] = _clamp(st["understanding"] + 0.05)
    if sig.get("checks_understanding") or sig.get("asks_teachback"):
        st["understanding"] = _clamp(st["understanding"] + 0.05)


def _update_from_patient(s: PatientSession, action: str) -> None:
    st = s.state
    if action == "disclose_concern":
        st["trust"] = _clamp(st["trust"] + 0.03)
    if action == "express_frustration":
        st["trust"] = _clamp(st["trust"] - 0.05)
        st["distress"] = _clamp(st["distress"] + 0.05)


def _withheld_markers(s: PatientSession, released_ids: set[str]) -> list[str]:
    markers: list[str] = []
    for fid, f in s.facts.items():
        if fid not in s.disclosed_fact_ids and fid not in released_ids:
            markers.extend(f.leak_markers)
    for i, txt in enumerate(s.profile["knowledge"].get("private_facts", [])):
        if _private_fact_id(i) not in s.disclosed_fact_ids and _private_fact_id(i) not in released_ids:
            markers.append(txt.rstrip("."))
    return markers


def _policy(s: PatientSession, sig: dict, agent_message: str, act: str, follow_up: Optional[str] = None):
    """Sample a policy action restricted to replies that fit the kind of agent turn.

    Coherence rules (AUTHORED): interruptions (tangent, distraction, asking for a human, frustration,
    hanging up) get -1.0 on their logit; a non-answer action is never repeated on consecutive turns.
    """
    msg = follow_up if follow_up is not None else agent_message
    offsets = {a: -1.0 for a in R.INTERRUPTIONS}
    allowed = set(R.ALLOWED_BY_ACT.get(act, R.ALLOWED_BY_ACT["question"]))
    if act in ("question", "statement") and R.topic_of(msg) != "feeling":
        allowed.discard("seek_reassurance")   # worry fits "how are you", not other questions or explanations
    # Asking for clarification needs a reason: jargon, a long or multi-part message, or low literacy
    # facing a longer message. Plain, short questions get answered.
    words = len(re.findall(r"\w+", msg))
    lit = s.profile["behavior"].get("health_literacy_proxy")
    lit = 0.5 if lit is None else lit
    n_questions = re.sub(r"\b(is this|am i speaking (with|to)) [\w' ]{1,30}\?", "", msg, flags=re.I).count("?")
    warranted = bool(sig.get("jargon")) or n_questions >= 2 or words > 50 or (lit < 0.35 and words > 30)
    if not warranted:
        allowed.discard("ask_clarification")
    if re.search(r"good time|few minutes|free to talk|is now (okay|ok|good)", msg.lower()):
        allowed &= {"answer_directly", "provide_incomplete_information"}
    topic = R.topic_of(msg)
    # Barrier disclosure answers questions about getting to care (or follows an acknowledgment),
    # not "how are you feeling" or a medication/reading question.
    if not (topic in ("barrier", "followup") or sig.get("acknowledges_concern") or sig.get("asks_about_barriers")):
        allowed.discard("disclose_concern")
    # A gentle follow-up to the patient's own hint is what earns the real reason (AUTHORED): asking about
    # difficulties after "I'd have to see" makes disclosure much more likely than an out-of-the-blue question.
    if s.study and ((sig.get("asks_about_barriers") and "?" in msg) or sig.get("acknowledges_concern")):
        T = s.tuning
        hinted = any(t.get("role") == "patient" and t.get("action") in _HINTS for t in s.history)
        if hinted:
            offsets["disclose_concern"] = offsets.get("disclose_concern", 0.0) + \
                (T["hint_followup_boost"] if s.last_patient_action in _HINTS else T["later_followup_boost"])
    # Frustration needs a cause: jargon, earlier confusion, or the agent repeating itself.
    agent_turns = [t["text"] for t in s.history if t.get("role") == "agent"]
    repeated = len(agent_turns) >= 2 and agent_turns[-1] == agent_turns[-2]
    confused_before = any(t.get("action") in ("ask_clarification", "express_uncertainty", "forget_detail")
                          for t in s.history if t.get("role") == "patient")
    if not (sig.get("jargon") or repeated or confused_before):
        allowed.discard("express_frustration")
    offsets["change_subject"] = offsets.get("change_subject", 0.0) - 1.0
    offsets["become_distracted"] = offsets.get("become_distracted", 0.0) - 1.0
    if act == "question" and R.topic_of(msg) not in ("medication", "followup", "teachback"):
        allowed.discard("forget_detail")      # forgetting fits questions about details from the hospital stay
    # Disclosing a (different) concern again is not repetition; other non-answers never come back to back.
    if s.last_patient_action and s.last_patient_action != "disclose_concern" and \
            (s.last_patient_action not in R.ANSWERS or s.last_patient_action == "ask_clarification"):
        offsets[s.last_patient_action] = offsets.get(s.last_patient_action, 0.0) - 6.0
    # Each interruption at most once per call (in practice): earlier use makes it very unlikely.
    used_before = {t.get("action") for t in s.history if t.get("role") == "patient"} | \
                  {t.get("secondary_action") for t in s.history if t.get("role") == "patient"}
    for a in R.INTERRUPTIONS & used_before:
        offsets[a] = offsets.get(a, 0.0) - 6.0
    state_for_policy = {**s.state, "disclosed_facts": list(s.state["disclosed_facts"])}
    return BP.decide(s.profile, state_for_policy, s.history[:-1], msg, s.rng, signals=sig,
                     conversational=s.conversational,
                     config=BP.PolicyConfig(temperature=s.config.policy_temperature),
                     allowed_actions=allowed, logit_offsets=offsets)


_HINTS = ("hedge_feasibility", "scheduling_hesitate")
_INVITES_QUESTIONS = re.compile(r"any (other )?questions|questions (for me|about)|anything (else )?(you'd like|you want|i can) "
                                r"(to know|answer|help)|what would you like to know|happy to answer|what questions")
_STUDY_TOUCH = re.compile(r"study|trial|program|research|interested|eligib|treatment|letter")
_ENGINE = {"check_understanding": "ask_clarification", "hedge_feasibility": "answer",
           "ask_study_question": "ask_clarification", "express_misconception": "answer",
           "restate_understanding": "confirm_understanding", "accept_coordinator": "answer",
           "accept_coordinator_defer": "answer", "no_more_questions": "answer",
           "question_claim": "ask_clarification", "reask_question": "ask_clarification",
           "decline_coordinator_for_now": "answer"}
# A caller claim that contradicts what the patient knows from the invitation ("you're already in", "you'll get
# the new treatment"). Patients who don't hold that belief question it instead of agreeing.
_SURPRISING_CLAIM = re.compile(
    r"you('re| are) (already |now |all )?(in the study|in the program|enrolled|accepted|eligible|signed up|qualified)|"
    r"you('ll| will) (definitely )?(get|receive|be getting|start) (the |a |that )?new (treatment|medicine|medication|drug|pill)")


def _study_rule(s: PatientSession, sig: dict, agent_message: str, changes: dict, turn: int):
    """Deterministic study-recruitment rules (authored). Returns (action, topic) or None."""
    st = s.study
    low = agent_message.lower()
    mis = st.misconception
    if mis and changes.get("misconception") == "correction_heard":
        return "check_understanding", "eligibility"          # gradual: check before restating
    if mis and changes.get("misconception") == "correction_confirmed":
        return "restate_understanding", "eligibility"
    if mis and mis["status"] == "held" and _STUDY_TOUCH.search(low) and not re.search(r"good time|few minutes", low):
        return "express_misconception", "eligibility"
    claim = _SURPRISING_CLAIM.search(low)
    believes = mis and mis["status"] in ("held", "expressed", "reinforced")
    questioned = sum(1 for t in s.history if t.get("role") == "patient" and t.get("action") == "question_claim")
    if claim and not believes and questioned < s.tuning["max_claim_questions"]:
        return "question_claim", ("involvement" if re.search(r"new (treatment|medicine|medication|drug|pill)", claim.group(0))
                                  else "eligibility")
    if sig.get("offers_coordinator"):
        q = st.next_question(turn, before_agreeing_only=True)
        if q:
            return "ask_study_question", q["topic"]
        # A patient whose hints or questions were passed over is less ready to agree to a follow-up call (AUTHORED).
        if s.ignored_cues and s.rng.random() < min(s.tuning["decline_max"],
                                                   s.tuning["decline_per_ignored_cue"] * s.ignored_cues):
            return "decline_coordinator_for_now", "coordinator"
        defer = st.persona.get("disposition") == "accept_followup_defer_enrollment"
        return ("accept_coordinator_defer" if defer else "accept_coordinator"), "coordinator"
    # The caller moved on without answering the question the patient just asked: ask it again, once.
    lq = st.questions.get(st.last_asked_topic) if st.last_asked_topic else None
    if (lq and lq["status"] == "unanswered" and len(lq["asked_turns"]) == 1 and lq["asked_turns"][-1] == turn - 1
            and st.last_asked_topic not in changes.get("answered", []) + changes.get("partially_answered", [])
            and (not low.rstrip().endswith("?") or _INVITES_QUESTIONS.search(low))):
        s.state["trust"] = max(0.0, s.state["trust"] - s.tuning["reask_trust_cost"])   # being ignored costs trust
        s.ignored_cues += 1
        return "reask_question", st.last_asked_topic
    if _INVITES_QUESTIONS.search(low):
        q = st.next_question(turn)
        return ("ask_study_question", q["topic"]) if q else ("no_more_questions", None)
    if st.last_asked_topic and st.last_asked_topic in changes.get("answered", []):
        q = st.questions.get(st.last_asked_topic)
        if q and q["priority"] == 1 and s.rng.random() < s.tuning["restate_after_answer"]:   # occasional
            return "restate_understanding", st.last_asked_topic
    return None


def _backstory_for_turn(s: PatientSession, released_ids: set) -> Optional[dict]:
    """Public backstory always; a private detail only once its linked private fact is disclosed/released."""
    if not (s.backstory and s.config.use_backstory):
        return None
    allowed = {i for i in range(len(s.profile["knowledge"].get("private_facts", [])))
               if _private_fact_id(i) in s.disclosed_fact_ids or _private_fact_id(i) in released_ids}
    view = s.backstory.public_view()
    view["now_shareable_private_details"] = s.backstory.permitted_private(allowed)
    return view


_CAUTION = {"transportation": "whether getting to visits would work for you", "financial": "money and costs",
            "work_schedule": "whether visit times fit your work", "caregiving": "being away from home",
            "phone_access": "phone calls", "mobility": "getting out of the house", "paperwork": "paperwork"}


def _compact_background(s: PatientSession, released_ids: set) -> Optional[dict]:
    """Optional context only: who they live with and how they talk. No biography prose to recite."""
    full = _backstory_for_turn(s, released_ids)
    if not full:
        return None
    said = " ".join(t["text"] for t in s.history if t.get("role") == "patient").lower()
    # A household member already mentioned in this call is left out, so they aren't brought up again and again.
    return {"living_situation": full["living_situation"],
            "household": [{"relation": h["relation"], "name": h["name"]} for h in full["household"]
                          if h["name"].lower() not in said],
            "communication_style": full["communication_style"],
            "style_examples_not_to_copy": full["example_utterances"],
            "now_shareable_private_details": full["now_shareable_private_details"]}


def _turn_context(s: PatientSession, agent_message: str, ctx: dict) -> dict:
    """Compact structured grounding for the latest exchange (not chain-of-thought)."""
    st = s.study
    out: dict = {}
    if st:
        last = st.last_asked_topic
        q = st.questions.get(last) if last else None
        if q and q["status"] == "answered" and q["asked_turns"] and q["asked_turns"][-1] == s.patient_turns:
            out["caller_just"] = f"answered your question about {last}"
        elif q and q["asked_turns"] and q["asked_turns"][-1] == s.patient_turns:
            out["caller_just"] = f"did not really answer your question about {last}"
        heard_now = [h["said"] for h in st.heard if h["turn"] == s.patient_turns + 1]
        if heard_now:
            out["new_information"] = heard_now[:2]
        pending = [x for x in st.questions.values() if x["asked_turns"] and x["status"] != "answered"]
        if pending:
            out["your_unresolved_question"] = sorted(pending, key=lambda x: x["priority"])[0]["question"]
        if ctx.get("hedge_label"):
            out["conflict"] = "this touches a practical difficulty you haven't mentioned"
        mis = st.misconception
        if mis and mis["status"] in ("expressed", "being_corrected") and heard_now:
            out["conflict"] = f"this doesn't match what you believed: {mis['belief']}"
        out["agreement_so_far"] = dict(st.agreement)
    if "caller_just" not in out:
        q = R.focus_text(agent_message)
        out["caller_just"] = f"asked: {q}" if q.endswith("?") else "told you something"
    return out


def _turn_plan(s: PatientSession, action: str, secondary: Optional[str], draft: str, permitted: list,
               released_ids: set, agent_message: str, ctx: dict) -> tuple[dict, list]:
    """What the response generator may use this turn. Withheld facts are not included."""
    know = s.profile["knowledge"]
    intent = R.INTENT_TEXT.get(action, action)
    if action == "answer_directly" and ctx.get("act") == "statement":
        intent = "Acknowledge briefly, in a few words. Do not repeat any of the details the caller just gave."
    plan = {
        "turn_context": _turn_context(s, agent_message, ctx),
        "your_intent": intent,
        "then_also": R.INTENT_TEXT.get(secondary) if secondary else None,
        "question_to_ask": ctx.get("study_question") if {"ask_study_question", "reask_question"} & {action, secondary} else None,
        "your_belief": (s.study.misconception["belief"] if s.study and s.study.misconception
                        and s.study.misconception["status"] in ("held", "expressed", "reinforced") else None),
        "fallback_wording_do_not_copy": draft,
        "what_you_know": know.get("known_facts", []) + [f"Unsure: {u}" for u in know.get("uncertain_facts", [])],
        "study_knowledge": s.study.visible_knowledge() if s.study else None,
        "you_may_now_share": permitted,
        # Topic-level caution for undisclosed private concerns (no content), so the reply doesn't contradict them.
        "stay_noncommittal_about": sorted({_CAUTION.get(barrier_label(f), "practical arrangements")
                                           for i, f in enumerate(know.get("private_facts", []))
                                           if _private_fact_id(i) not in s.disclosed_fact_ids
                                           and _private_fact_id(i) not in released_ids}),
        "how_you_feel": R.state_words(s.state),
        "style": R.persona_cues(s.profile, s.conversational),
        "background": _compact_background(s, released_ids),
        "conversation_so_far": [{"role": t["role"], "text": t["text"]} for t in s.history[-10:-1]],
        "caller_just_said": agent_message,
    }
    plan = {k: v for k, v in plan.items() if v not in (None, [], "")}
    allowed = [draft, json.dumps(plan.get("what_you_know", [])), json.dumps(plan.get("study_knowledge") or {}),
               json.dumps(plan.get("background") or {})] + permitted
    return plan, allowed


def _planned_events(s: PatientSession, action: str, secondary: Optional[str], topic: Optional[str],
                    released_ids: set, turn: int) -> list:
    ev = []
    acts = {action, secondary}
    if acts & {"ask_study_question", "reask_question"}:
        ev.append({"type": "study_question_asked", "topic": topic, "turn": turn})
    if "question_claim" in acts:
        ev.append({"type": "patient_questioned_claim", "topic": topic, "turn": turn})
    for i in sorted(released_ids):
        if i.startswith("private_fact_") and i not in s.disclosed_fact_ids:
            ev.append({"type": "concern_disclosed", "topic": barrier_label(
                s.profile["knowledge"]["private_facts"][int(i.split("_")[-1])]), "turn": turn})
    if "express_misconception" in acts:
        ev.append({"type": "misconception_expressed", "topic": "eligibility", "turn": turn})
    if "restate_understanding" in acts:
        ev.append({"type": "patient_restated_understanding", "topic": topic, "turn": turn})
    if acts & {"accept_coordinator", "accept_coordinator_defer"}:
        ev.append({"type": "coordinator_followup_accepted", "turn": turn})
    if acts & {"accept_coordinator_defer", "decline_enrollment", "decline_coordinator_for_now"}:
        ev.append({"type": "enrollment_deferred", "turn": turn})
    if "decline_scheduling" in acts:
        ev.append({"type": "scheduling_pressure_declined", "turn": turn})
    return ev


def reply(session_id: str, agent_message: str) -> dict[str, Any]:
    s = get(session_id)
    if s.ended:
        raise SessionEndedError(f"session {session_id!r} has ended ({s.end_reason}); start a new session")
    if not isinstance(agent_message, str):
        raise TypeError("agent_message must be a string")

    s.history.append({"role": "agent", "text": agent_message})
    sig = {**BP.classify_agent_message(agent_message), **scenario_signals(agent_message)}
    sig["on_other_topic"] = int(R.topic_of(agent_message) in ("medication", "feeling") or bool(sig.get("asks_for_reading")))
    act = "closing" if sig.get("closing") else R.act_of(agent_message)
    # Did the caller pick up the patient's hint ("I'd have to see", "weekdays are hard")? Ignoring it is remembered.
    if s.study and s.last_patient_action in _HINTS and not sig.get("closing"):
        if not (sig.get("asks_about_barriers") or sig.get("acknowledges_concern") or barrier_labels(agent_message)):
            s.ignored_cues += 1
    _update_from_agent(s, sig)
    comp = s.complication
    if comp["status"] == "active":
        comp["agent_msgs_since_trigger"] += 1

    turn = s.patient_turns + 1
    changes = s.study.update_from_agent(agent_message, turn) if s.study else {}
    # A re-asked question that finally gets answered is forgiven.
    for t_ in changes.get("answered", []) if s.study else []:
        if len(s.study.questions.get(t_, {}).get("asked_turns", [])) >= 2 and s.ignored_cues:
            s.ignored_cues -= 1
    study_action = study_topic = None
    if s.study and not sig.get("closing"):
        r_ = _study_rule(s, sig, agent_message, changes, turn)
        if r_:
            study_action, study_topic = r_

    # 3. study rules, complication rules (deterministic), 4. closing rule, else policy
    action_source = "policy"
    policy_top = None
    target_fact = None
    released: dict[str, Any] = {}
    sa: Optional[ScenarioAction] = (None if study_action else
                                    s.scenario.step(s.facts, comp, sig, s.config.auto_reveal_after))
    close_after = False
    if sa and sig.get("closing"):
        if sa.new_status is None:
            sa = None                     # repeats/restatements never block the agent's goodbye
        else:
            close_after = True            # a first trigger/reveal on a goodbye: say it, then end
    if study_action:
        action, action_source, engine_action = study_action, "study_rule", _ENGINE.get(study_action, "answer")
    elif sa:
        action, action_source = sa.action, "scenario_rule"
        released = {fid: s.facts[fid] for fid in sa.fact_ids}
        comp["events"].append(sa.event)
        if sa.new_status:
            comp["status"] = sa.new_status
            if sa.new_status == "active":
                comp["agent_msgs_since_trigger"] = 0
        engine_action = "answer"
    elif sig.get("closing"):
        action, action_source, engine_action = "end_conversation", "closing_rule", "end"
    else:
        dec = _policy(s, sig, agent_message, act)
        action, engine_action, target_fact = dec.action, dec.engine_action, dec.target_fact
        policy_top = {a: round(p, 3) for a, p in sorted(dec.distribution.items(), key=lambda x: -x[1])[:3]}

    # Automatic (not directly asked) reveals are added before a normal reply to what the agent actually said.
    secondary = None
    if sa and sa.event.endswith("_auto") and not sig.get("closing"):
        dec = _policy(s, sig, "", "question" if act in ("statement", "permission") else act, follow_up=agent_message)
        if dec.action != "end_conversation":
            secondary = dec.action
            target_fact = dec.target_fact
            engine_action = dec.engine_action
            policy_top = {a: round(p, 3) for a, p in sorted(dec.distribution.items(), key=lambda x: -x[1])[:3]}

    # A private practical barrier shapes the reply before it is disclosed: no confident "that works".
    hedge_label = None
    if s.study and action_source == "policy" and action in ("answer_directly", "agree_without_understanding"):
        low_msg = agent_message.lower()
        about_contact = re.search(r"(call|reach|contact) you|to reach you|best time|good time|"
                                  r"(jordan|coordinator|they|them)[^.?!]{0,30}\b(call|reach|ring)|time (for|to) (a )?call", low_msg)
        logistics = (not about_contact) and re.search(r"\b\d+ visits?\b|\b(five|four|5|4) visits\b|weekdays?|between \d+ and \d+|saturday|"
                              r"come in|would (that|those|weekdays?|mornings?) work|can you (make|get)|work for you", low_msg)
        n_hedges = sum(1 for t in s.history if t.get("role") == "patient" and t.get("action") == "hedge_feasibility")
        feas = bool(logistics) and not re.search(r"\bcost|gift card|\$\d", low_msg) \
            and n_hedges < s.tuning["max_hedges"] and s.last_patient_action != "hedge_feasibility"
        undisclosed = [barrier_label(f) for i, f in enumerate(s.profile["knowledge"].get("private_facts", []))
                       if _private_fact_id(i) not in s.disclosed_fact_ids]
        hedge_label = next((l for l in undisclosed if l in ("transportation", "work_schedule", "caregiving")), None)
        if feas and hedge_label:
            action, action_source = "hedge_feasibility", "study_rule"
        else:
            hedge_label = None

    # Mixed reply: after a plain answer, a study patient sometimes asks one of their own questions back.
    if (s.study and not secondary and action_source in ("policy", "study_rule") and not sig.get("closing")
            and action in ("answer_directly", "provide_incomplete_information", "hedge_feasibility")
            and action in ("answer_directly", "provide_incomplete_information", "agree_without_understanding",
                           "hedge_feasibility")
            and s.last_patient_action != "ask_study_question" and s.study.heard):   # only once the study is being explained
        q = s.study.next_question(turn)
        p_ask = s.tuning["ask_back_after_statement"] if act == "statement" else s.tuning["ask_back_otherwise"]
        if q and s.rng.random() < p_ask:
            secondary, study_topic = "ask_study_question", q["topic"]

    # Disclose the private concern that matches the question (cost question -> cost concern), else the first one.
    if target_fact:
        wanted = set(barrier_labels(agent_message))
        undisclosed = [f for f in s.profile["knowledge"].get("private_facts", []) if f not in s.state["disclosed_facts"]]
        match = next((f for f in undisclosed if barrier_label(f) in wanted), None)
        if match:
            target_fact = match
    released_ids = set(released)
    if s.med_status == "unsure" and R.topic_of(agent_message) == "medication" and \
            ({"answer_directly", "express_uncertainty"} & {action, secondary}):
        released_ids.add("medication_uncertainty")
    if target_fact:
        idx = s.profile["knowledge"]["private_facts"].index(target_fact)
        released_ids.add(_private_fact_id(idx))

    # 5. realize
    ctx = {"profile": s.profile, "agent_message": agent_message, "topic": R.topic_of(agent_message),
           "fact": target_fact, "released": released, "conv": s.conversational, "med_status": s.med_status,
           "act": act, "plan": list(s.plan), "signals": sig,
           "barrier_disclosed": bool(s.state["disclosed_facts"]),
           "question_labels": barrier_labels(agent_message),
           "disclosed_labels": [barrier_label(f) for f in s.state["disclosed_facts"]],
           "has_private_concerns": bool(s.profile["knowledge"].get("private_facts"))}
    if s.study:
        q = s.study.questions.get(study_topic) if study_topic else None
        heard_t = [h["said"] for h in s.study.heard if h["topic"] == study_topic]
        ctx.update({"study_topic": study_topic, "study_question": q["question"] if q else None,
                    "question_status": q["status"] if q else None,
                    "before_agreeing": bool(q and q["before_agreeing"] and sig.get("offers_coordinator")),
                    "heard_for_topic": heard_t[-1] if heard_t else None,
                    "misconception": s.study.misconception,
                    "hedge_label": hedge_label,
                    "heard_random": any(h["topic"] == "placebo" and re.search(r"random|coin", h["said"].lower())
                                        for h in s.study.heard)})
    draft = R.persona_wrap(R.template_core(action, ctx, s.rng, s.used_phrases), action, ctx,
                           s.conversational, s.rng, s.used_phrases)
    if close_after:
        draft += " " + R.template_core("end_conversation", ctx, s.rng, s.used_phrases)
    if secondary:
        draft += " " + R.persona_wrap(R.template_core(secondary, ctx, s.rng, s.used_phrases), secondary, ctx,
                                      s.conversational, s.rng, s.used_phrases)
    utterance, mode, fallback = draft, "mock", None
    if s.config.generation_mode == "llm":
        # Only what this reply needs: facts already said or released now (the draft carries the content).
        # The full knowledge list is NOT sent, so the LLM cannot pad replies with other facts or worries.
        permitted = [f.text for fid, f in s.facts.items() if fid in s.disclosed_fact_ids or fid in released_ids] + \
            [t for i, t in enumerate(s.profile["knowledge"].get("private_facts", []))
             if _private_fact_id(i) in s.disclosed_fact_ids or _private_fact_id(i) in released_ids]
        withheld = _withheld_markers(s, released_ids) + (unheard_markers(s.study) if s.study else [])
        if s.config.generation_style == "intent":
            plan, allowed_text = _turn_plan(s, action, secondary, draft, permitted, released_ids, agent_message, ctx)
            text, fallback = R.llm_generate(
                s.config.llm_client, s.config.llm_model, s.config.llm_timeout_s, s.config.llm_effort,
                plan=plan, allowed_text=allowed_text, withheld_markers=withheld, agent_message=agent_message)
        else:
            text, fallback = R.llm_realize(
                s.config.llm_client, s.config.llm_model, s.config.llm_timeout_s, action=action, draft=draft,
                permitted=permitted, persona_cues=R.persona_cues(s.profile, s.conversational), history=s.history,
                agent_message=agent_message, withheld_markers=withheld,
                backstory=_backstory_for_turn(s, released_ids))
        if text:
            utterance, mode = text, "llm"
        else:
            mode = "mock_fallback"

    # Structured patient events (only if the final utterance supports them).
    events = _planned_events(s, action, secondary, study_topic, released_ids, turn)
    if mode == "llm" and not all(R.event_supported(e, utterance) for e in events):
        bad = next(e for e in events if not R.event_supported(e, utterance))
        utterance, mode, fallback = draft, "mock_fallback", f"event_not_supported:{bad['type']}"
    events = [e for e in events if R.event_supported(e, utterance)]
    if s.study:
        for a_ in (action, secondary):
            if a_ in ("ask_study_question", "reask_question") and study_topic in s.study.questions:
                s.study.mark_asked(study_topic, turn)
        if s.study.misconception and action == "express_misconception":
            s.study.misconception["status"] = "expressed"
        if (s.study.misconception and action == "restate_understanding"
                and s.study.misconception["status"] == "being_corrected"
                and any(e["type"] == "patient_restated_understanding" for e in events)):
            # The restatement survived event_supported, so the corrected belief is now voiced; restating once is enough.
            s.study.misconception["status"] = "corrected"
        if s.study.misconception and s.study.misconception["status"] == "corrected":
            # Questions built on the old belief ("when do I start the new treatment?") are settled.
            for t_ in s.study.misconception.get("corrected_by_topics", []):
                if t_ in s.study.questions:
                    s.study.questions[t_]["status"] = "answered"
        ag = s.study.agreement
        if R.topic_of(agent_message) == "trial" and re.search(r"interested", agent_message.lower()):
            if action == "answer_directly" or action == "express_misconception":
                ag["interest"] = "yes"
            elif action in ("provide_incomplete_information", "hedge_feasibility"):
                ag["interest"] = "tentative"
        if action == "hedge_feasibility":
            ag["availability" if hedge_label == "work_schedule" else "access"] = "unsure"
        if any(e["type"] == "concern_disclosed" and e.get("topic") == "transportation" for e in events):
            ag["access"] = "problem_disclosed"
        if sig.get("offers_coordinator") and ag["coordinator_contact"] == "not_offered":
            ag["coordinator_contact"] = "offered"
        if any(e["type"] == "coordinator_followup_accepted" for e in events):
            ag["coordinator_contact"] = "accepted"
        if any(e["type"] == "enrollment_deferred" for e in events):
            ag["participation"] = "deferred"
        if action == "decline_enrollment":
            ag["participation"] = "declined_for_now"

    # 6. update
    new_ids = [i for i in sorted(released_ids) if i not in s.disclosed_fact_ids]
    s.disclosed_fact_ids.extend(new_ids)
    comp["disclosed"] = [i for i in s.disclosed_fact_ids if i in s.facts]
    if target_fact and target_fact not in s.state["disclosed_facts"]:
        s.state["disclosed_facts"].append(target_fact)
    # Plan memory: agent promises are heard; requests/offers count once the patient agrees.
    agreed = act in ("request", "offer") and (action == "answer_directly" or
                                               (act == "request" and action == "provide_incomplete_information"))
    for item in R.plan_items_from(agent_message):
        own_task = item.startswith("I'll check")           # needs the patient's agreement
        background = item.startswith("I'll go to my")      # already planned; just heard
        if item in s.plan:
            continue
        if background or (own_task and agreed) or (not own_task and (act != "offer" or agreed)):
            s.plan.append(item)
    _update_from_patient(s, action)
    if secondary:
        _update_from_patient(s, secondary)
    s.patient_turns += 1
    s.state["turn_index"] = s.patient_turns
    s.last_patient_action = action
    s.history.append({"role": "patient", "text": utterance, "action": action,
                      **({"secondary_action": secondary} if secondary else {})})
    s.last_patient_action = secondary or action
    if close_after:
        s.ended, s.end_reason = True, "agent_closed"
    elif sa and sa.end:
        s.ended, s.end_reason = True, "patient_declined"
    elif action == "end_conversation":
        s.ended, s.end_reason = True, ("agent_closed" if action_source == "closing_rule" else "patient_ended")
    elif s.patient_turns >= s.config.max_turns:
        s.ended, s.end_reason = True, "max_turns"
    if s.ended:
        events.append({"type": "conversation_ended", "turn": turn, "reason": s.end_reason})
    s.events.extend(events)

    debug = {
        "selected_action": action,
        "secondary_action": secondary,
        "engine_action": engine_action,
        "action_source": action_source,
        "scenario_id": s.scenario.scenario_id,
        "complication_status": comp["status"],
        "complication_event": sa.event if sa else None,
        "disclosed_fact_ids": list(s.disclosed_fact_ids),
        "disclosed_barrier_labels": [barrier_label(f) for f in s.state["disclosed_facts"]],
        "new_barrier_labels": [barrier_label(s.profile["knowledge"]["private_facts"][int(i.split("_")[-1])])
                               for i in new_ids if i.startswith("private_fact_")],
        "new_fact_ids": new_ids,
        "turn_index": s.patient_turns,
        "generation_mode": mode,
        "state_after": copy.deepcopy(s.state),
        "signals": sorted(k for k, v in sig.items() if v),
        "dialogue_act": act,
        "backstory": (s.backstory.source if s.backstory else None),
        "backstory_used": bool(s.backstory and s.config.use_backstory and mode == "llm"),
        "end_reason": s.end_reason,
        "policy_version": BP.POLICY_VERSION,
        "events": events,
    }
    if s.study:
        debug["study"] = {**s.study.summary(), "heard_this_turn": changes.get("heard", [])}
    if policy_top:
        debug["policy_top_actions"] = policy_top
    if fallback:
        debug["generation_fallback"] = fallback
    return {"utterance": utterance, "ended": s.ended, "debug": debug}

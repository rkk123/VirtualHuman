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
    med_status: str = "taking"           # session-level authored fact: "taking" | "unsure"
    plan: list = field(default_factory=list)   # what the patient took away from the call (for teach-back)
    backstory: Optional[Backstory] = None      # persistent fiction snapshot (never modified in a session)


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
    if act == "question" and R.topic_of(msg) != "feeling":
        allowed.discard("seek_reassurance")   # worry fits "how are you", not other questions
    # Asking for clarification needs a reason: jargon, a long or multi-part message, or low literacy
    # facing a longer message. Plain, short questions get answered.
    words = len(re.findall(r"\w+", msg))
    lit = s.profile["behavior"].get("health_literacy_proxy")
    lit = 0.5 if lit is None else lit
    warranted = bool(sig.get("jargon")) or msg.count("?") >= 2 or words > 35 or (lit < 0.35 and words > 22)
    if not warranted:
        allowed.discard("ask_clarification")
    topic = R.topic_of(msg)
    # Barrier disclosure answers questions about getting to care (or follows an acknowledgment),
    # not "how are you feeling" or a medication/reading question.
    if not (topic in ("barrier", "followup") or sig.get("acknowledges_concern") or sig.get("asks_about_barriers")):
        allowed.discard("disclose_concern")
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


def _backstory_for_turn(s: PatientSession, released_ids: set) -> Optional[dict]:
    """Public backstory always; a private detail only once its linked private fact is disclosed/released."""
    if not (s.backstory and s.config.use_backstory):
        return None
    allowed = {i for i in range(len(s.profile["knowledge"].get("private_facts", [])))
               if _private_fact_id(i) in s.disclosed_fact_ids or _private_fact_id(i) in released_ids}
    view = s.backstory.public_view()
    view["now_shareable_private_details"] = s.backstory.permitted_private(allowed)
    return view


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
    _update_from_agent(s, sig)
    comp = s.complication
    if comp["status"] == "active":
        comp["agent_msgs_since_trigger"] += 1

    # 3. complication rules first (deterministic), 4. closing rule, else policy
    action_source = "policy"
    policy_top = None
    target_fact = None
    released: dict[str, Any] = {}
    sa: Optional[ScenarioAction] = s.scenario.step(s.facts, comp, sig, s.config.auto_reveal_after)
    close_after = False
    if sa and sig.get("closing"):
        if sa.new_status is None:
            sa = None                     # repeats/restatements never block the agent's goodbye
        else:
            close_after = True            # a first trigger/reveal on a goodbye: say it, then end
    if sa:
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
           "disclosed_labels": [barrier_label(f) for f in s.state["disclosed_facts"]]}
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
        text, fallback = R.llm_realize(
            s.config.llm_client, s.config.llm_model, s.config.llm_timeout_s, action=action, draft=draft,
            permitted=permitted, persona_cues=R.persona_cues(s.profile, s.conversational), history=s.history,
            agent_message=agent_message, withheld_markers=_withheld_markers(s, released_ids),
            backstory=_backstory_for_turn(s, released_ids))
        if text:
            utterance, mode = text, "llm"
        else:
            mode = "mock_fallback"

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
    }
    if policy_top:
        debug["policy_top_actions"] = policy_top
    if fallback:
        debug["generation_fallback"] = fallback
    return {"utterance": utterance, "ended": s.ended, "debug": debug}

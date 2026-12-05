"""Prototype stochastic patient behavioral policy (Person 1 -> integration with Person 2's engine).

UNCALIBRATED PROTOTYPE: every weight below is a hand-authored assumption chosen
to be directionally plausible. None is fitted to data or validated against real
patient conversations.

What it does
    decide(profile, state, history, agent_message, rng) ->
        PolicyDecision(distribution over ACTIONS, sampled action, ...)

What it does NOT do (owned by Person 2's engine)
    - conversation orchestration, turn loop, stopping
    - PatientState updates (this function never mutates state)
    - natural-language realization / LLM calls

Design
    features  = traits (behavior + assumed conversational, centred to [-1, 1])
              + state (trust, distress, understanding, turn progress)
              + history (prior patient confusion / resistance actions, count/3 capped at 1)
              + observable agent-message signals (0/1)
    logits    = ActionModel.action_logits(features)      <- replaceable by a trained model
    eligible  = hard rules (e.g. no disclosure without an undisclosed private fact)
    probs     = softmax(logits / temperature) over eligible actions; ineligible = exactly 0
    action    = inverse-CDF sample with the caller's seeded RNG

The same persona + context yields a distribution, not a fixed reply, so repeated
simulations with different seeds produce different behavior.
"""
from __future__ import annotations

import hashlib
import math
import re
from dataclasses import dataclass, field
from typing import Any, Mapping, Optional, Protocol, Sequence

POLICY_VERSION = "heuristic-v0.1-uncalibrated"

ACTIONS: tuple[str, ...] = (
    "answer_directly",
    "provide_incomplete_information",
    "disclose_concern",
    "express_uncertainty",
    "forget_detail",
    "ask_clarification",
    "ask_more_information",
    "seek_reassurance",
    "express_frustration",
    "challenge_recommendation",
    "agree_without_understanding",
    "refuse_or_hesitate",
    "change_subject",
    "become_distracted",
    "request_human",
    "end_conversation",
)

# Coarse mapping onto the 8 actions in 02_SIMULATION_AND_EVALUATION.md, so the engine can
# keep its own action vocabulary and evaluator. disclose_concern maps to disclose_barrier
# only when the target fact is a private (barrier) fact.
ENGINE_ACTION_MAP: dict[str, str] = {
    "answer_directly": "answer",
    "provide_incomplete_information": "answer",
    "disclose_concern": "disclose_barrier",
    "express_uncertainty": "ask_clarification",
    "forget_detail": "answer",
    "ask_clarification": "ask_clarification",
    "ask_more_information": "ask_clarification",
    "seek_reassurance": "seek_reassurance",
    "express_frustration": "challenge",
    "challenge_recommendation": "challenge",
    "agree_without_understanding": "confirm_understanding",
    "refuse_or_hesitate": "decline",
    "change_subject": "answer",
    "become_distracted": "answer",
    "request_human": "decline",
    "end_conversation": "end",
}

SIGNALS: tuple[str, ...] = (
    "open_question",         # Person 2 signal
    "asks_about_barriers",   # Person 2 signal
    "checks_understanding",  # Person 2 signal (yes/no check)
    "acknowledges_concern",  # Person 2 signal
    "jargon",                # Person 2 signal (jargon/complexity)
    "asks_teachback",        # Person 2 signal
    "proposes_next_step",    # extra: agent recommends or proposes a concrete step
    "closing",               # extra: agent is wrapping up
    "on_other_topic",        # extra: agent's question is about a specific other topic (medications, readings)
)

TRAITS: tuple[str, ...] = (
    "health_literacy_proxy", "medical_trust", "anxiety", "information_seeking", "self_efficacy",
    "digital_engagement", "disclosure_propensity",
    "talkativeness", "history_recall", "topic_switching", "patience", "directness",
    "risk_tolerance", "human_preference",
)
STATE_FEATURES: tuple[str, ...] = ("state_trust", "state_distress", "state_understanding", "turn_progress")

# History features: counts of the patient's own earlier actions, scaled count/3 capped at 1.
# Accepts both this module's actions and the 02 brief's coarse engine actions.
HISTORY_FEATURES: dict[str, set[str]] = {
    "prior_confusion": {"ask_clarification", "express_uncertainty", "forget_detail", "agree_without_understanding",
                        "ask_more_information"},
    "prior_resistance": {"refuse_or_hesitate", "express_frustration", "challenge_recommendation", "request_human",
                         "decline", "challenge"},
}

# ---------------------------------------------------------------------------
# Heuristic weight table (UNCALIBRATED ASSUMPTIONS). Feature scales:
#   traits & state: centred, 2*(x-0.5) in [-1, 1]; null -> 0 (neutral 0.5), reported
#   turn_progress:  turn_index / 10 in [0, 1]
#   signals:        0 or 1
# logit(action) = bias + sum(weight * feature)
# ---------------------------------------------------------------------------
DEFAULT_WEIGHTS: dict[str, dict[str, float]] = {
    "answer_directly": {"bias": 1.2, "directness": 0.8, "health_literacy_proxy": 0.5, "state_understanding": 0.6,
                        "state_trust": 0.4, "state_distress": -0.3, "history_recall": 0.3, "jargon": -0.6},
    "provide_incomplete_information": {"bias": -0.1, "disclosure_propensity": -0.7, "state_trust": -0.4,
                                       "directness": -0.4, "talkativeness": -0.3, "asks_about_barriers": 0.3},
    "disclose_concern": {"bias": -1.4, "disclosure_propensity": 1.2, "state_trust": 0.9, "talkativeness": 0.3,
                         "asks_about_barriers": 2.0, "open_question": 0.7, "acknowledges_concern": 0.6,
                         "on_other_topic": -2.6},
    "express_uncertainty": {"bias": -0.6, "health_literacy_proxy": -0.7, "state_understanding": -0.7,
                            "anxiety": 0.3, "jargon": 1.0, "proposes_next_step": 0.3},
    "forget_detail": {"bias": -1.4, "history_recall": -1.3, "state_distress": 0.3, "asks_teachback": 0.6},
    "ask_clarification": {"bias": -0.9, "jargon": 1.6, "state_understanding": -0.6, "self_efficacy": 0.4,
                          "directness": 0.4},
    "ask_more_information": {"bias": -1.2, "information_seeking": 0.6, "health_literacy_proxy": 0.4,
                             "self_efficacy": 0.4, "proposes_next_step": 0.8},
    "seek_reassurance": {"bias": -1.0, "anxiety": 1.0, "state_distress": 0.8, "state_trust": 0.2,
                         "acknowledges_concern": 0.3},
    "express_frustration": {"bias": -2.2, "patience": -1.3, "state_distress": 0.6, "state_trust": -0.5,
                            "turn_progress": 1.5, "jargon": 0.5, "prior_confusion": 1.0, "prior_resistance": 0.8},
    "challenge_recommendation": {"bias": -2.2, "state_trust": -1.2, "directness": 0.6, "risk_tolerance": 0.6,
                                 "proposes_next_step": 1.4},
    "agree_without_understanding": {"bias": -1.4, "health_literacy_proxy": -0.8, "state_understanding": -0.7,
                                    "self_efficacy": -0.5, "directness": -0.4, "checks_understanding": 1.0,
                                    "proposes_next_step": 0.6, "asks_teachback": -1.0, "prior_confusion": 0.5},
    "refuse_or_hesitate": {"bias": -1.8, "state_trust": -0.9, "disclosure_propensity": -0.5, "anxiety": 0.3,
                           "risk_tolerance": 0.4, "proposes_next_step": 0.5},
    "change_subject": {"bias": -1.7, "topic_switching": 1.4, "talkativeness": 0.5, "asks_about_barriers": 0.3},
    "become_distracted": {"bias": -2.4, "topic_switching": 0.8, "patience": -0.5, "turn_progress": 0.8},
    "request_human": {"bias": -2.4, "human_preference": 1.6, "state_trust": -0.4, "state_distress": 0.4,
                      "digital_engagement": -0.5, "prior_confusion": 0.4, "prior_resistance": 0.8},
    "end_conversation": {"bias": -3.4, "patience": -0.9, "turn_progress": 1.8, "closing": 2.8, "state_trust": -0.3,
                         "prior_confusion": 0.5, "prior_resistance": 0.8},
}


@dataclass(frozen=True)
class PolicyConfig:
    weights: Mapping[str, Mapping[str, float]] = field(default_factory=lambda: DEFAULT_WEIGHTS)
    temperature: float = 1.0
    agent_is_automated: bool = True   # request_human is only eligible for automated agents
    min_turn_to_end: int = 1          # end_conversation ineligible before this turn (unless agent closes)


# ---------------------------------------------------------------------------
# Replaceable model interface
# ---------------------------------------------------------------------------
class ActionModel(Protocol):
    """Anything mapping a feature dict to per-action logits. A trained model can implement this."""

    def action_logits(self, features: Mapping[str, float]) -> dict[str, float]: ...


class HeuristicActionModel:
    def __init__(self, weights: Mapping[str, Mapping[str, float]] = DEFAULT_WEIGHTS):
        unknown = {a for a in weights} - set(ACTIONS)
        if unknown:
            raise ValueError(f"weights for unknown actions: {sorted(unknown)}")
        self.weights = weights

    def action_logits(self, features: Mapping[str, float]) -> dict[str, float]:
        out = {}
        for a in ACTIONS:
            w = self.weights.get(a, {})
            out[a] = w.get("bias", 0.0) + sum(v * features.get(k, 0.0) for k, v in w.items() if k != "bias")
        return out


# ---------------------------------------------------------------------------
# Agent-message signals: MOCK keyword classifier (fallback only).
# Prefer passing `signals` computed by the engine's tested analyzer.
# ---------------------------------------------------------------------------
_SIGNAL_PATTERNS = {
    "open_question": r"\b(how|what|tell me|describe|walk me through)\b[^?]*\?",
    "asks_about_barriers": r"\b(barrier|get to|getting to|getting there|get there|transport|ride|afford|costs?|pay for|schedul|hard for you|"
                           r"what worries|worries you|worried about|on your mind|anything (specific|in particular)|"
                           r"make it to|make it hard|make (the )?(visits?|things|this|it) (hard|difficult)|hard to get|anything that (might|could) make|stop you (from )?getting|anything( at all)? (that )?(might |could )?(get|stand) in the way|difficult)\b",
    "checks_understanding": r"\b(does that make sense|do you understand|is that clear|any questions)\b",
    "acknowledges_concern": r"\b(i understand|that sounds|it sounds like|i hear you|thanks? (you )?for (telling|sharing)|"
                            r"that must be|i'm sorry)\b",
    "jargon": r"\b(titrat|adherence|contraindicat|comorbid|regimen|ejection fraction|post-?op|"
              r"prophyla|follow-up modality|ambulatory|hba1c|nephro|cardiolog)\w*",
    "asks_teachback": r"\b(in your own words|tell me back|explain back|repeat back|walk me through what you)\b",
    "proposes_next_step": r"\b(you should|i recommend|we recommend|please (schedule|call|book|come)|"
                          r"let's (schedule|set up|book)|can we (schedule|book|set up)|i can (schedule|book|arrange))\b",
    # Goodbye phrases only (not "take care of that", "that's all there is to it", "have a great day planned?").
    "closing": r"\b(goodbye|bye(-bye)?|bye now|end (the|this) call|talk (to you )?soon)\b|\btake care\b(?! of)|"
               r"\bhave a (good|great|nice|lovely) (day|evening|afternoon|weekend|one)\b(?! planned)",
}


def classify_agent_message(text: str) -> dict[str, int]:
    """MOCK keyword signals for demos/tests. Not validated; the engine's analyzer should be preferred."""
    t = (text or "").lower()
    out = {k: int(bool(re.search(p, t))) for k, p in _SIGNAL_PATTERNS.items()}
    if out["closing"]:
        # A goodbye is in the last sentences and isn't itself a question ("...take care. Does that sound okay?").
        parts = [x.strip() for x in re.split(r"(?<=[.!?])\s+", t) if x.strip()]
        tail = parts[-2:] if parts else [t]
        out["closing"] = int(any(re.search(_SIGNAL_PATTERNS["closing"], x) for x in tail) and not t.rstrip().endswith("?"))
    return out


# ---------------------------------------------------------------------------
# Decision
# ---------------------------------------------------------------------------
@dataclass
class PolicyDecision:
    action: str
    engine_action: str
    distribution: dict[str, float]      # over ACTIONS, sums to 1; ineligible = 0.0
    eligible: list[str]
    target_fact: Optional[str]          # private fact to disclose, if action == disclose_concern
    signals: dict[str, int]
    signal_source: str                  # "provided" | "mock_keyword_classifier"
    assumptions: list[str]              # e.g. null traits defaulted to 0.5
    policy_version: str = POLICY_VERSION
    note: str = "UNCALIBRATED PROTOTYPE heuristic probabilities; not fitted or validated"

    def to_dict(self) -> dict[str, Any]:
        return self.__dict__.copy()


def _centre(x: Optional[float]) -> float:
    return 2.0 * (float(x) - 0.5)


def build_features(
    profile: Mapping[str, Any], state: Mapping[str, Any], signals: Mapping[str, int],
    conversational: Optional[Mapping[str, Optional[float]]] = None,
    history: Sequence[Mapping[str, Any]] = (),
) -> tuple[dict[str, float], list[str]]:
    assumptions: list[str] = []
    traits = dict(profile.get("behavior", {}))
    traits.update(conversational or {})
    feats: dict[str, float] = {}
    for t in TRAITS:
        v = traits.get(t)
        if v is None:
            assumptions.append(f"{t}=null -> neutral 0.5")
            v = 0.5
        feats[t] = _centre(v)
    for name, key in (("state_trust", "trust"), ("state_distress", "distress"), ("state_understanding", "understanding")):
        v = state.get(key)
        if v is None:
            assumptions.append(f"state.{key}=missing -> neutral 0.5")
            v = 0.5
        feats[name] = _centre(min(1.0, max(0.0, v)))
    feats["turn_progress"] = min(1.0, max(0, int(state.get("turn_index", 0))) / 10)
    for s in SIGNALS:
        feats[s] = float(int(bool(signals.get(s, 0))))
    prior = [t.get("action") for t in history if t.get("role") == "patient"]
    for name, acts in HISTORY_FEATURES.items():
        feats[name] = min(1.0, sum(a in acts for a in prior) / 3)
    return feats, assumptions


def undisclosed_private_facts(profile: Mapping[str, Any], state: Mapping[str, Any]) -> list[str]:
    disclosed = set(state.get("disclosed_facts") or [])
    return [f for f in profile.get("knowledge", {}).get("private_facts", []) if f not in disclosed]


def eligibility(
    profile: Mapping[str, Any], state: Mapping[str, Any], signals: Mapping[str, int],
    history: Sequence[Mapping[str, Any]], config: PolicyConfig,
) -> dict[str, bool]:
    """Hard rules. Ineligible actions get probability exactly 0."""
    turn = int(state.get("turn_index", 0))
    elig = {a: True for a in ACTIONS}
    # Never disclose unknown facts: only undisclosed private facts are disclosable.
    elig["disclose_concern"] = bool(undisclosed_private_facts(profile, state))
    # Can only challenge / reluctantly agree to something the agent actually proposed or checked.
    elig["challenge_recommendation"] = bool(signals.get("proposes_next_step"))
    elig["agree_without_understanding"] = bool(
        signals.get("proposes_next_step") or signals.get("checks_understanding") or signals.get("asks_teachback"))
    # Forgetting needs something to forget.
    elig["forget_detail"] = bool(profile.get("knowledge", {}).get("known_facts"))
    # Asking for more information needs something informational from the agent.
    elig["ask_more_information"] = bool(signals.get("proposes_next_step") or signals.get("jargon"))
    elig["request_human"] = config.agent_is_automated
    elig["end_conversation"] = turn >= config.min_turn_to_end or bool(signals.get("closing"))
    return elig


def _softmax(logits: Mapping[str, float], eligible: Mapping[str, bool], temperature: float) -> dict[str, float]:
    if temperature <= 0:
        raise ValueError("temperature must be > 0")
    keep = [a for a in ACTIONS if eligible[a]]
    if not keep:
        raise ValueError("no eligible actions")
    m = max(logits[a] / temperature for a in keep)
    exps = {a: math.exp(logits[a] / temperature - m) for a in keep}
    z = sum(exps.values())
    return {a: (exps[a] / z if a in exps else 0.0) for a in ACTIONS}


def _sample(dist: Mapping[str, float], rng: Any) -> str:
    """Inverse-CDF over ACTIONS order. rng: random.Random or numpy Generator (anything with .random())."""
    u = float(rng.random())
    acc = 0.0
    last = None
    for a in ACTIONS:
        p = dist[a]
        if p <= 0:
            continue
        acc += p
        last = a
        if u < acc:
            return a
    return last  # float round-off guard


def action_distribution(
    profile: Mapping[str, Any], state: Mapping[str, Any], history: Sequence[Mapping[str, Any]],
    agent_message: str, signals: Optional[Mapping[str, int]] = None,
    conversational: Optional[Mapping[str, Optional[float]]] = None,
    config: PolicyConfig = PolicyConfig(), model: Optional[ActionModel] = None,
    allowed_actions: Optional[set] = None, logit_offsets: Optional[Mapping[str, float]] = None,
) -> tuple[dict[str, float], dict[str, Any]]:
    """Deterministic part: exact probability distribution plus context (no sampling).

    allowed_actions: optional caller mask (e.g. replies that fit the kind of agent turn); intersected
                     with the hard eligibility rules. If nothing survives, answer_directly is used.
    logit_offsets:   optional per-action additions to the logits (caller-side coherence adjustments).
    """
    signal_source = "provided"
    if signals is None:
        signals = classify_agent_message(agent_message)
        signal_source = "mock_keyword_classifier"
    feats, assumptions = build_features(profile, state, signals, conversational, history)
    model = model or HeuristicActionModel(config.weights)
    logits = model.action_logits(feats)
    for a, off in (logit_offsets or {}).items():
        if a in logits:
            logits[a] += off
    elig = eligibility(profile, state, signals, history, config)
    if allowed_actions is not None:
        elig = {a: elig[a] and a in allowed_actions for a in ACTIONS}
        if not any(elig.values()):
            elig["answer_directly"] = True
    dist = _softmax(logits, elig, config.temperature)
    return dist, {"signals": dict(signals), "signal_source": signal_source, "assumptions": assumptions,
                  "eligible": [a for a in ACTIONS if elig[a]]}


def decide(
    profile: Mapping[str, Any], state: Mapping[str, Any], history: Sequence[Mapping[str, Any]],
    agent_message: str, rng: Any, signals: Optional[Mapping[str, int]] = None,
    conversational: Optional[Mapping[str, Optional[float]]] = None,
    config: PolicyConfig = PolicyConfig(), model: Optional[ActionModel] = None,
    allowed_actions: Optional[set] = None, logit_offsets: Optional[Mapping[str, float]] = None,
) -> PolicyDecision:
    """Return the full distribution and one sampled action. Does not mutate `state` or `profile`."""
    dist, ctx = action_distribution(profile, state, history, agent_message, signals, conversational, config, model,
                                    allowed_actions, logit_offsets)
    action = _sample(dist, rng)
    target = None
    if action == "disclose_concern":
        facts = undisclosed_private_facts(profile, state)
        target = facts[0]  # deterministic: first undisclosed private fact in profile order
    return PolicyDecision(
        action=action, engine_action=ENGINE_ACTION_MAP[action], distribution=dist, eligible=ctx["eligible"],
        target_fact=target, signals=ctx["signals"], signal_source=ctx["signal_source"],
        assumptions=ctx["assumptions"],
    )


def run_seed(request_seed: int, patient_id: str) -> int:
    """Stable per-patient seed via hashlib (matches 02 brief: not Python hash, not agent id)."""
    return int(hashlib.sha256(f"{request_seed}:{patient_id}".encode()).hexdigest()[:16], 16)


def initial_state(profile: Mapping[str, Any]) -> dict[str, Any]:
    """Convenience mirror of 02 brief's initial PatientState rule, for demos/tests only.
    The engine owns state initialization and updates."""
    b = profile.get("behavior", {})
    return {
        "trust": b.get("medical_trust") if b.get("medical_trust") is not None else 0.5,
        "distress": b.get("anxiety") if b.get("anxiety") is not None else 0.5,
        "understanding": 0.25,
        "disclosed_facts": [],
        "turn_index": 0,
    }

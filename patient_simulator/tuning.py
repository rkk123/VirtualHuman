"""Authored behaviour numbers for study-recruitment patients, in one place.

These are AUTHORED, UNCALIBRATED assumptions about how people behave on an outreach call. They sit on top of the
trait-based policy weights (population/behavior_policy.py DEFAULT_WEIGHTS) and the persona files
(fixtures/study_personas.json, synthetic_diabetes.json, backstories.json).

Where to change them:
  - everyone:          edit DEFAULT_TUNING below, or ps.configure(tuning={"decline_per_ignored_cue": 0.3})
  - one patient:       add "tuning": {...} to that persona in fixtures/study_personas.json
  Precedence: DEFAULT_TUNING < persona "tuning" < configure(tuning=...). Unknown keys raise an error.

How to check a change (free, no API): python -m patient_simulator.dev.test_callers --seeds 40, then pytest.
Justify a change by realism ("a real patient would..."), not by which agent it makes win.
"""
from __future__ import annotations

from typing import Optional

DEFAULT_TUNING: dict[str, float] = {
    # Sharing a hidden concern. Added to the logit of disclose_concern when the caller asks about difficulties
    # (a question) or acknowledges a worry, after the patient has hinted ("I'd have to see").
    "hint_followup_boost": 2.6,        # ...in the turn right after the hint
    "later_followup_boost": 1.6,       # ...later in the call, after an earlier hint

    # Being ignored. Each hint the caller moves past, or question the patient must ask again, is an "ignored cue".
    "decline_per_ignored_cue": 0.4,    # chance of declining the coordinator call, per ignored cue
    "decline_max": 0.8,                # cap on that chance
    "reask_trust_cost": 0.05,          # trust lost when the patient has to ask a question again

    # Limits, so behaviours stay occasional.
    "max_claim_questions": 2,          # times a patient questions a surprising wrong claim per call
    "max_hedges": 2,                   # vague practical hedges ("I'd have to see") per call

    # Asking back and restating.
    "ask_back_after_statement": 0.35,  # chance of asking one of their own questions after a caller statement
    "ask_back_otherwise": 0.2,         # ...after other kinds of caller turns
    "restate_after_answer": 0.15,      # chance of restating the answer to their top-priority question
}

_PROBABILITIES = {"decline_per_ignored_cue", "decline_max", "ask_back_after_statement", "ask_back_otherwise",
                  "restate_after_answer", "reask_trust_cost"}
_COUNTS = {"max_claim_questions", "max_hedges"}


def resolve_tuning(*overrides: Optional[dict]) -> dict:
    """DEFAULT_TUNING with each override applied in order; validates keys and ranges."""
    out = dict(DEFAULT_TUNING)
    for o in overrides:
        for k, v in (o or {}).items():
            if k not in DEFAULT_TUNING:
                raise ValueError(f"unknown tuning key {k!r}; known: {sorted(DEFAULT_TUNING)}")
            if not isinstance(v, (int, float)) or isinstance(v, bool):
                raise ValueError(f"tuning {k!r} must be a number, got {v!r}")
            if k in _PROBABILITIES and not 0 <= v <= 1:
                raise ValueError(f"tuning {k!r} must be between 0 and 1, got {v}")
            if k in _COUNTS and (v < 0 or int(v) != v):
                raise ValueError(f"tuning {k!r} must be a whole number >= 0, got {v}")
            out[k] = v
    return out

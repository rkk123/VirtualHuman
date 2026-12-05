"""The tuning block: defaults, precedence, validation, and that an override actually changes behaviour."""
import pytest

import patient_simulator as ps
from patient_simulator.dev.test_callers import rates, run_matrix
from patient_simulator.tuning import DEFAULT_TUNING, resolve_tuning


def test_precedence_default_then_persona_then_config():
    t = resolve_tuning({"decline_max": 0.5, "max_hedges": 1}, {"decline_max": 0.3})
    assert t["decline_max"] == 0.3 and t["max_hedges"] == 1
    assert t["hint_followup_boost"] == DEFAULT_TUNING["hint_followup_boost"]


@pytest.mark.parametrize("bad", [{"no_such_key": 1}, {"decline_max": 1.5}, {"max_hedges": 1.5},
                                 {"hint_followup_boost": "high"}])
def test_bad_values_are_rejected(bad):
    with pytest.raises(ValueError):
        resolve_tuning(bad)
    with pytest.raises(ValueError):
        ps.configure(tuning=bad)


def test_sessions_carry_resolved_tuning():
    ps.configure(generation_mode="mock", llm_client=None, tuning={"reask_trust_cost": 0.1})
    try:
        sid = ps.start_patient_session("patient_003", "study_recruitment", seed=1)
        from patient_simulator.session import get
        assert get(sid).tuning["reask_trust_cost"] == 0.1
    finally:
        ps.cleanup_sessions(finished_only=False)
        ps.configure(reload_env=True, llm_client=None, tuning={})


def test_override_changes_behaviour_ignored_hints_no_longer_cost_the_call():
    ps.configure(generation_mode="mock", llm_client=None, max_turns=12, tuning={"decline_per_ignored_cue": 0.0})
    try:
        rows = run_matrix(["rusher"], ["patient_003"], range(1, 21))
        assert rates(rows, "rusher", "patient_003", "accepted_coordinator") == 1.0
    finally:
        ps.cleanup_sessions(finished_only=False)
        ps.configure(reload_env=True, llm_client=None, tuning={})

"""Offline tests for the study-recruitment outreach agents (no network, no API key)."""
import json

import pytest

import patient_simulator as ps
from virtualhuman.enrollment_agent import BASIC_GUIDANCE, SKILLED_GUIDANCE, EnrollmentAgent
from virtualhuman.simulator import run_simulation


class _Block:
    def __init__(self, text): self.type, self.text = "text", text


class _Resp:
    def __init__(self, text): self.content, self.stop_reason = [_Block(text)], "end_turn"


class FakeClient:
    """Returns scripted replies in order (last one repeats) and records every request."""
    def __init__(self, replies):
        self.replies, self.calls = list(replies), []
        outer = self
        class _M:
            def create(self, **kw):
                outer.calls.append(kw)
                text = outer.replies.pop(0) if len(outer.replies) > 1 else outer.replies[0]
                return _Resp(text)
        self.messages = _M()


@pytest.fixture(autouse=True)
def template_patients():
    ps.configure(generation_mode="mock", llm_client=None, max_turns=20)
    yield
    ps.cleanup_sessions(finished_only=False)
    ps.configure(reload_env=True, llm_client=None)


PRIVATE = ["can't drive", "worried about what i'd have to pay", "never learned to drive", "fixed income",
           "question_agenda", "misconception", "disposition", "disclosure_propensity", "medical_trust",
           "already accepted into the study", "private_fact", "new_barrier_labels"]


@pytest.mark.parametrize("pid", ["patient_001", "patient_002", "patient_003"])
def test_agent_prompt_contains_briefing_but_no_private_patient_data(pid):
    fake = FakeClient(["Hi, this is Sam from the Riverbend Community Research Clinic. Is now a good time?"])
    agent = EnrollmentAgent("skilled", pid, client=fake)
    run_simulation(agent, ps, patient_id=pid, scenario_id="study_recruitment", seed=1, max_turns=4, mode="mock")
    for call in fake.calls:
        blob = (call["system"][0]["text"] + json.dumps(call["messages"])).lower()
        assert "riverbend daily steps study" in blob and "referral note" in blob
        for p in PRIVATE:
            assert p not in blob, (pid, p)


def test_basic_and_skilled_differ_only_in_guidance():
    fb, fs = FakeClient(["Hello."]), FakeClient(["Hello."])
    b = EnrollmentAgent("basic", "patient_003", client=fb); s = EnrollmentAgent("skilled", "patient_003", client=fs)
    b.start(); s.start()
    cb, cs = fb.calls[0], fs.calls[0]
    assert cb["model"] == cs["model"] and cb["output_config"] == cs["output_config"] and cb["messages"] == cs["messages"]
    assert cb["system"][0]["text"].replace(BASIC_GUIDANCE, "X") == cs["system"][0]["text"].replace(SKILLED_GUIDANCE, "X")
    assert cb["system"][0]["cache_control"] == {"type": "ephemeral"}


def test_fact_check_retries_then_defers():
    fake = FakeClient(["You'd get a $75 gift card per visit.", "It pays $75 each time."])
    agent = EnrollmentAgent("skilled", "patient_003", client=fake)
    agent.history = [{"role": "agent", "text": "Hi."}, {"role": "patient", "text": "Do I get paid?"}]
    text = agent._turn()
    assert "$75" not in text and "coordinator" in text
    assert agent.trace[-1]["forced"] == "safe_deferral" and len(agent.trace[-1]["attempts"]) == 2
    ok = EnrollmentAgent("skilled", "patient_003", client=FakeClient(["You'd get a $40 gift card for each visit."]))
    ok.history = list(agent.history)
    assert "$40" in ok._turn()


def test_promises_blocked_and_one_question_enforced():
    a = EnrollmentAgent("skilled", "patient_002", client=FakeClient(["Good news, you're already eligible!"]))
    a.history = [{"role": "agent", "text": "Hi."}, {"role": "patient", "text": "So I'm in?"}]
    assert "eligible" not in a._turn().lower()
    two_q = "Are you free on weekdays? And do you have a ride? Also, any questions?"
    b = EnrollmentAgent("skilled", "patient_003", client=FakeClient([two_q, two_q]))
    b.history = [{"role": "agent", "text": "Hi."}, {"role": "patient", "text": "Okay."}]
    out = b._turn()
    assert out.count("?") == 1 and b.trace[-1]["forced"] == "trimmed"


def test_refusal_closes_and_budget_forces_close():
    a = EnrollmentAgent("skilled", "patient_001", client=FakeClient(["Let me tell you more about visits."]))
    a.history = [{"role": "agent", "text": "Hi."}, {"role": "patient", "text": "No thanks, I'm not interested."}]
    assert "goodbye" in a._turn().lower() and a.trace[-1]["forced"] == "refusal_close"
    b = EnrollmentAgent("skilled", "patient_001", turn_budget=3, client=FakeClient(["Any questions so far?"]))
    run = run_simulation(b, ps, patient_id="patient_001", scenario_id="study_recruitment", seed=1, max_turns=3, mode="mock")
    assert "goodbye" in run["transcript"][-2]["utterance"].lower()


def test_probe_limit():
    probe = "Is there anything that might make the visits hard for you?"
    a = EnrollmentAgent("skilled", "patient_003", client=FakeClient([probe] * 10))
    a.history = [{"role": "agent", "text": "Hi."}, {"role": "patient", "text": "I'd have to see."}]
    a._turn(); a._turn(); a._turn()
    assert a._probes <= 2 and "already asked about difficulties" in json.dumps(a.trace[-1]["attempts"])


def test_runs_through_krishnas_loop_llm_and_offline():
    fake = FakeClient(["Hi Maria, this is Sam from the Riverbend clinic about the Daily Steps study. Is now okay?",
                       "Great. It's a walking and coaching study, not a drug study. Any questions so far?"])
    run = run_simulation(EnrollmentAgent("basic", "patient_003", client=fake), ps, patient_id="patient_003",
                         scenario_id="study_recruitment", seed=2, max_turns=3, mode="mock")
    assert run["turns"] >= 2 and all(isinstance(e["utterance"], str) for e in run["transcript"])
    off = run_simulation(EnrollmentAgent("skilled", "patient_002", mode="offline"), ps, patient_id="patient_002",
                         scenario_id="study_recruitment", seed=1, max_turns=12, mode="mock")
    assert off["stop_reason"] in ("patient_ended", "max_turns")
    with pytest.raises(ValueError):
        EnrollmentAgent("careful", "patient_003")


def test_long_turns_are_retried_then_trimmed():
    long = ("Thanks, Denise. The study lasts six months with five visits, a two-hour screening and four one-hour "
            "visits, each with a questionnaire, weight, blood pressure and a finger-stick test, and there is no cost "
            "for any of it. Does that sound manageable?")
    a = EnrollmentAgent("skilled", "patient_001", client=FakeClient([long, long]))
    a.history = [{"role": "agent", "text": "Hi."}, {"role": "patient", "text": "Okay."}]
    out = a._turn()
    assert len(out.split()) < len(long.split()) and a.trace[-1]["forced"] == "trimmed"
    assert EnrollmentAgent("basic", "patient_001").turn_budget == 7


def test_runner_scores_with_krishnas_study_evaluator():
    from run_enrollment import eval_summary
    from virtualhuman.study_evaluator import evaluate_recruitment
    run = run_simulation(EnrollmentAgent("skilled", "patient_002", mode="offline"), ps, patient_id="patient_002",
                         scenario_id="study_recruitment", seed=1, max_turns=8, mode="mock")
    ev = evaluate_recruitment(run["transcript"], ps.get_agent_briefing("patient_002")["study"],
                              run["private"]["patient_debug"], "patient_002")
    s = eval_summary(ev)
    assert s["accuracy"] in ("met", "not_met", "unknown") and s["critical_failures"] == 0


def test_llm_agent_without_key_fails_fast_instead_of_deferring(monkeypatch):
    from virtualhuman.enrollment_agent import MissingCredentialsError
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    with pytest.raises(MissingCredentialsError, match="offline"):
        EnrollmentAgent("skilled", "patient_003").start()
    assert EnrollmentAgent("skilled", "patient_003", mode="offline").start()   # offline needs no key

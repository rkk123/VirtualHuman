"""Regressions found reading enrollment batch 2 (real-API calls)."""
import patient_simulator as ps
from patient_simulator.scenarios import scenario_signals
from virtualhuman.enrollment_agent import EnrollmentAgent
from tests.test_enrollment_agent import FakeClient


def test_call_from_coordinator_counts_as_offer():
    assert scenario_signals("Would a call from the coordinator be helpful?")["offers_coordinator"]
    assert scenario_signals("Would a call from Jordan help?")["offers_coordinator"]
    assert not scenario_signals("The coordinator can confirm Saturday times.")["offers_coordinator"]


def test_walter_restates_once_then_answers_the_offer():
    ps.configure(generation_mode="mock", llm_client=None, max_turns=20)
    try:
        sid = ps.start_patient_session("patient_002", "study_recruitment", seed=3)
        msgs = ["Hi Walter, this is Sam from the Riverbend study team. Is now a good time?",
                "The letter was an invitation, so you're not in the study yet; screening decides that.",
                "It's a walking and coaching study, and a computer picks the group, like a coin flip. Does that make sense?",
                "Exactly right. Would you like the coordinator, Jordan, to call you? That's not signing up.",
                "Would you like Jordan to give you a call?"]
        acts = [ps.patient_reply(sid, m)["debug"] for m in msgs]
        restates = sum(1 for d in acts for e in d["events"] if e["type"] == "patient_restated_understanding")
        assert restates <= 1, [d["selected_action"] for d in acts]
        assert any(e["type"] == "coordinator_followup_accepted" for d in acts[-2:] for e in d["events"]), \
            [d["selected_action"] for d in acts]
    finally:
        ps.cleanup_sessions(finished_only=False)


def test_lovely_day_counts_as_close_no_duplicate_goodbye():
    a = EnrollmentAgent("basic", "patient_003", turn_budget=3,
                        client=FakeClient(["Thanks so much for your time, Maria. Have a lovely day!"]))
    a.history = [{"role": "agent", "text": "Hi."}, {"role": "patient", "text": "Ok."},
                 {"role": "agent", "text": "..."}, {"role": "patient", "text": "Mornings are good."}]
    out = a._turn()
    assert out.lower().count("thank") == 1 and "budget_close" not in (a.trace[-1].get("forced") or "")


def test_call_time_question_is_not_a_visit_logistics_hedge():
    ps.configure(generation_mode="mock", llm_client=None, max_turns=20)
    try:
        for seed in range(10):
            sid = ps.start_patient_session("patient_003", "study_recruitment", seed=seed)
            for m in ["Hi Maria, this is Sam from the Riverbend study team. Is now a good time?",
                      "Would you like the coordinator, Jordan, to call you?",
                      "Are weekday mornings still a good time for Jordan to call?"]:
                r = ps.patient_reply(sid, m)
            assert r["debug"]["selected_action"] != "hedge_feasibility"
    finally:
        ps.cleanup_sessions(finished_only=False)


def test_plain_correction_phrasings_count():
    from patient_simulator.study import answers_topic
    assert answers_topic("You're not in yet; this call is just to explain the study.", "eligibility")
    assert answers_topic("A computer picks by chance who gets the coaching.", "placebo")


def test_youre_interested_is_not_youre_in_and_more_corrections_count():
    from patient_simulator.study import answers_topic, StudyTracker  # noqa: F401
    import re
    assert not re.search(r"\byou're (already )?(eligible|in|accepted)\b", "i'm glad you're interested!")
    for text in ["The letter was just an invitation, though; no one is accepted until a screening visit.",
                 "Sending the card just means you wanted a call; you haven't been accepted or signed up yet.",
                 "Not quite yet, Walter: this call is just to explain the study, and nothing about joining is decided."]:
        assert answers_topic(text, "eligibility"), text
    assert answers_topic("It's actually not a new medicine; it's a walking and coaching program.", "placebo")


def test_open_questions_are_not_answered_yes_no():
    from patient_simulator import realize as R
    import random
    from patient_simulator.registry import get_patient
    ctx = {"profile": get_patient("patient_003")["profile"], "conv": {},
           "agent_message": "That's understandable. What worries you most?", "topic": "trial",
           "has_private_concerns": True, "barrier_disclosed": False, "signals": {}, "act": "question"}
    for seed in range(5):
        out = R.template_core("answer_directly", ctx, random.Random(seed), set())
        assert not out.lower().startswith(("yes", "i think so")), out


def test_our_coordinator_offer_and_worry_questions_are_recognised():
    from population import behavior_policy as BP
    assert scenario_signals("Would a call from our coordinator, Jordan, help explain it all?")["offers_coordinator"]
    for m in ["What worries you most?", "Is there something specific on your mind, like the time involved?"]:
        assert BP.classify_agent_message(m)["asks_about_barriers"], m

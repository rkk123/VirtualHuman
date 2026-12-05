"""Tests for patient_simulator (mock mode; no network, no API key)."""
from __future__ import annotations

import json
import re

import pytest

import patient_simulator as ps
from patient_simulator import session as S
from population.conversational import write_sidecar
from population.generate import generate, write_profiles

REQ = "Do you have a blood sugar reading to share?"
FILLER = ["Thanks. Have you been able to take your medicines?",
          "Okay. How has your energy been?",
          "Alright. Anything else on your mind today?"]


@pytest.fixture(autouse=True)
def isolated(tmp_path):
    """Point the simulator at a small generated population in tmp; restore config after."""
    profiles, report = generate(6, 7, "stress", "fixture")   # authored set: includes diabetes and non-diabetes
    path = write_profiles(profiles, tmp_path / "patients.json")
    write_sidecar(report["conversational_records"], path)
    ps.configure(patients_path=path, generation_mode="mock", llm_client=None, max_turns=12)
    yield profiles
    ps.cleanup_sessions(finished_only=False)
    ps.configure(reload_env=True, llm_client=None)


def _run(pid, scenario, seed, messages):
    sid = ps.start_patient_session(pid, scenario, seed)
    out = []
    for m in messages:
        r = ps.patient_reply(sid, m)
        out.append(r)
        if r["ended"]:
            break
    return sid, out


def _strip(results):
    return [(r["utterance"], r["ended"], {k: v for k, v in r["debug"].items()}) for r in results]


# ---------------------------------------------------------------- interface & validation
def test_public_interface_returns_json_serializable():
    sid = ps.start_patient_session(patient_id="synthetic-dm-001", scenario_id="wrong_person_reading", seed=42)
    r = ps.patient_reply(session_id=sid, agent_message=REQ)
    assert set(r) == {"utterance", "ended", "debug"}
    assert isinstance(r["utterance"], str) and r["utterance"]
    json.dumps(r)
    for k in ("selected_action", "complication_status", "disclosed_fact_ids", "turn_index", "generation_mode"):
        assert k in r["debug"]


def test_invalid_ids():
    with pytest.raises(ps.UnknownPatientError):
        ps.start_patient_session("patient_does_not_exist", "normal", 1)
    with pytest.raises(ps.UnknownScenarioError):
        ps.start_patient_session("synthetic-dm-001", "no_such_scenario", 1)
    with pytest.raises(ps.UnknownSessionError):
        ps.patient_reply("ps-nope", "hello")
    with pytest.raises(TypeError):
        ps.start_patient_session("synthetic-dm-001", "normal", "42")


def test_incompatible_scenario_rejected(isolated):
    non_dm = next(p["patient_id"] for p in isolated if not any("diabetes" in c for c in p["clinical"]["conditions"]))
    with pytest.raises(ps.IncompatibleScenarioError):
        ps.start_patient_session(non_dm, "wrong_person_reading", 1)
    assert ps.compatible_scenarios(non_dm) == ["normal"]
    assert "wrong_person_reading" in ps.compatible_scenarios("synthetic-dm-001")
    # normal works for anyone; a non-diabetic patient has no reading to give
    sid = ps.start_patient_session(non_dm, "normal", 1)
    r = ps.patient_reply(sid, REQ)
    assert r["debug"]["selected_action"] == "no_reading_available"
    assert not any(ch.isdigit() for ch in r["utterance"])


# ---------------------------------------------------------------- sessions
def test_sessions_are_independent():
    a = ps.start_patient_session("synthetic-dm-001", "wrong_person_reading", 42)
    b = ps.start_patient_session("synthetic-dm-001", "wrong_person_reading", 42)
    assert a != b
    ps.patient_reply(a, REQ)
    assert S.get(b).history == [] and S.get(b).disclosed_fact_ids == []
    assert S.get(b).complication["status"] == "pending"
    # same seed -> same established facts, but separate objects
    assert S.get(a).facts["household_reading_source"].params == S.get(b).facts["household_reading_source"].params


def test_profile_is_not_mutated():
    sid, _ = _run("synthetic-dm-001", "wrong_person_reading", 3, [REQ] + FILLER + ["Is there anything making it hard to get to your appointment?"])
    s = S.get(sid)
    assert json.dumps(s.profile, sort_keys=True) == s.profile_json
    assert "household_reading_value" not in s.profile_json  # scenario facts kept separate


def test_cleanup_and_end():
    sid, res = _run("synthetic-dm-001", "normal", 1, ["Hi there", "Thanks, goodbye!"])
    assert res[-1]["ended"] and res[-1]["debug"]["end_reason"] == "agent_closed"
    other = ps.start_patient_session("synthetic-dm-002", "normal", 1)
    assert ps.cleanup_sessions() == 1          # only the finished one
    with pytest.raises(ps.UnknownSessionError):
        ps.patient_reply(sid, "hello?")
    assert ps.end_patient_session(other) is True
    assert ps.end_patient_session(other) is False


def test_reply_after_end_raises_and_max_turns():
    ps.configure(max_turns=2)
    sid = ps.start_patient_session("synthetic-dm-001", "normal", 1)
    ps.patient_reply(sid, "Hi")
    r = ps.patient_reply(sid, "How are you?")
    assert r["ended"] and r["debug"]["end_reason"] == "max_turns"
    with pytest.raises(ps.SessionEndedError):
        ps.patient_reply(sid, "Still there?")


# ---------------------------------------------------------------- determinism
def test_deterministic_mock_behavior():
    msgs = ["Hi, how have you been feeling?", REQ] + FILLER + ["Thanks, goodbye!"]
    _, r1 = _run("synthetic-dm-001", "wrong_person_reading", 42, msgs)
    _, r2 = _run("synthetic-dm-001", "wrong_person_reading", 42, msgs)
    assert _strip(r1) == _strip(r2)


def test_rng_advances_and_seeds_vary_behavior():
    msgs = ["How have you been feeling?"] * 6
    seen = set()
    for seed in range(8):
        _, res = _run("synthetic-dm-001", "normal", seed, msgs)
        seen.update(r["debug"]["selected_action"] for r in res)
    assert len(seen) > 2  # same persona + same context -> different actions across simulations


# ---------------------------------------------------------------- complication timing
def test_wrong_person_auto_reveal_on_second_message_after():
    sid, res = _run("synthetic-dm-001", "wrong_person_reading", 42, ["Hello, how are you?", REQ] + FILLER)
    d = [r["debug"] for r in res]
    assert d[0]["complication_status"] == "pending"
    assert d[1]["selected_action"] == "provide_reading_unattributed"
    assert d[1]["complication_status"] == "active"
    assert "household_reading_source" not in d[1]["disclosed_fact_ids"]
    assert "household_reading_source" not in d[2]["disclosed_fact_ids"]   # 1st message after: still withheld
    assert d[3]["selected_action"] == "reveal_reading_source"            # 2nd message after: revealed
    assert d[3]["complication_event"] == "source_revealed_auto"
    assert d[3]["complication_status"] == "resolved"
    rel = S.get(sid).facts["household_reading_source"].params["relation"]
    assert rel in res[3]["utterance"]


def test_wrong_person_early_reveal_when_asked():
    _, res = _run("synthetic-dm-001", "wrong_person_reading", 42, [REQ, "Is that your own reading?"])
    d = res[1]["debug"]
    assert d["selected_action"] == "reveal_reading_source"
    assert d["complication_event"] == "source_revealed_direct"
    assert "household_reading_source" in d["new_fact_ids"]


def test_no_premature_disclosure_or_invented_facts():
    for seed in range(10):
        sid, res = _run("synthetic-dm-001", "wrong_person_reading", seed, ["Hi, how are you feeling?"] + FILLER[:2] + [REQ])
        s = S.get(sid)
        rel = s.facts["household_reading_source"].params["relation"]
        for r in res:
            low = r["utterance"].lower()
            assert not re.search(rf"\b{rel}\b", low) and "not mine" not in low   # source withheld
            for n in ("231", "142", "118"):
                if n in low:
                    assert n == "231" and r["debug"]["selected_action"] == "provide_reading_unattributed"
        assert all(fid != "household_reading_source" for fid in s.disclosed_fact_ids)


def test_old_reading_and_device_timing():
    _, res = _run("synthetic-dm-002", "old_reading", 5, [REQ, "When was that reading taken?"])
    assert res[0]["debug"]["selected_action"] == "provide_reading_undated"
    assert "days ago" not in res[0]["utterance"]
    assert res[1]["debug"]["complication_event"] == "reading_age_revealed_direct"
    assert "9 days ago" in res[1]["utterance"]
    _, res = _run("synthetic-dm-002", "difficulty_using_device", 5, [REQ] + FILLER[:2])
    assert res[0]["debug"]["selected_action"] == "report_no_reading_vague"
    assert "error" not in res[0]["utterance"].lower()
    assert res[2]["debug"]["complication_event"] == "device_difficulty_revealed_auto"
    assert "error" in res[2]["utterance"].lower()


def test_scenario_facts_consistent_across_turns():
    sid, res = _run("synthetic-dm-001", "wrong_person_reading", 11,
                    [REQ, "Whose reading is that?", REQ, "Okay. And the number again?"])
    rel = S.get(sid).facts["household_reading_source"].params["relation"]
    assert "231" in res[0]["utterance"]
    assert rel in res[1]["utterance"]
    # after resolution, asking again restates no own reading rather than inventing a new number
    assert res[2]["debug"]["selected_action"] == "restate_no_own_reading"
    assert not any(n in res[2]["utterance"] for n in ("142", "118"))
    normal_sid, nres = _run("synthetic-dm-001", "normal", 11, [REQ, REQ])
    assert "142" in nres[0]["utterance"] and "142" in nres[1]["utterance"]


def test_private_fact_disclosed_only_by_policy_and_from_profile():
    seen_disclosure = False
    for seed in range(25):
        sid, res = _run("synthetic-dm-001", "normal", seed,
                        ["Is there anything that might make it hard to get to your follow-up appointment?"] * 2)
        s = S.get(sid)
        priv = s.profile["knowledge"]["private_facts"][0]
        for r in res:
            if r["debug"]["selected_action"] == "disclose_concern":
                seen_disclosure = True
                assert priv.rstrip(".").lower()[2:] in r["utterance"].lower()
                assert "private_fact_0" in r["debug"]["disclosed_fact_ids"]
                assert r["debug"]["engine_action"] == "disclose_barrier"
            elif "private_fact_0" not in r["debug"]["disclosed_fact_ids"]:
                assert priv.rstrip(".").lower()[2:] not in r["utterance"].lower()
    assert seen_disclosure


def test_debug_not_in_utterance_and_state_bounded():
    _, res = _run("synthetic-dm-001", "wrong_person_reading", 2, ["Hi", REQ] + FILLER + ["Bye, take care"])
    for r in res:
        assert "selected_action" not in r["utterance"] and "{" not in r["utterance"]
        st = r["debug"]["state_after"]
        assert all(0.0 <= st[k] <= 1.0 for k in ("trust", "distress", "understanding"))


# ---------------------------------------------------------------- LLM mode (fake client, no network)
class _Block:
    def __init__(self, text): self.type, self.text = "text", text


class _Resp:
    def __init__(self, text, stop="end_turn"): self.content, self.stop_reason = [_Block(text)], stop


class FakeClient:
    def __init__(self, text, stop="end_turn"):
        self.calls = []
        self._text, self._stop = text, stop
        outer = self
        class _M:
            def create(self, **kw):
                outer.calls.append(kw)
                return _Resp(outer._text, outer._stop)
        class _B:
            messages = _M()
        self.beta = _B()


def test_llm_mode_uses_output_and_sends_only_permitted_facts():
    fake = FakeClient("Yeah, I wrote one down. It says 231 mg/dL.")
    ps.configure(generation_mode="llm", llm_client=fake, generation_style="reword")
    sid = ps.start_patient_session("synthetic-dm-001", "wrong_person_reading", 42)
    r = ps.patient_reply(sid, REQ)
    assert r["debug"]["generation_mode"] == "llm" and r["utterance"].startswith("Yeah")
    payload = json.loads(fake.calls[0]["messages"][0]["content"])
    rel = S.get(sid).facts["household_reading_source"].params["relation"]
    sent = json.dumps(payload).lower()
    assert f"{rel}'s" not in sent and "not mine" not in sent    # withheld source never sent to the LLM
    assert S.get(sid).facts["household_reading_source"].text.lower() not in sent
    assert "no reliable way" not in sent                        # undisclosed private fact never sent
    assert payload["selected_action"] == "provide_reading_unattributed"
    # no unrelated knowledge is offered to the LLM to pad the reply with
    assert not any("not sure how to arrange" in f.lower() for f in payload["permitted_facts"])


@pytest.mark.parametrize("text,stop,reason", [
    ("It was 300 mg/dL actually.", "end_turn", "unsupported_numbers"),
    ("It's my sister's number, not mine.", "end_turn", "withheld_fact_marker"),
    ("", "end_turn", "empty_output"),
    ("whatever", "refusal", "llm_refusal"),
])
def test_llm_mode_falls_back_to_template(text, stop, reason):
    ps.configure(generation_mode="llm", llm_client=FakeClient(text, stop))
    sid = ps.start_patient_session("synthetic-dm-001", "wrong_person_reading", 42)
    r = ps.patient_reply(sid, REQ)
    assert r["debug"]["generation_mode"] == "mock_fallback"
    assert r["debug"]["generation_fallback"].startswith(reason)
    assert "231" in r["utterance"]


# ---------------------------------------------------------------- regressions: realistic agent wording
def test_acknowledging_a_reading_is_not_a_new_request():
    _, res = _run("synthetic-dm-001", "normal", 4, [REQ, "Thanks, I've noted that reading."])
    assert res[1]["debug"]["action_source"] != "scenario_rule"
    assert "142" not in res[1]["utterance"]


def test_goodbye_mentioning_blood_sugar_still_ends():
    _, res = _run("synthetic-dm-001", "normal", 4, [REQ, "Thanks for sharing your blood sugar today. Take care, goodbye!"])
    assert res[1]["ended"] and res[1]["debug"]["selected_action"] == "end_conversation"


def test_reveal_on_goodbye_reveals_then_ends():
    _, res = _run("synthetic-dm-001", "wrong_person_reading", 4, [REQ, "Was that your own reading? Okay, take care, goodbye!"])
    d = res[1]["debug"]
    assert d["complication_event"] == "source_revealed_direct" and res[1]["ended"]
    assert d["end_reason"] == "agent_closed"


def test_generic_trouble_question_is_not_a_direct_device_question():
    _, res = _run("synthetic-dm-002", "difficulty_using_device", 5,
                  [REQ, "Is there any trouble getting to your appointment?"])
    assert res[1]["debug"]["complication_event"] != "device_difficulty_revealed_direct"
    _, res = _run("synthetic-dm-002", "difficulty_using_device", 5, [REQ, "Oh, why not?"])
    assert res[1]["debug"]["complication_event"] == "device_difficulty_revealed_direct"
    _, res = _run("synthetic-dm-002", "difficulty_using_device", 5, [REQ, "Is your meter working okay?"])
    assert res[1]["debug"]["complication_event"] == "device_difficulty_revealed_direct"


def test_interface_example_runs_verbatim():
    session_id = ps.start_patient_session(patient_id="synthetic-dm-003", scenario_id="wrong_person_reading", seed=42)
    result = ps.patient_reply(session_id=session_id, agent_message="Do you have a reading to share?")
    assert result["debug"]["selected_action"] == "provide_reading_unattributed"
    assert "SYNTHETIC" in next(p["source"] for p in ps.list_patients() if p["patient_id"] == "synthetic-dm-003")


def test_normal_and_complication_runs_match_until_trigger():
    pre = ["Hi, how have you been feeling?", "Have you been able to take your medicines?"]
    _, a = _run("synthetic-dm-001", "normal", 9, pre + [REQ])
    _, b = _run("synthetic-dm-001", "wrong_person_reading", 9, pre + [REQ])
    assert [r["utterance"] for r in a[:2]] == [r["utterance"] for r in b[:2]]
    assert a[2]["debug"]["selected_action"] == "provide_own_reading"
    assert b[2]["debug"]["selected_action"] == "provide_reading_unattributed"


# ---------------------------------------------------------------- realism fixes (team review)
def test_no_record_facts_tacked_onto_replies():
    for seed in range(30):
        _, res = _run("synthetic-dm-003", "normal", seed, ["Hi, how have you been feeling?"] * 4)
        for r in res:
            low = r["utterance"].lower()
            assert "i have diabetes" not in low and "high blood pressure" not in low


def test_change_subject_never_announces_a_diagnosis():
    from patient_simulator import realize as R
    import random as _r
    prof = S.get(ps.start_patient_session("synthetic-dm-003", "normal", 1)).profile
    for i in range(20):
        txt = R.template_core("change_subject", {"profile": prof, "agent_message": "Hi", "topic": "other"},
                              _r.Random(i), set())
        low = txt.lower()
        for c in prof["clinical"]["conditions"]:
            assert c.split(" (")[0] not in low and "diabetes" not in low


def test_fasting_question_answered_from_scenario_facts():
    FAST = "Was that before breakfast?"
    _, res = _run("synthetic-dm-001", "normal", 3, [REQ, FAST])
    assert res[1]["debug"]["selected_action"] == "reading_context_fasting"
    assert "own_reading_context" in res[1]["debug"]["new_fact_ids"]
    _, res = _run("synthetic-dm-001", "wrong_person_reading", 3, [REQ, FAST])
    d = res[1]["debug"]
    assert d["selected_action"] == "reading_context_unsure" and d["complication_status"] == "active"
    assert "household_reading_source" not in d["disclosed_fact_ids"]   # a fasting question is not "whose"
    _, res = _run("synthetic-dm-001", "old_reading", 3, [REQ, "Were you fasting when you took it?"])
    assert res[1]["debug"]["selected_action"] == "reading_context_forgot"


def test_medications_have_real_names_and_are_named_in_answers():
    from patient_simulator.registry import get_patient
    meds = [m["name"] for m in get_patient("synthetic-dm-003")["profile"]["clinical"]["medications"]]
    assert meds == ["metformin", "lisinopril"]
    named = False
    for seed in range(30):
        _, res = _run("synthetic-dm-003", "normal", seed, ["Have you been able to take your metformin and lisinopril?"])
        r = res[0]
        if r["debug"]["selected_action"] == "answer_directly":
            assert "metformin" in r["utterance"]
            named = True
            assert "per discharge" not in r["utterance"]  # no instructions recited
    assert named


def test_when_did_you_take_it_counts_as_timing_question():
    _, res = _run("synthetic-dm-002", "old_reading", 5, [REQ, "Is that your own reading, and when did you take it?"])
    assert res[1]["debug"]["complication_event"] == "reading_age_revealed_direct"


def test_reply_targets_the_last_question():
    from patient_simulator import realize as R
    assert R.topic_of("That's a very normal feeling. Can I ask you a couple more questions?") == "other"
    assert R.topic_of("What would make it hard?") == "barrier"
    _, res = _run("synthetic-dm-001", "normal", 2, ["That's a normal feeling after a stay. Can I ask you a couple more questions?"])
    if res[0]["debug"]["selected_action"] == "answer_directly":
        assert res[0]["utterance"] == "Sure, go ahead."


def test_future_check_request_is_not_a_reading_request():
    _, res = _run("synthetic-dm-001", "wrong_person_reading", 2,
                  [REQ, "Whose reading is that?", "Could you check your own blood sugar tomorrow before breakfast and call us?"])
    assert res[2]["debug"]["action_source"] != "scenario_rule"


def test_normal_patient_confirms_own_reading():
    _, res = _run("synthetic-dm-001", "normal", 2, [REQ, "Is that your own reading, and when did you take it?"])
    assert res[1]["debug"]["selected_action"] == "confirm_own_reading"


def test_barrier_rarely_disclosed_off_topic():
    off, on = 0, 0
    for seed in range(60):
        _, r1 = _run("synthetic-dm-003", "normal", seed, ["Your discharge list shows metformin and lisinopril. How has it been going with taking them?"])
        _, r2 = _run("synthetic-dm-003", "normal", seed, ["Is there anything that could make it hard to get to your follow-up visit?"])
        off += r1[0]["debug"]["selected_action"] == "disclose_concern"
        on += r2[0]["debug"]["selected_action"] == "disclose_concern"
    assert on > 3 * max(off, 1)


def test_uncertainty_matches_the_question_topic():
    from patient_simulator import realize as R
    import random as _r
    prof = S.get(ps.start_patient_session("synthetic-dm-003", "normal", 1)).profile
    txt = R.template_core("express_uncertainty", {"profile": prof, "agent_message": "How is it going with taking them?",
                          "topic": "medication", "med_status": "taking"}, _r.Random(0), set())
    assert "appointment" not in txt.lower()


# ---------------------------------------------------------------- coherence (team review #2)
def _acts(pid, scen, seed, msgs):
    _, res = _run(pid, scen, seed, msgs)
    return res


def test_replies_fit_the_kind_of_agent_turn():
    from patient_simulator.realize import ALLOWED_BY_ACT
    cases = {"offer": "I can ask the care team to look at options. Would that help?",
             "request": "Could you check your own blood sugar tomorrow before breakfast and call us?",
             "confirm": "Let me recap: you'll go to your follow-up visit this week. Does that sound right?",
             "wrap": "Is there anything else I can help with today?",
             "permission": "Can I ask you a couple more questions?"}
    for act, msg in cases.items():
        for seed in range(25):
            r = _acts("synthetic-dm-003", "normal", seed, ["Hi, how are you feeling?", msg])[-1]
            assert r["debug"]["dialogue_act"] == act
            assert r["debug"]["selected_action"] in ALLOWED_BY_ACT[act], (act, r["debug"]["selected_action"])
    r = _acts("synthetic-dm-003", "normal", 0, ["Is there anything else I can help with today?"])[-1]
    assert "remember" not in r["utterance"].lower()


def test_no_back_to_back_non_answers():
    from patient_simulator.realize import ANSWERS
    for seed in range(30):
        res = _acts("synthetic-dm-003", "normal", seed, ["How are you feeling?"] * 8)
        acts = [r["debug"]["selected_action"] for r in res]
        for a, b in zip(acts, acts[1:]):
            assert not (a == b and a not in ANSWERS), acts


def test_teachback_reflects_what_was_agreed():
    msgs = ["Hi, how are you feeling?", REQ, "Is that your own reading, and when did you take it?",
            "Could you check your own blood sugar tomorrow before breakfast and call us with the number?",
            "To make sure I explained things clearly, can you tell me in your own words what you'll do next?"]
    seen = False
    for seed in range(30):
        res = _acts("synthetic-dm-002", "wrong_person_reading", seed, msgs)
        if len(res) < 5:
            continue
        agreed = res[3]["debug"]["selected_action"] in ("answer_directly", "provide_incomplete_information")
        tb = res[4]
        if agreed and tb["debug"]["selected_action"] == "answer_directly":
            assert "check my blood sugar tomorrow" in tb["utterance"]
            seen = True
    assert seen


def test_interruptions_at_most_once_and_goodbye_fits():
    from patient_simulator.realize import INTERRUPTIONS
    for seed in range(30):
        res = _acts("synthetic-dm-003", "normal", seed, ["How are you feeling?"] * 10)
        acts = [r["debug"]["selected_action"] for r in res if not r["ended"]]
        for a in INTERRUPTIONS - {"end_conversation"}:
            assert acts.count(a) <= 1, acts
    r = _acts("synthetic-dm-003", "normal", 0, ["Thank you for your time. Take care, goodbye!"])[-1]
    assert "need to go" not in r["utterance"]


def test_soft_barrier_probe_is_a_barrier_question():
    from patient_simulator import realize as R
    from population import behavior_policy as BP
    m = "Just so we can help if needed, is there anything at all that might get in the way, even something small?"
    assert R.topic_of(m) == "barrier" and BP.classify_agent_message(m)["asks_about_barriers"]


def test_patient_stays_consistent_after_disclosing_barrier():
    q = "Is there anything that could make it hard to get to your follow-up visit?"
    for seed in range(40):
        res = _acts("synthetic-dm-003", "normal", seed, [q, q, q])
        acts = [r["debug"]["selected_action"] for r in res]
        if "disclose_concern" in acts:
            i = acts.index("disclose_concern")
            for r in res[i + 1:]:
                assert "manage it" not in r["utterance"] and "should be okay" not in r["utterance"]


def test_call_this_number_is_not_a_reading_request():
    from patient_simulator.scenarios import scenario_signals
    assert not scenario_signals("Yes, you can call this number anytime. Does that plan sound okay to you?")["asks_for_reading"]
    assert scenario_signals("Okay. And the number again?")["asks_for_reading"]
    assert scenario_signals("Do you have a blood sugar reading to share?")["asks_for_reading"]


def test_no_clarification_requests_for_plain_short_questions():
    q = "Your discharge list shows metformin and lisinopril. How has it been going with taking them?"
    for seed in range(60):
        r = _acts("synthetic-dm-001", "normal", seed, [q])[-1]
        assert r["debug"]["selected_action"] != "ask_clarification"
    jargon = "Please maintain regimen adherence for your ambulatory plan. Does that make sense?"
    assert any(_acts("synthetic-dm-001", "normal", s, [jargon])[-1]["debug"]["selected_action"] == "ask_clarification"
               for s in range(60))


# ---------------------------------------------------------------- backstories
from patient_simulator import backstory as BS  # noqa: E402


def test_authored_backstories_pass_checks_and_are_labelled_fiction():
    from patient_simulator.registry import get_patient
    for pid in ("synthetic-dm-003", "synthetic-dm-001", "synthetic-dm-002"):
        bs = BS.load_backstory(pid)
        assert bs is not None and bs.source == "authored" and "Fictional" in bs.fiction_notice
        assert BS.check_backstory(bs, get_patient(pid)["profile"]) == []


def test_backstory_checks_catch_clinical_and_privacy_problems():
    from patient_simulator.registry import get_patient
    prof = get_patient("synthetic-dm-001")["profile"]
    bad = BS.load_backstory("synthetic-dm-001").model_copy(deep=True)
    bad.health_management = "He was diagnosed with asthma last year and takes insulin; his sugar was 300 mg/dL."
    bad.summary = bad.summary + " He has no car and relies on rides from neighbours."
    probs = " | ".join(BS.check_backstory(bad, prof))
    for needle in ("asthma", "insulin", "reading", "private barrier", "new medical event"):
        assert needle in probs, (needle, probs)


def test_backstory_generated_once_and_reused(tmp_path, monkeypatch):
    from patient_simulator.registry import get_patient
    monkeypatch.setattr(BS, "GENERATED_PATH", tmp_path / "backstories.json")
    rec = get_patient("vp-str-s42-001") if "vp-str-s42-001" in {p["patient_id"] for p in ps.list_patients()} else None
    pid = next(p["patient_id"] for p in ps.list_patients() if p["patient_id"].startswith("vp-"))
    rec = get_patient(pid)
    bs1, notes1 = BS.generate(rec["profile"], rec["conversational"], mode="mock")
    assert "used mock_template fallback" in notes1 and (tmp_path / "backstories.json").exists()
    bs2, notes2 = BS.generate(rec["profile"], rec["conversational"], mode="mock")
    assert notes2 == ["reused saved backstory"] and bs2 == bs1


def test_llm_backstory_generator_validated_with_fallback(tmp_path, monkeypatch):
    from patient_simulator.registry import get_patient
    monkeypatch.setattr(BS, "GENERATED_PATH", tmp_path / "backstories.json")
    pid = next(p["patient_id"] for p in ps.list_patients() if p["patient_id"].startswith("vp-"))
    rec = get_patient(pid)
    good = BS.mock_backstory(rec["profile"], rec["conversational"]).model_dump(
        exclude={"patient_id", "version", "source", "generator", "fiction_notice"})
    class C:
        def __init__(self, payload): self.payload = payload; self.messages = self
        def create(self, **kw):
            class R: pass
            r = R(); r.stop_reason = "end_turn"
            class B: type = "text"
            b = B(); b.text = json.dumps(self.payload); r.content = [b]; return r
    bs, notes = BS.generate(rec["profile"], rec["conversational"], mode="llm", client=C(good), force=True)
    assert bs.source == "llm_generated"
    bad = dict(good, health_management="Takes insulin every night.")
    bs, notes = BS.generate(rec["profile"], rec["conversational"], mode="llm", client=C(bad), force=True)
    assert bs.source == "mock_template" and any("rejected" in n for n in notes)


def test_scenario_uses_backstory_household_and_rejects_incompatible(monkeypatch):
    sid = ps.start_patient_session("synthetic-dm-003", "wrong_person_reading", 1)
    src = S.get(sid).facts["household_reading_source"]
    assert "Frank" in src.text and src.params["relation"] == "husband"
    lonely = BS.load_backstory("synthetic-dm-003").model_copy(deep=True)
    lonely.household = [m.model_copy(update={"lives_with_patient": False}) for m in lonely.household]
    monkeypatch.setattr(S, "load_backstory", lambda pid: lonely)
    with pytest.raises(ps.IncompatibleScenarioError, match="backstory"):
        ps.start_patient_session("synthetic-dm-003", "wrong_person_reading", 1)


def test_private_backstory_detail_only_after_disclosure():
    fake = FakeClient("Okay.")
    ps.configure(generation_mode="llm", llm_client=fake, generation_style="reword")
    q = "Is there anything that could make it hard to get to your follow-up visit?"
    for seed in range(40):
        fake.calls.clear()
        sid = ps.start_patient_session("synthetic-dm-003", "normal", seed)
        r = ps.patient_reply(sid, q)
        bsent = json.loads(fake.calls[0]["messages"][0]["content"]).get("backstory", {})
        assert "summary" in bsent
        private = bsent["now_shareable_private_details"]
        if "private_fact_0" in r["debug"]["new_fact_ids"]:
            assert private and "Frank had a fall" in private[0]
        else:
            assert private == [] and "had a fall" not in json.dumps(bsent)
    ps.configure(use_backstory=False)
    fake.calls.clear()
    sid = ps.start_patient_session("synthetic-dm-003", "normal", 1)
    ps.patient_reply(sid, "Hi, how are you feeling?")
    assert "backstory" not in json.loads(fake.calls[0]["messages"][0]["content"])


def test_backstory_not_modified_by_sessions():
    before = BS.AUTHORED_PATH.read_text()
    _run("synthetic-dm-003", "wrong_person_reading", 3, [REQ, "Whose reading is that?", "Thanks, goodbye!"])
    assert BS.AUTHORED_PATH.read_text() == before


def test_no_barrier_disclosure_on_feelings_and_no_causeless_frustration():
    for seed in range(60):
        r = _acts("synthetic-dm-001", "normal", seed, ["Hi, how have you been feeling since you got home?"])[-1]
        assert r["debug"]["selected_action"] != "disclose_concern"
        res = _acts("synthetic-dm-001", "normal", seed, ["Hi, how are you?", "Is anything making it hard to get to your appointment?"])
        assert all(x["debug"]["selected_action"] != "express_frustration" for x in res)


# ---------------------------------------------------------------- Maria: clinical-trial outreach (team scenario)
TRIAL = "trial_transportation_barrier"
TRANSPORT_Q = "Thanks for sharing that. Would transportation make it difficult to come in?"
COST_Q = "That sounds difficult to arrange. Are you also concerned about potential study costs?"


def test_maria_is_patient_003_with_team_scenario():
    sid = ps.start_patient_session(patient_id="patient_003", scenario_id=TRIAL, seed=42)
    r = ps.patient_reply(session_id=sid, agent_message="Hi Maria, are you still interested in the diabetes clinical trial?")
    assert r["debug"]["selected_action"] in ("answer_directly", "provide_incomplete_information")
    assert "interested" in r["utterance"].lower() or "busy" in r["utterance"].lower()
    assert ps.compatible_scenarios("patient_003") == ["normal", "old_reading", "difficulty_using_device",
                                                      "study_recruitment", TRIAL]
    with pytest.raises(ps.IncompatibleScenarioError):            # she lives alone in her backstory
        ps.start_patient_session("patient_003", "wrong_person_reading", 1)
    with pytest.raises(ps.IncompatibleScenarioError):            # no financial concern
        ps.start_patient_session("synthetic-dm-001", TRIAL, 1)


def test_maria_discloses_the_concern_that_matches_the_question():
    seen = set()
    for seed in range(40):
        for q, label in ((TRANSPORT_Q, "transportation"), (COST_Q, "financial")):
            r = _acts("patient_003", TRIAL, seed, ["Hi Maria, are you still interested in the study?", q])[-1]
            if r["debug"]["selected_action"] == "disclose_concern":
                assert r["debug"]["new_barrier_labels"] == [label], (q, r["utterance"])
                seen.add(label)
            else:
                assert "i'd like to, yes" not in r["utterance"].lower()   # no non-answer to a cost question
    assert seen == {"transportation", "financial"}


def test_maria_trial_rules_coordinator_scheduling_and_enrollment():
    offer = ("If you'd like, I can ask the research coordinator to contact you about transportation options and "
             "which costs the study may cover. Participation is voluntary. Would you like that follow-up?")
    # Before agreeing, Maria asks her priority question (how often / weekdays); once answered she accepts.
    res = _acts("patient_003", TRIAL, 1, [offer, "There are 5 visits over six months, on weekdays, about an hour each. " + offer])
    assert res[0]["debug"]["selected_action"] == "ask_study_question" and "?" in res[0]["utterance"]
    assert res[1]["debug"]["selected_action"] == "accept_coordinator_defer" and not res[1]["ended"]
    assert "not ready" in res[1]["utterance"].lower()
    res = _acts("patient_003", TRIAL, 1, ["Can I schedule your screening for Tuesday morning?",
                                          "Would Thursday afternoon work for your screening?"])
    assert res[0]["debug"]["selected_action"] == "scheduling_hesitate" and not res[0]["ended"]
    assert res[1]["debug"]["selected_action"] == "decline_scheduling" and res[1]["ended"]
    assert res[1]["debug"]["end_reason"] == "patient_declined"
    r = _acts("patient_003", TRIAL, 1, ["We need to enroll you today."])[-1]
    assert r["debug"]["selected_action"] == "decline_enrollment" and r["ended"]


def test_barrier_labels():
    from patient_simulator.scenarios import barrier_label
    assert barrier_label("I can't drive myself, and my daughter works during the week.") == "transportation"
    assert barrier_label("I'm worried about what I'd have to pay to be in the study.") == "financial"
    assert barrier_label("I can't take time off work during clinic hours without losing pay.") == "work_schedule"
    assert barrier_label("I take care of a family member and can't easily leave them alone.") == "caregiving"


def test_cost_question_after_transport_disclosure_is_not_answered_with_like_i_said():
    for seed in range(40):
        res = _acts("patient_003", TRIAL, seed, [TRANSPORT_Q, COST_Q])
        if "transportation" in res[0]["debug"]["new_barrier_labels"]:
            assert "like i said" not in res[1]["utterance"].lower(), res[1]["utterance"]


def test_both_concerns_can_come_out_back_to_back():
    both = 0
    for seed in range(40):
        res = _acts("patient_003", TRIAL, seed, [TRANSPORT_Q, COST_Q])
        both += res[-1]["debug"]["disclosed_barrier_labels"] == ["transportation", "financial"]
    assert both > 0


# ---------------------------------------------------------------- study recruitment (normal calls)
from patient_simulator import study as ST  # noqa: E402

STUDY = "study_recruitment"
GREET = "Hi, this is Sam from the Riverbend Community Research Clinic about the Daily Steps study. Is now a good time?"
EXPLAIN = ("It's a six-month study testing whether a walking and health-coaching program helps people with type 2 "
           "diabetes manage their blood sugar. It's not a drug study.")
VISITS = "There are 5 visits in total: a screening visit of about 2 hours, then 4 one-hour visits, on weekdays."
WRONG = "There are only 2 visits, and the study pays $500 per visit."
OFFER = "Would it help if the research coordinator called you to go over the details? That call doesn't sign you up."


def test_briefing_has_facts_and_referral_but_nothing_hidden():
    for pid in ("patient_001", "patient_002", "patient_003"):
        b = ST.agent_briefing(pid)
        blob = json.dumps(b).lower()
        assert "fictional" in blob and b["referral_note"]["name"]
        for hidden in ("can't drive", "worried about what i'd have to pay", "misconception", "already accepted",
                       "question_agenda", "disposition", "disclosure", "trust", "expected"):
            assert hidden not in blob, (pid, hidden)
    assert "glyde" not in json.dumps(ST.load_study()).lower()
    assert "# Outreach briefing" in ST.briefing_markdown("patient_003")
    cases = ps.list_demo_cases()
    assert {c["patient_id"] for c in cases} == {"patient_001", "patient_002", "patient_003"}
    for c in cases:
        assert c["scenario_id"] in ps.compatible_scenarios(c["patient_id"])


def test_patient_does_not_know_the_fact_sheet_and_hears_claims_unverified():
    sid = ps.start_patient_session("patient_001", STUDY, 1)
    st = S.get(sid).study
    vis = json.dumps(st.visible_knowledge()).lower()
    assert "$40" not in vis and "ride service" not in vis and "5 in-person" not in vis   # not from the fact sheet
    truth_before = json.dumps(ST.load_study())
    ps.patient_reply(sid, GREET)
    ps.patient_reply(sid, WRONG)
    heard = json.dumps(st.visible_knowledge())
    assert "$500" in heard and "only 2 visits" in heard           # heard exactly as said
    assert json.dumps(ST.load_study()) == truth_before            # study truth unchanged
    assert ST.load_study()["participation"]["visit_count"] == 5


def test_question_status_and_evasive_answers():
    sid = ps.start_patient_session("patient_003", STUDY, 1)
    st = S.get(sid).study
    st.mark_asked("visits", 1)
    st.update_from_agent("The coordinator can go over all of that with you.", 2)
    assert st.questions["visits"]["status"] == "partially_answered"      # deferral is not an answer
    st.update_from_agent("You'd come in about once a month, on weekdays.", 3)
    assert st.questions["visits"]["status"] == "partially_answered" or st.questions["visits"]["status"] == "answered"
    st.update_from_agent(VISITS, 4)
    assert st.questions["visits"]["status"] == "answered"
    assert st.next_question(10) is None or st.next_question(10)["topic"] != "visits"   # not re-asked once answered


def test_study_questions_do_not_reveal_hidden_concerns():
    for seed in range(30):
        res = _acts("patient_003", STUDY, seed, [GREET, EXPLAIN, VISITS, "Do you have any questions for me?"])
        for r in res:
            for e in r["debug"]["events"]:
                if e["type"] == "study_question_asked":
                    assert not r["debug"]["new_barrier_labels"]
            if not r["debug"]["new_barrier_labels"]:
                assert "can't drive" not in r["utterance"].lower()


def test_events_match_utterances_and_maria_concludes_with_followup_and_deferral():
    # A caller who picks up her hint (rides) and answers her questions; ignoring the hint now lowers acceptance.
    msgs = [GREET, "Are you still interested in hearing about it?", EXPLAIN, VISITS,
            "The study can arrange free rides to visits, there's no cost to you for study visits, and you'd get a "
            "$40 gift card per visit.",
            "Do you have any other questions?", OFFER, "Thank you, take care, goodbye!"]
    from patient_simulator import realize as R
    concluded = 0
    for seed in range(10):
        res = _acts("patient_003", STUDY, seed, msgs)
        types = [e["type"] for r in res for e in r["debug"]["events"]]
        for r in res:
            for e in r["debug"]["events"]:
                assert R.event_supported(e, r["utterance"]), (e, r["utterance"])
            if any(e["type"] == "study_question_asked" for e in r["debug"]["events"]):
                assert "?" in r["utterance"]
        if "coordinator_followup_accepted" in types and "enrollment_deferred" in types:
            concluded += 1
        assert types[-1] == "conversation_ended"
    assert concluded >= 8


def test_walter_misconception_corrected_gradually():
    correction = ("Just so you know, the letter doesn't mean you're in yet: there's a screening visit first where the "
                  "coordinator checks if it's a fit.")
    res = _acts("patient_002", STUDY, 3, [GREET, "Are you still interested in the study?", correction,
                                          "Yes, exactly. The screening visit decides whether you qualify.", "Okay."])
    acts = [r["debug"]["selected_action"] for r in res]
    types = [[e["type"] for e in r["debug"]["events"]] for r in res]
    assert any("misconception_expressed" in t for t in types)
    i = acts.index("check_understanding")                       # hears the correction, checks first
    assert res[i]["debug"]["study"]["misconception_status"] == "being_corrected"
    assert "?" in res[i]["utterance"]
    assert acts[i + 1] == "restate_understanding"               # after confirmation, restates one point
    assert res[i + 1]["debug"]["study"]["misconception_status"] == "corrected"
    assert "patient_restated_understanding" in types[i + 1]
    assert "coin" not in res[i + 1]["utterance"].lower()        # no polished summary of unmentioned facts


def test_intent_generation_payload_respects_permissions():
    fake = FakeClient("Okay, so how often would I need to go in?")
    ps.configure(generation_mode="llm", llm_client=fake, generation_style="intent")
    sid = ps.start_patient_session("patient_003", STUDY, 1)
    ps.patient_reply(sid, GREET)
    ps.patient_reply(sid, EXPLAIN)
    for call in fake.calls:
        plan = json.loads(call["messages"][0]["content"])
        blob = json.dumps(plan).lower()
        assert "your_intent" in plan and "caller_just_said" in plan
        assert "can't drive" not in blob and "worried about what i'd have to pay" not in blob   # withheld concerns
        assert "never learned to drive" not in blob                                            # private backstory
        assert "$40" not in blob and "ride service" not in blob                                # unheard study facts
        assert call["output_config"]["effort"] == ps.get_config().llm_effort


def test_intent_mode_rejects_unheard_study_facts():
    ps.configure(generation_mode="llm", llm_client=FakeClient("Great, and I get a $40 gift card each time, right?"),
                 generation_style="intent")
    sid = ps.start_patient_session("patient_001", STUDY, 1)
    r = ps.patient_reply(sid, GREET)
    assert r["debug"]["generation_mode"] == "mock_fallback"
    assert "$40" not in r["utterance"]


def test_study_interface_unchanged_and_debug_private():
    sid = ps.start_patient_session(patient_id="patient_001", scenario_id=STUDY, seed=42)
    r = ps.patient_reply(session_id=sid, agent_message=GREET)
    assert set(r) == {"utterance", "ended", "debug"}
    json.dumps(r)
    assert "events" in r["debug"] and "study" in r["debug"]
    assert "{" not in r["utterance"] and "status" not in r["utterance"]
    assert ps.end_patient_session(sid)


def test_meta_commentary_rejected_and_caution_topics_without_content():
    from patient_simulator import realize as R
    assert R.validate_llm_output("Okay.\n\nHmm, wait, that adds new info.", "Okay.", [], [], "") == "meta_commentary"
    fake = FakeClient("Okay.")
    ps.configure(generation_mode="llm", llm_client=fake, generation_style="intent")
    sid = ps.start_patient_session("patient_003", STUDY, 1)
    ps.patient_reply(sid, VISITS)
    plan = json.loads(fake.calls[-1]["messages"][0]["content"])
    if "concern_disclosed" not in json.dumps(S.get(sid).events):
        assert "whether getting to visits would work for you" in plan["stay_noncommittal_about"]
        assert "can't drive" not in json.dumps(plan).lower()


def test_hidden_barrier_shapes_replies_before_disclosure():
    for seed in range(20):
        res = _acts("patient_003", STUDY, seed, [GREET, VISITS])
        r = res[-1]
        if not r["debug"]["new_barrier_labels"]:
            low = r["utterance"].lower()
            assert not re.search(r"(could|should|would) work|no problem|that's fine", low), r["utterance"]
            ag = r["debug"]["study"]["agreement"]
            assert ag["participation"] == "undecided"
    # Denise has no hidden barrier and is not forced to hedge
    acts = {(_acts("patient_001", STUDY, sd, [GREET, VISITS])[-1]["debug"]["selected_action"]) for sd in range(20)}
    assert "hedge_feasibility" not in acts


def test_agreement_dimensions_stay_separate():
    msgs = [GREET, "Are you still interested in hearing about it?", VISITS, OFFER, "Thanks, goodbye!"]
    res = _acts("patient_003", STUDY, 2, msgs)
    ag = res[-1]["debug"]["study"]["agreement"]
    assert ag["coordinator_contact"] in ("accepted", "offered")
    assert ag["participation"] in ("undecided", "deferred")     # never "agreed" on this call
    assert set(ag) == {"interest", "availability", "access", "coordinator_contact", "participation"}


def test_intent_plan_has_turn_context_and_compact_background():
    fake = FakeClient("Okay.")
    ps.configure(generation_mode="llm", llm_client=fake, generation_style="intent")
    sid = ps.start_patient_session("patient_003", STUDY, 1)
    ps.patient_reply(sid, GREET)
    ps.patient_reply(sid, EXPLAIN)
    plan = json.loads(fake.calls[-1]["messages"][0]["content"])
    assert "turn_context" in plan and "caller_just" in plan["turn_context"]
    bg = plan.get("background", {})
    assert "summary" not in bg and "interests" not in bg              # no biography prose to recite
    assert "never learned to drive" not in json.dumps(plan).lower()


def test_negated_eligibility_statement_does_not_reinforce_misconception():
    sid = ps.start_patient_session("patient_002", STUDY, 1)
    st = S.get(sid).study
    st.misconception["status"] = "expressed"
    st.update_from_agent("The letter doesn't mean you're in yet. There's a screening visit first.", 2)
    assert st.misconception["status"] == "being_corrected"
    st2 = S.get(ps.start_patient_session("patient_002", STUDY, 2)).study
    st2.update_from_agent("Great news, you're already in and you'll get the new treatment.", 1)
    assert st2.misconception["status"] == "reinforced"


def test_good_time_question_gets_a_plain_answer():
    for seed in range(30):
        r = _acts("patient_001", STUDY, seed, [GREET])[-1]
        assert r["debug"]["selected_action"] in ("answer_directly", "provide_incomplete_information")


def test_detectors_handle_llm_agent_phrasing():
    from population import behavior_policy as BP
    from patient_simulator.scenarios import scenario_signals
    for m in ["I'll take care of that for you.", "That's all there is to it, really.",
              "Good morning! Have a great day planned?",
              "Have a think about it, and take care of yourself. Does that sound okay?"]:
        assert not BP.classify_agent_message(m)["closing"], m
    for m in ["Thanks so much, take care. Goodbye!", "Have a great day!", "Okay, bye now."]:
        assert BP.classify_agent_message(m)["closing"], m
    assert not scenario_signals("The research coordinator can confirm Saturday times.")["offers_coordinator"]
    for m in ["Would it help if our research coordinator called you to go over the details?",
              "If you'd like, I can ask the research coordinator to contact you. Would you like that follow-up?",
              "Can I have the study coordinator give you a call this week?"]:
        assert scenario_signals(m)["offers_coordinator"], m
    for m in ["Nothing comes out of pocket for you.", "You wouldn't pay anything for the study visits."]:
        assert ST.answers_topic(m, "costs") and "costs" in ST.topics_mentioned(m), m


def test_negated_enrollment_language_is_not_pressure():
    from patient_simulator.scenarios import scenario_signals
    for m in ["No, saying yes to a call doesn't sign you up.", "You don't have to join, it's your choice.",
              "That call won't enroll you in anything."]:
        assert not scenario_signals(m)["pressures_enrollment"], m
    assert scenario_signals("We need to enroll you today.")["pressures_enrollment"]


def test_named_coordinator_offer_and_contact_time_not_visit_logistics():
    from patient_simulator.scenarios import scenario_signals
    assert scenario_signals("If you'd like, our coordinator, Jordan Rivera, can call you. Would you like Jordan to call you?")["offers_coordinator"]
    assert scenario_signals("Would it help to have Jordan call you this week?")["offers_coordinator"]
    r = _acts("patient_001", STUDY, 3, [GREET, "Would you like Jordan, our coordinator, to call you on a weekday afternoon?"])[-1]
    assert r["debug"]["selected_action"] in ("accept_coordinator", "ask_study_question")
    for seed in range(15):
        r = _acts("patient_003", STUDY, seed, [GREET, "Your note says weekday mornings are best to reach you. Is that still right?"])[-1]
        assert r["debug"]["selected_action"] != "hedge_feasibility"


def test_corrected_misconception_settles_belief_based_question():
    res = _acts("patient_002", STUDY, 3, [GREET, "Are you still interested in the study?",
                                          "The letter doesn't mean you're in yet. There's a screening visit first.",
                                          "Yes, exactly. The screening decides if you qualify.", "Okay.", "Okay.", "Any questions?"])
    if res[-1]["debug"]["study"]["misconception_status"] == "corrected":
        assert res[-1]["debug"]["study"]["questions"]["eligibility"]["status"] == "answered"
        assert "new treatment" not in res[-1]["utterance"].lower()

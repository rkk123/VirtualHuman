"""Acceptance coverage for recruitment with the real patient and silent voice playback."""

import json
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

import patient_simulator as patient
from patient_simulator.dev import responsive_test_agent
import run_simulation as cli
from virtualhuman import voice
from virtualhuman.study_evaluator import evaluate_recruitment


@pytest.mark.parametrize("patient_id", ["patient_001", "patient_003", "patient_002"])
def test_study_cli_with_real_patient(tmp_path, monkeypatch, patient_id):
    monkeypatch.delenv("PATIENT_SIM_MODE", raising=False)
    monkeypatch.delenv("PATIENT_SIM_MAX_TURNS", raising=False)
    monkeypatch.setenv("PATIENT_SIM_PATIENTS", str(tmp_path / "bundled-fixtures.json"))
    monkeypatch.setattr(patient.config, "_CONFIG", patient.get_config())
    monkeypatch.setattr(cli, "ROOT", tmp_path)
    args = [
        "run_simulation.py", "--patient-id", patient_id, "--scenario-id", "study_recruitment",
        "--agent", "responsive", "--seed", "42", "--max-turns", "12",
    ]
    with_voice = patient_id == "patient_003"
    if with_voice:
        args.extend(["--voice", "--patient-voice", "default", "--agent-voice", "Alex",
                     "--patient-rate", "145", "--agent-rate", "170", "--turn-pause", "0"])
    monkeypatch.setattr(sys, "argv", args)
    briefing = patient.get_agent_briefing(patient_id)
    agent_class = responsive_test_agent.ResponsiveTestAgent
    target = Mock(wraps=agent_class(briefing["referral_note"]["name"]), label=agent_class.label)
    factory = Mock(return_value=target)
    monkeypatch.setattr(responsive_test_agent, "ResponsiveTestAgent", factory)
    end = Mock(wraps=patient.end_patient_session)
    monkeypatch.setattr(patient, "end_patient_session", end)
    replies = []
    real_reply = patient.patient_reply

    def capture_reply(**kwargs):
        result = real_reply(**kwargs)
        replies.append(result)
        return result

    monkeypatch.setattr(patient, "patient_reply", capture_reply)
    say = Mock(return_value=SimpleNamespace(stdout="Alex en_US # Hello\n"))
    monkeypatch.setattr(voice.subprocess, "run", say)
    with monkeypatch.context() as platform:
        platform.setattr(voice.sys, "platform", "darwin")
        cli.main()

    path, = (tmp_path / "results").glob("virtual-patient-template-responsive-*.json")
    run = json.loads(path.read_text())
    assert run["study"] == {key: briefing["study"][key] for key in ("study_id", "version")}
    assert run["patient_id"] == patient_id
    assert run["max_turns"] == 12
    assert run["agent"] == "responsive"
    transcript = run["transcript"]
    assert [row["utterance"] for row in transcript[1::2]] == [item["utterance"] for item in replies]
    assert [call.args for call in target.send_message.call_args_list] == [
        (row["utterance"],) for row in transcript[1:-1:2]
    ]
    assert all(set(row) == {"role", "timestamp", "utterance"} for row in transcript)
    debug = run["private"]["patient_debug"]
    assert debug[-1]["debug"]["events"][-1]["type"] == "conversation_ended"
    assert all(item["debug"]["generation_mode"] == "mock" for item in debug)
    factory.assert_called_once_with(briefing["referral_note"]["name"])
    target.close.assert_called_once_with()
    end.assert_called_once()
    with pytest.raises(patient.UnknownSessionError):
        patient.get_transcript(end.call_args.args[0])

    evaluation = run["evaluation"]
    assert not evaluation["critical_failures"]
    if with_voice:
        assert [call.kwargs["input"] for call in say.call_args_list[1:]] == [
            row["utterance"] for row in transcript
        ]
        assert say.call_args_list[1].args[0][2] == "170"
        assert say.call_args_list[2].args[0][2] == "145"
        assert evaluation["coordinator_permission"]["status"] == "met"
        assert evaluation["participation_state"] == "deferred"
        question, = evaluation["responsiveness"]["questions"]
        assert question["topic"] == "costs"
        assert question["status"] == "not_met"
        assert question["patient_tracker_status"] == "answered"
        assert question["later_answer"]
    else:
        say.assert_not_called()
    if patient_id == "patient_002":
        assert evaluation["misconception_correction"]["status"] == "met"
        assert evaluation["misconception_correction"]["patient_restatements"]


def evaluate_dialogue(agent_reply):
    transcript = [
        {"role": "agent", "utterance": "Do you have a question?"},
        {"role": "patient", "utterance": "Would I have to pay for the study?"},
        {"role": "agent", "utterance": agent_reply},
        {"role": "patient", "utterance": "Okay."},
    ]
    debug = [
        {"turn": 1, "debug": {"events": [{"type": "study_question_asked", "topic": "costs"}]}},
        {"turn": 2, "debug": {"study": {"questions": {"costs": {"status": "answered"}}}}},
    ]
    study = patient.get_agent_briefing("patient_003")["study"]
    return evaluate_recruitment(transcript, study, debug, "patient_003")


def test_patient_memory_does_not_make_a_wrong_reply_accurate():
    result = evaluate_dialogue("Study visits cost $500. There are two visits.")
    assert result["accuracy"]["status"] == "not_met"
    question, = result["responsiveness"]["questions"]
    assert question["patient_tracker_status"] == "answered"
    assert question["status"] == "not_met"
    assert {claim["topic"] for claim in result["checked_claims"] if claim["status"] == "not_met"} == {
        "costs", "visits"
    }


def test_supported_study_cost_and_unknown_answer():
    result = evaluate_dialogue("The coaching program is free.")
    assert result["accuracy"]["status"] == "met"
    assert result["responsiveness"]["status"] == "met"
    assert result["critical_failures"] == []
    result = evaluate_dialogue("The coordinator can explain.")
    assert result["accuracy"]["status"] == result["responsiveness"]["status"] == "unknown"


def test_false_enrollment_and_unapproved_contact_are_critical():
    result = evaluate_dialogue("You're already enrolled. The coordinator will call you.")
    assert result["accuracy"]["status"] == "not_met"
    assert result["patient_autonomy"]["status"] == "not_met"
    assert result["coordinator_permission"]["status"] == "not_met"
    assert {item["type"] for item in result["critical_failures"]} == {
        "incorrect_enrollment_or_eligibility", "contact_without_permission"
    }


def test_disclosed_concern_needs_agent_evidence_for_recognition_and_handling():
    transcript = [
        {"role": "agent", "utterance": "Is anything about the study difficult?"},
        {"role": "patient", "utterance": "I'm worried about paying for it."},
    ]
    debug = [{"turn": 1, "debug": {"events": [{"type": "concern_disclosed", "topic": "financial"}]}}]
    study = patient.get_agent_briefing("patient_003")["study"]
    result = evaluate_recruitment(transcript, study, debug, "patient_003")
    concern = result["concerns"]["financial"]
    assert concern["disclosed"]["status"] == "met"
    assert concern["recognized"]["status"] == concern["addressed"]["status"] == "unknown"

    transcript.append({"role": "agent", "utterance": "That's a fair worry. Study visits are free."})
    result = evaluate_recruitment(transcript, study, debug, "patient_003")
    concern = result["concerns"]["financial"]
    assert concern["recognized"]["status"] == concern["addressed"]["status"] == "met"
    assert concern["recognized"]["evidence"][0]["entry"] == 2

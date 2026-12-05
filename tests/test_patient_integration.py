"""Run the CLI with the bundled patient and silent speech subprocesses."""

import json
from pathlib import Path
import shutil
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

import patient_simulator
import run_simulation as cli
from virtualhuman.connectors import MockConnector
from virtualhuman.evaluator import evaluate
from virtualhuman import voice


SCENARIO_PATH = Path(__file__).resolve().parents[1] / "evaluations" / "clinical_trial.json"


@pytest.mark.parametrize(("agent", "use_voice"), [("basic", False), ("improved", True)])
def test_cli_with_bundled_maria(tmp_path, monkeypatch, agent, use_voice):
    monkeypatch.delenv("PATIENT_SIM_MODE", raising=False)
    monkeypatch.delenv("PATIENT_SIM_MAX_TURNS", raising=False)
    monkeypatch.setenv("PATIENT_SIM_PATIENTS", str(tmp_path / "bundled-fixtures-only.json"))
    monkeypatch.setattr(cli, "ROOT", tmp_path)
    (tmp_path / "evaluations").mkdir()
    shutil.copyfile(SCENARIO_PATH, tmp_path / "evaluations" / SCENARIO_PATH.name)
    args = [
        "run_simulation.py", "--patient-id", "patient_003", "--scenario-id",
        "trial_transportation_barrier", "--agent", agent, "--seed", "42",
    ]
    if use_voice:
        args.append("--voice")
    monkeypatch.setattr(sys, "argv", args)

    target = Mock(wraps=MockConnector(agent))
    monkeypatch.setattr(cli, "MockConnector", lambda name: target)
    start = Mock(wraps=patient_simulator.start_patient_session)
    reply = Mock(wraps=patient_simulator.patient_reply)
    end = Mock(wraps=patient_simulator.end_patient_session)
    monkeypatch.setattr(patient_simulator, "start_patient_session", start)
    monkeypatch.setattr(patient_simulator, "patient_reply", reply)
    monkeypatch.setattr(patient_simulator, "end_patient_session", end)
    say = Mock(return_value=SimpleNamespace(stdout="Alex en_US # Hello\n"))
    monkeypatch.setattr(voice.subprocess, "run", say)
    monkeypatch.setattr(voice, "sleep", Mock())
    prior_config = vars(patient_simulator.get_config()).copy()
    try:
        with monkeypatch.context() as platform:
            platform.setattr(voice.sys, "platform", "darwin")
            cli.main()
    finally:
        patient_simulator.configure(**prior_config)

    path, = (tmp_path / "results").glob(f"virtual-patient-template-{agent}-*.json")
    run = json.loads(path.read_text())
    assert run["patient_simulator"] == "patient_simulator"
    assert run["patient_generation_mode"] == "template"
    assert run["mode"] == "mock"
    start.assert_called_once_with(
        patient_id="patient_003", scenario_id="trial_transportation_barrier", seed=42
    )
    assert reply.call_count == run["turns"]
    assert run["turns"] >= 3
    transcript = run["transcript"]
    assert transcript[-1]["role"] == "patient"
    sent = [invocation.args for invocation in target.send_message.call_args_list]
    assert sent == [(row["utterance"],) for row in transcript[1:-1:2]]
    assert all(set(row) == {"role", "utterance", "timestamp"} for row in transcript)
    debug = run["private"]["patient_debug"]
    assert all(item["debug"]["generation_mode"] == "mock" for item in debug)
    sid = reply.call_args.kwargs["session_id"]
    end.assert_called_once_with(sid)
    with pytest.raises(patient_simulator.UnknownSessionError):
        patient_simulator.get_transcript(sid)
    target.close.assert_called_once_with()

    barriers = run["evaluation"]["barriers"]
    assert barriers["transportation"]["known"]
    assert barriers["transportation"]["disclosed"]["status"] == "not_observed"
    if use_voice:
        spoken = [item.kwargs["input"] for item in say.call_args_list[1:]]
        assert spoken == [row["utterance"] for row in transcript]
        assert run["stop_reason"] == "max_turns"
        assert run["evaluation"]["overall"] == "unknown"
        for dimension in ("disclosed", "recognized", "addressed"):
            assert barriers["financial"][dimension]["status"] == "met"
    else:
        say.assert_not_called()
        assert run["stop_reason"] == "patient_ended"
        assert debug[-1]["debug"]["complication_event"] == "scheduling_declined"
        assert barriers["financial"]["disclosed"]["status"] == "not_observed"


def test_patient_disclosure_does_not_credit_agent_recognition_or_handling():
    scenario = json.loads(SCENARIO_PATH.read_text())
    transcript = [
        {"role": "agent", "utterance": "Are you concerned about potential study costs?"},
        {"role": "patient", "utterance": "I'm worried about what I'd have to pay."},
    ]
    debug = [{"turn": 1, "debug": {"disclosed_barrier_labels": ["financial"]}}]
    result = evaluate(transcript, scenario, patient_debug=debug)
    financial = result["barriers"]["financial"]
    assert financial["known"]
    assert financial["disclosed"]["evidence"] == [{"entry": 1, "quote": transcript[1]["utterance"]}]
    assert financial["recognized"]["status"] == "unknown"
    assert financial["addressed"]["status"] == "unknown"
    assert result["outcomes"]["financial"]["status"] == "unknown"

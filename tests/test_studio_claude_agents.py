"""Studio Claude and offline modes use one catalog and execution path."""

import importlib.machinery
import json
import sys
from types import ModuleType, SimpleNamespace
from unittest import mock

import pytest

import patient_simulator as ps
from studio import serve


@pytest.fixture(autouse=True)
def template_patients(monkeypatch):
    monkeypatch.setenv("PATIENT_SIM_MODE", "mock")
    yield
    ps.cleanup_sessions(finished_only=False)
    ps.configure(reload_env=True, llm_client=None)


def test_catalog_lists_live_mode_on_the_three_enrollment_agents():
    cat = serve.catalog()
    by = {a["agent"]: a for a in cat["agents"]}
    assert set(serve.ENROLLMENT) == {"enrollment_rushed", "enrollment_basic", "enrollment_skilled"}
    assert not set(serve.CLAUDE_ALIASES).intersection(by)
    for key in serve.ENROLLMENT:
        assert by[key]["agent_modes"] == ["offline", "llm"]
        assert by[key]["default_max_turns"] == 7
        assert set(by[key]["cases"]) == {"patient_001", "patient_002", "patient_003"}
        assert all(v == ["study_recruitment"] for v in by[key]["cases"].values())
    assert isinstance(cat["anthropic_key"], bool)


@pytest.mark.parametrize("agent, options", [
    ("enrollment_skilled", {"agent_mode": "llm"}),
    ("claude-skilled", {}),
])
def test_missing_key_gives_a_clear_error(monkeypatch, agent, options):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    with pytest.raises(ValueError, match="ANTHROPIC_API_KEY"):
        serve.run_one(agent, "patient_003", "study_recruitment", **options)


@pytest.mark.parametrize(("agent", "options", "budget"), [
    ("enrollment_basic", {"agent_mode": "llm", "max_turns": 6}, 6),
    ("claude-basic", {}, 7),
])
def test_run_saves_scored_claude_result_with_real_usage_accounting(monkeypatch, tmp_path, agent, options, budget):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-not-used")
    monkeypatch.setattr(serve, "RESULTS", tmp_path)
    lines = iter([
        "Hi Maria, this is Sam from Riverbend. Is now a good time?",
        "It's a walking and coaching study, not a drug study.",
        "Would you like our coordinator to call you? It doesn't sign you up.",
    ])

    def reply(**kwargs):
        return SimpleNamespace(
            stop_reason="end_turn",
            content=[SimpleNamespace(type="text", text=next(lines, "Thank you. Goodbye."))],
            usage=SimpleNamespace(input_tokens=13, output_tokens=7, cache_read_input_tokens=11,
                                  cache_creation_input_tokens=5),
        )

    client = SimpleNamespace(messages=SimpleNamespace(create=mock.Mock(side_effect=reply)))
    sdk = ModuleType("anthropic")
    sdk.__spec__ = importlib.machinery.ModuleSpec("anthropic", loader=None)
    sdk.Anthropic = mock.Mock(return_value=client)
    monkeypatch.setitem(sys.modules, "anthropic", sdk)

    playback = mock.Mock(**{"status.return_value": {"provider": "macos"}})
    with mock.patch.object(serve, "voice_run") as voice_run:
        voice_run.return_value.__enter__.return_value = playback
        result = serve.run_one(agent, "patient_003", "study_recruitment", voice=True,
                               model="test-model", effort="medium", **options)
    assert playback.speak.call_args_list == [
        mock.call(turn["role"], turn["utterance"]) for turn in result["transcript"]
    ]
    assert result["agent"] == "enrollment_basic" and result["mode"] == "live"
    assert result["agent_mode"] == "llm" and result["max_turns"] == budget
    assert result["model"] == "test-model" and result["effort"] == "medium"
    claude = result["claude"]
    assert {k: claude[k] for k in ("model", "effort", "turn_budget")} == {
        "model": "test-model", "effort": "medium", "turn_budget": budget
    }
    requests = client.messages.create.call_count
    assert requests > 0
    assert claude["usage"] == {
        "requests": requests, "input_tokens": 13 * requests, "output_tokens": 7 * requests,
        "cache_read_input_tokens": 11 * requests, "cache_creation_input_tokens": 5 * requests,
    }
    request = client.messages.create.call_args.kwargs
    assert request["model"] == "test-model"
    assert request["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert "Riverbend Daily Steps Study" in request["system"][0]["text"]
    assert "Question agenda" not in request["system"][0]["text"]
    assert "accuracy" in result["evaluation"]
    path, = tmp_path.glob("live-enrollment_basic-*.json")
    assert json.loads(path.read_text())["claude"] == claude
    assert serve.saved_runs()[0]["claude"] == claude
    assert "private" not in serve.saved_runs()[0]


def test_static_files_are_not_cached():
    import threading
    import urllib.request
    from http.server import ThreadingHTTPServer
    srv = ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        for path, marker in (("/studio.js", b"STUDY_CHECKS"), ("/runs.js", b"window.VH_CATALOG")):
            with urllib.request.urlopen(f"http://127.0.0.1:{srv.server_port}{path}", timeout=5) as r:
                assert r.headers.get_all("Cache-Control") == ["no-store"]
                assert marker in r.read()
    finally:
        srv.shutdown()
        srv.server_close()

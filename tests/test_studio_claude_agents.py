"""Studio: Svetlana's Claude study-recruitment agents (fake model, no network)."""
import tempfile
from pathlib import Path
from unittest import mock

import pytest

import patient_simulator as ps
from studio import serve
from virtualhuman.enrollment_agent import EnrollmentAgent


@pytest.fixture(autouse=True)
def template_patients(monkeypatch):
    monkeypatch.setenv("PATIENT_SIM_MODE", "mock")
    yield
    ps.cleanup_sessions(finished_only=False)
    ps.configure(reload_env=True, llm_client=None)


def test_catalog_lists_the_claude_agents_on_the_recruitment_patients():
    cat = serve.catalog()
    by = {a["agent"]: a for a in cat["agents"]}
    for k in serve.CLAUDE:
        assert by[k]["mode"] == "live"
        assert set(by[k]["cases"]) == {"patient_001", "patient_002", "patient_003"}
        assert all(v == ["study_recruitment"] for v in by[k]["cases"].values())
    assert "anthropic_key" in cat


def test_missing_key_gives_a_clear_error(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    with pytest.raises(ValueError, match="ANTHROPIC_API_KEY"):
        serve.run_one("claude-skilled", "patient_003", "study_recruitment")


def test_run_saves_a_scored_result_with_usage(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-not-used")
    lines = iter(["Hi Maria, this is Sam from the Riverbend study team. Is now a good time?",
                  "It's a walking and coaching study, not a drug study.",
                  "Would you like our coordinator, Jordan, to call you? It doesn't sign you up."])
    monkeypatch.setattr(EnrollmentAgent, "_call_model",
                        lambda self, note: next(lines, "Thank you so much for your time. Take care, goodbye."))
    with tempfile.TemporaryDirectory() as d, mock.patch.object(serve, "RESULTS", Path(d)):
        r = serve.run_one("claude-basic", "patient_003", "study_recruitment")
        assert r["agent"] == "claude-basic" and r["max_turns"] == 7
        assert r["claude"]["turn_budget"] == 7 and "usage" in r["claude"]
        assert "accuracy" in r["evaluation"]
        assert list(Path(d).glob("live-claude-basic-*.json"))


def test_static_files_are_not_cached():
    import threading
    import urllib.request
    from http.server import ThreadingHTTPServer
    srv = ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{srv.server_port}/studio.js") as r:
            assert r.headers["Cache-Control"] == "no-store"
            assert b"studyView" in r.read()      # study-recruitment runs are mapped for display
    finally:
        srv.shutdown()

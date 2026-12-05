"""Patients built in Studio: build, validate, save, list, run, delete (template wording, no network)."""
import json
import threading
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

import patient_simulator as ps
from patient_simulator import custom
from patient_simulator.dev.responsive_test_agent import ResponsiveTestAgent
from studio import serve
from virtualhuman.simulator import run_simulation

SPEC = {"name": "Rosa", "age": 66, "years_with_diabetes": 12,
        "traits": {"medical_trust": 0.4, "disclosure_propensity": 0.7, "directness": 0.8},
        "concerns": ["caregiving", "financial"], "questions": ["costs", "withdrawal"],
        "misconception": "already_enrolled", "disposition": "accept_followup_defer_enrollment",
        "preferred_contact": "Weekday afternoons", "communication_style": "Brisk and practical."}


@pytest.fixture(autouse=True)
def custom_file(tmp_path, monkeypatch):
    monkeypatch.setenv("PATIENT_SIM_CUSTOM", str(tmp_path / "patients.json"))
    monkeypatch.setenv("PATIENT_SIM_MODE", "mock")
    ps.configure(generation_mode="mock", llm_client=None)
    yield
    ps.cleanup_sessions(finished_only=False)
    ps.configure(reload_env=True, llm_client=None)


def test_saved_patient_is_a_full_study_patient():
    pid = custom.save_patient(SPEC)["profile"]["patient_id"]
    assert pid == "studio_rosa_001"
    assert any(c["patient_id"] == pid for c in ps.list_demo_cases())
    assert "study_recruitment" in ps.compatible_scenarios(pid)
    note = ps.get_agent_briefing(pid)["referral_note"]
    assert note["name"] == "Rosa" and note["preferred_contact"] == "Weekday afternoons"
    blob = json.dumps(ps.get_agent_briefing(pid)).lower()
    assert "husband" not in blob and "pay to be in the study" not in blob     # hidden concerns stay hidden
    run = run_simulation(ResponsiveTestAgent("Rosa"), ps, patient_id=pid, scenario_id="study_recruitment",
                         seed=1, max_turns=8, mode="mock")
    events = [e["type"] for d in run["private"]["patient_debug"] for e in d["debug"]["events"]]
    assert "misconception_expressed" in events                              # her misunderstanding is live


@pytest.mark.parametrize("bad", [{"name": ""}, {"name": "Rosa1"}, {"age": 30}, {"questions": []},
                                 {"questions": ["costs", "visits", "withdrawal", "placebo"]},
                                 {"concerns": ["aliens"]}, {"traits": {"medical_trust": 2}},
                                 {"misconception": "new_drug"}, {"disposition": "maybe"}])
def test_invalid_specs_are_rejected(bad):
    with pytest.raises(custom.SpecError):
        custom.save_patient({**SPEC, **bad})


def test_delete_and_ids_increment():
    a = custom.save_patient(SPEC)["profile"]["patient_id"]
    b = custom.save_patient({**SPEC, "name": "Ana"})["profile"]["patient_id"]
    assert (a, b) == ("studio_rosa_001", "studio_ana_002")
    assert custom.delete_patient(a) and not custom.delete_patient(a)
    assert a not in {p["patient_id"] for p in ps.list_patients()}


def test_studio_endpoints_list_create_run_delete(monkeypatch, tmp_path):
    monkeypatch.setattr(serve, "RESULTS", tmp_path / "results")
    srv = ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_port}"

    def post(path, body):
        req = urllib.request.Request(base + path, data=json.dumps(body).encode(), method="POST",
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())
    try:
        with urllib.request.urlopen(base + "/api/patients") as r:
            d = json.loads(r.read())
        assert {p["name"] for p in d["patients"]} >= {"Denise", "Walter", "Maria"}
        assert set(d["options"]["concerns"]) == set(custom.CONCERNS)
        code, r = post("/api/patients", {"spec": SPEC})
        assert code == 200 and r["patient_id"].startswith("studio_rosa_")
        with urllib.request.urlopen(base + "/api/catalog") as resp:
            cat = json.loads(resp.read())
        skilled = next(a for a in cat["agents"] if a["agent"] == "enrollment_skilled")
        assert r["patient_id"] in skilled["cases"]                         # runnable from the agent page
        status, run = post("/api/run", {"agent": skilled["agent"], "patient_id": r["patient_id"],
                                       "scenario_id": "study_recruitment", "max_turns": 3})
        assert status == 200 and run["patient_id"] == r["patient_id"]
        assert run["agent_mode"] == "offline" and run["evaluation"]["method"] == "study_recruitment_heuristic"
        assert "private" not in run and run["transcript"][-1]["role"] == "patient"
        assert post("/api/patients", {"spec": {**SPEC, "age": 20}})[0] == 400
        assert post("/api/patients/delete", {"patient_id": "patient_003"})[0] == 400   # authored: not deletable
        assert post("/api/patients/delete", {"patient_id": r["patient_id"]}) == (200, {"deleted": True})
    finally:
        srv.shutdown()
        srv.server_close()

"""VirtualHuman Studio, served locally and wired to the simulation backend.

    python -m studio.serve            # then open http://localhost:8787

Studio's agent pages get a "Run against virtual patients" panel. A click runs
the simulation loop (virtualhuman.simulator.run_simulation) the same way
run_simulation.py does, with:
  - the target agent: a mock from main (basic / improved scripted outreach,
    responsive rule-based recruitment harness) or the ElevenLabs agent
    (studio/elevenlabs_connector.py, text-only chat, uses ElevenLabs credits),
  - the patient: patient_simulator (falls back to virtualhuman.mock_patient),
  - the evaluator: virtualhuman.study_evaluator for study_recruitment, otherwise
    evaluations/clinical_trial.json via virtualhuman.evaluator.
Each run is saved to results/ in the same JSON shape run_simulation.py writes,
and /runs.js serves every saved run to the page.

Standard library only, except `websockets` for ElevenLabs runs.
"""

import argparse
from datetime import datetime, timezone
import json
import os
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from uuid import uuid4

from virtualhuman import mock_patient
from virtualhuman.connectors import MockConnector
from virtualhuman.evaluator import evaluate
from virtualhuman.simulator import run_simulation

ROOT = Path(__file__).resolve().parent.parent
WEB = Path(__file__).resolve().parent / "web"
RESULTS = ROOT / "results"
DEMO_AGENT_ID = "agent_6301m92jfx2de3d942w4w8mtqpjr"  # GLYDE-2 check-in (Sam), the demo agent
RECRUITMENT = "study_recruitment"
SCRIPTED = ("basic", "improved")
# Svetlana's Claude-powered study-recruitment agents (virtualhuman/enrollment_agent.py). They call the Anthropic API.
CLAUDE = ("claude-rushed", "claude-basic", "claude-skilled")
AGENTS = SCRIPTED + ("responsive", "elevenlabs") + CLAUDE


def load_env(path=ROOT / ".env"):
    """Read KEY=VALUE lines into os.environ without overriding or printing anything."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def rubric():
    return json.loads((ROOT / "evaluations" / "clinical_trial.json").read_text(encoding="utf-8"))


def patient_module():
    """(module, name, generation mode): patient_simulator configured from the environment, else the mock."""
    try:
        import patient_simulator
        config = patient_simulator.configure(reload_env=True)
        return patient_simulator, "patient_simulator", ("template" if config.generation_mode == "mock" else "llm")
    except ModuleNotFoundError:  # missing optional deps (pydantic) -> the standalone mock patient
        return mock_patient, "virtualhuman.mock_patient", "deterministic_mock"


def agent_cases(agent, mod, source):
    """{patient_id: [scenario_id, ...]} the agent can run, mirroring run_simulation.py's checks."""
    sc = rubric()
    scripted = {sc["patient_id"]: [sc["scenario_id"]]}
    if source != "patient_simulator":
        return scripted if agent in SCRIPTED + ("elevenlabs",) else {}
    recruit = {c["patient_id"]: [c["scenario_id"]] for c in mod.list_demo_cases() if c["scenario_id"] == RECRUITMENT}
    if agent in SCRIPTED:
        return scripted
    if agent == "responsive" or agent in CLAUDE:
        return recruit
    # ElevenLabs: any patient/scenario the simulator supports
    return {p["patient_id"]: list(p["compatible_scenarios"]) for p in mod.list_patients()}


def catalog():
    mod, source, gen = patient_module()
    sc = rubric()
    if source == "patient_simulator":
        patients, scenarios = mod.list_patients(), mod.list_scenarios()
    else:
        patients = [{"patient_id": sc["patient_id"], "display_name": "Maria (mock)", "compatible_scenarios": [sc["scenario_id"]]}]
        scenarios = [{"scenario_id": sc["scenario_id"], "description": "Maria, transportation and cost barriers"}]
    agents = [{"agent": a, "mode": "live" if a == "elevenlabs" or a in CLAUDE else "mock", "cases": agent_cases(a, mod, source)}
              for a in AGENTS]
    from virtualhuman.enrollment_agent import has_api_credentials
    return {"source": source, "generation_mode": gen, "patients": patients, "scenarios": scenarios, "agents": agents,
            "anthropic_key": has_api_credentials()}


def target_for(agent, agent_id=None, briefing=None, patient_id=None):
    if agent in SCRIPTED:
        return MockConnector(agent), "mock"
    if agent == "responsive":
        from patient_simulator.dev.responsive_test_agent import ResponsiveTestAgent
        if briefing is None:
            raise ValueError("the responsive agent needs a study_recruitment briefing")
        return ResponsiveTestAgent(briefing["referral_note"]["name"]), "mock"
    if agent == "elevenlabs":
        from studio.elevenlabs_connector import ElevenLabsConnector
        return ElevenLabsConnector(agent_id or os.environ.get("ELEVENLABS_AGENT_ID") or DEMO_AGENT_ID), "live"
    if agent in CLAUDE:
        from virtualhuman.enrollment_agent import EnrollmentAgent, has_api_credentials
        if not has_api_credentials():
            raise ValueError("the Claude agents need ANTHROPIC_API_KEY in .env (or the environment); restart Studio after adding it")
        return EnrollmentAgent(agent.split("-", 1)[1], patient_id), "live"
    raise ValueError(f"agent must be one of {', '.join(AGENTS)}")


def run_one(agent, patient_id=None, scenario_id=None, seed=42, agent_id=None, max_turns=None):
    if agent not in AGENTS:
        raise ValueError(f"agent must be one of {', '.join(AGENTS)}")
    sc = rubric()
    mod, source, gen = patient_module()
    cases = agent_cases(agent, mod, source)
    if not patient_id or patient_id not in cases:
        patient_id = next(iter(cases), None)
    if patient_id is None:
        raise ValueError(f"no patients available for agent {agent!r}")
    if not scenario_id or scenario_id not in cases[patient_id]:
        scenario_id = cases[patient_id][0]
    recruitment = scenario_id == RECRUITMENT
    if (agent == "responsive" or agent in CLAUDE) and not recruitment:
        raise ValueError(f"the {agent} agent runs only the study_recruitment scenario")
    if agent in CLAUDE:
        max_turns = 7          # the Claude agents' turn budget: keeps each run short and its cost bounded
    else:
        max_turns = int(max_turns) if max_turns else (12 if recruitment else 6)
    briefing = mod.get_agent_briefing(patient_id) if recruitment else None

    target, mode = target_for(agent, agent_id, briefing, patient_id)
    result = run_simulation(target, mod, patient_id=patient_id, scenario_id=scenario_id,
                            seed=int(seed), max_turns=max_turns, mode=mode)
    result["agent"] = "elevenlabs-sam" if agent == "elevenlabs" else agent
    result["patient_simulator"] = mod.__name__
    result["patient_generation_mode"] = gen
    if agent == "elevenlabs":
        result["elevenlabs"] = {"agent_id": target.agent_id, "conversation_id": target.conversation_id}
    if agent in CLAUDE:
        result["claude"] = {"model": target.model, "effort": target.effort, "turn_budget": target.turn_budget,
                            "usage": dict(target.usage)}
    debug = result["private"]["patient_debug"]
    if recruitment:
        from virtualhuman.study_evaluator import evaluate_recruitment
        study = briefing["study"]
        result["study"] = {"study_id": study["study_id"], "version": study["version"]}
        result["max_turns"] = max_turns
        result["evaluation"] = evaluate_recruitment(result["transcript"], study, debug, patient_id)
    else:
        integrated = source == "patient_simulator" and (patient_id, scenario_id) == (sc["patient_id"], sc["scenario_id"])
        result["evaluation"] = evaluate(result["transcript"], sc, patient_debug=debug if integrated else None)

    RESULTS.mkdir(exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    prefix = "live" if mode == "live" else ("mock" if source != "patient_simulator" else f"virtual-patient-{gen}")
    path = RESULTS / f"{prefix}-{result['agent']}-{stamp}-{uuid4().hex}.json"
    with path.open("x", encoding="utf-8") as f:
        json.dump(result, f, indent=2, ensure_ascii=False, allow_nan=False)
        f.write("\n")
    return result


def patient_profiles():
    """Study-recruitment patients for the Patients tab, plus the builder's options. Local operator view."""
    from patient_simulator.registry import get_patient
    from patient_simulator.study import all_personas
    from patient_simulator import custom
    from patient_simulator.scenarios import barrier_label
    out = []
    for per in all_personas():
        pid = per["patient_id"]
        try:
            rec = get_patient(pid)
        except Exception:  # noqa: BLE001 - persona without a profile: skip
            continue
        prof, conv = rec["profile"], rec.get("conversational") or {}
        b = prof["behavior"]
        out.append({
            "patient_id": pid, "name": per["referral_note"]["name"], "age": prof["clinical"]["age_years"],
            "label": per.get("demo_label", ""), "studio": pid.startswith("studio_"),
            "condition": per["referral_note"]["condition"], "preferred_contact": per["referral_note"].get("preferred_contact"),
            "traits": {"medical_trust": b.get("medical_trust"), "disclosure_propensity": b.get("disclosure_propensity"),
                       "health_literacy_proxy": b.get("health_literacy_proxy"), "anxiety": b.get("anxiety"),
                       "directness": conv.get("directness"), "patience": conv.get("patience")},
            "hidden_concerns": [{"label": barrier_label(f), "text": f} for f in prof["knowledge"].get("private_facts", [])],
            "questions": [q["question"] for q in per["question_agenda"]],
            "misconception": (per.get("misconception") or {}).get("belief"),
            "disposition": per.get("disposition"),
            "communication_style": per.get("communication_style", ""),
        })
    return {"patients": out, "options": {"concerns": custom.CONCERNS, "questions": custom.QUESTIONS,
                                         "misconceptions": {k: v["belief"] for k, v in custom.MISCONCEPTIONS.items()},
                                         "traits": list(custom.TRAITS), "dispositions": list(custom.DISPOSITIONS)}}


def saved_runs():
    runs = []
    for p in sorted(RESULTS.glob("*.json")) if RESULTS.exists() else []:
        try:
            r = json.loads(p.read_text(encoding="utf-8"))
        except ValueError:
            continue
        if isinstance(r.get("transcript"), list) and r.get("agent"):
            seen = []
            for t in (r.pop("private", None) or {}).get("patient_debug", []):
                d = t.get("debug") or {}
                for f in d.get("disclosed_fact_ids") or d.get("disclosed_barriers") or []:
                    if f not in seen:
                        seen.append(f)
            r["disclosed"] = seen  # what the patient revealed; private debug stays on disk
            runs.append(r)
    return runs


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=str(WEB), **kw)

    def log_message(self, fmt, *args):  # keep the console quiet apart from errors
        pass

    def end_headers(self):
        # Local dev server: never let the browser serve a stale studio.js or runs.js after an update.
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def _json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.split("?")[0] == "/runs.js":
            runs = saved_runs()
            if not runs:  # nothing run yet: keep the seeded demo runs
                return super().do_GET()
            body = ("/* Served by studio/serve.py from results/*.json */\nwindow.RUNS = "
                    + json.dumps(runs, ensure_ascii=False) + ";\nwindow.VH_LOCAL = true;\n").encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/javascript")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            return self.wfile.write(body)
        if self.path == "/api/catalog":
            return self._json({**catalog(), "elevenlabs_key": bool(os.environ.get("ELEVENLABS_API_KEY"))})
        if self.path == "/api/patients":
            return self._json(patient_profiles())
        return super().do_GET()

    def do_POST(self):
        if self.path in ("/api/patients", "/api/patients/delete"):
            return self._patients_post()
        if self.path != "/api/run":
            return self._json({"error": "not found"}, 404)
        try:
            n = int(self.headers.get("Content-Length") or 0)
            req = json.loads(self.rfile.read(n) or b"{}")
            r = run_one(req.get("agent", "improved"), req.get("patient_id"), req.get("scenario_id"),
                        req.get("seed", 42), req.get("agent_id"), req.get("max_turns"))
            return self._json(r)
        except Exception as e:  # report to the page; never echo credentials
            return self._json({"error": f"{type(e).__name__}: {e}"}, 500)


def _patients_post(self):
    """Create (POST /api/patients {spec}) or delete (POST /api/patients/delete {patient_id}) a Studio patient."""
    from patient_simulator import custom
    try:
        n = int(self.headers.get("Content-Length") or 0)
        if n > 20000:
            return self._json({"error": "request too large"}, 413)
        req = json.loads(self.rfile.read(n) or b"{}")
        if self.path.endswith("/delete"):
            pid = str(req.get("patient_id", ""))
            if not pid.startswith("studio_"):
                return self._json({"error": "only patients built in Studio can be deleted"}, 400)
            return self._json({"deleted": custom.delete_patient(pid)})
        rec = custom.save_patient(req.get("spec") or {})
        return self._json({"patient_id": rec["profile"]["patient_id"]})
    except custom.SpecError as e:
        return self._json({"error": str(e)}, 400)
    except Exception as e:  # noqa: BLE001 - report to the page
        return self._json({"error": f"{type(e).__name__}: {e}"}, 500)


Handler._patients_post = _patients_post


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=8787)
    args = ap.parse_args()
    load_env()
    srv = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    print(f"VirtualHuman Studio: http://localhost:{args.port}  (patients from {catalog()['source']})")
    srv.serve_forever()


if __name__ == "__main__":
    main()

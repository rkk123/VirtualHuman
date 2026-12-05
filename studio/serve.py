"""VirtualHuman Studio, served locally and wired to the simulation backend.

    python -m studio.serve            # then open http://localhost:8787

Studio's agent pages get a "Run against virtual patients" panel. A click runs
the simulation loop (virtualhuman.simulator.run_simulation) the same way
run_simulation.py does, with:
  - the target agent: scripted outreach, the responsive recruitment harness,
    a rushed/basic/skilled enrollment agent, or the ElevenLabs agent
    (studio/elevenlabs_connector.py, text-only chat, uses ElevenLabs credits),
  - the patient: patient_simulator (falls back to virtualhuman.mock_patient),
  - the evaluator: virtualhuman.study_evaluator for study_recruitment, otherwise
    evaluations/clinical_trial.json via virtualhuman.evaluator.
Each run is saved to results/ in the same JSON shape run_simulation.py writes,
and /runs.js serves every saved run to the page.

Standard library only, except `websockets` for ElevenLabs runs.
"""

import argparse
from contextlib import nullcontext
from datetime import datetime, timezone
import json
import os
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from importlib.util import find_spec
from pathlib import Path
from threading import Lock
from types import SimpleNamespace
from uuid import uuid4

from virtualhuman import mock_patient
from virtualhuman.connectors import MockConnector
from virtualhuman.evaluator import evaluate
from virtualhuman.simulator import run_simulation
from studio.playback import active_playback, stop_all_playback, voice_run

ROOT = Path(__file__).resolve().parent.parent
WEB = Path(__file__).resolve().parent / "web"
RESULTS = ROOT / "results"
DEMO_AGENT_ID = "agent_6301m92jfx2de3d942w4w8mtqpjr"  # GLYDE-2 check-in (Sam), the demo agent
RECRUITMENT = "study_recruitment"
SCRIPTED = ("basic", "improved")
ENROLLMENT = {f"enrollment_{style}": style for style in ("rushed", "basic", "skilled")}
CLAUDE_ALIASES = {f"claude-{style}": agent for agent, style in ENROLLMENT.items()}
AGENTS = SCRIPTED + ("responsive", "elevenlabs", *ENROLLMENT)
AGENT_MODEL = "claude-opus-5-5"
PATIENT_CONFIG_LOCK = Lock()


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
        config = patient_simulator.get_config()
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
    if agent == "responsive" or agent in ENROLLMENT:
        return recruit
    # ElevenLabs: any patient/scenario the simulator supports
    return {p["patient_id"]: list(p["compatible_scenarios"]) for p in mod.list_patients()}


def catalog():
    mod, source, gen = patient_module()
    sc = rubric()
    if source == "patient_simulator":
        from virtualhuman.enrollment_agent import has_api_credentials
        patients, scenarios = mod.list_patients(), mod.list_scenarios()
        anthropic_key = has_api_credentials()
    else:
        patients = [{"patient_id": sc["patient_id"], "display_name": "Maria (mock)", "compatible_scenarios": [sc["scenario_id"]]}]
        scenarios = [{"scenario_id": sc["scenario_id"], "description": "Maria, transportation and cost barriers"}]
        anthropic_key = False
    agents = []
    for agent in AGENTS:
        style = ENROLLMENT.get(agent)
        agents.append({
            "agent": agent, "mode": "live" if agent == "elevenlabs" else "mock",
            "name": f"Recruitment Agent — {style.title()}" if style else f"Outreach agent · {agent}",
            "cases": agent_cases(agent, mod, source),
            "default_max_turns": 7 if style else (12 if agent == "responsive" else 6),
            "agent_modes": ["offline", "llm"] if style else [],
        })
    return {
        "source": source, "generation_mode": "template" if source == "patient_simulator" else gen,
        "patients": patients, "scenarios": scenarios, "agents": agents,
        "agent_model": AGENT_MODEL,
        "anthropic_key": anthropic_key,
        "patient_model": os.environ.get("PATIENT_SIM_LLM_MODEL") or (
            mod.get_config().llm_model if source == "patient_simulator" else None
        ),
        "elevenlabs_key": bool(os.environ.get("ELEVENLABS_API_KEY")),
        "elevenlabs_agent_id": os.environ.get("ELEVENLABS_AGENT_ID") or DEMO_AGENT_ID,
    }


def target_for(agent, agent_id=None, briefing=None, *, patient_id=None, agent_mode="offline",
               max_turns=7, model=AGENT_MODEL, effort="low"):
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
    if agent in ENROLLMENT:
        from virtualhuman.enrollment_agent import EnrollmentAgent
        return EnrollmentAgent(ENROLLMENT[agent], patient_id, mode=agent_mode, turn_budget=max_turns,
                               model=model, effort=effort), ("live" if agent_mode == "llm" else "mock")
    raise ValueError(f"agent must be one of {', '.join(AGENTS)}")


def _patient_adapter(mod, **settings):
    def start_patient_session(**kwargs):
        # Sessions snapshot configuration at startup. Restore it before another HTTP request can start.
        with PATIENT_CONFIG_LOCK:
            prior = mod.get_config()
            try:
                mod.configure(reload_env=True, tuning=prior.tuning, **settings)
                return mod.start_patient_session(**kwargs)
            finally:
                mod.configure(**vars(prior))

    return SimpleNamespace(start_patient_session=start_patient_session, patient_reply=mod.patient_reply,
                           end_patient_session=mod.end_patient_session)


def run_one(agent, patient_id=None, scenario_id=None, seed=42, agent_id=None, max_turns=None, *,
            agent_mode=None, patient_mode="mock", model=None, effort="low", patient_model=None,
            voice=False, voice_provider="macos", voice_speed=1, voice_run_id=None):
    if not isinstance(voice, bool):
        raise ValueError("voice must be a JSON boolean")
    if agent_mode is None:
        agent_mode = "llm" if agent in CLAUDE_ALIASES else "offline"
    agent = CLAUDE_ALIASES.get(agent, agent)
    if agent not in AGENTS:
        raise ValueError(f"agent must be one of {', '.join(AGENTS)}")
    sc = rubric()
    mod, source, gen = patient_module()
    enrollment = agent in ENROLLMENT
    if agent_mode not in (("offline", "llm") if enrollment else ("offline",)):
        raise ValueError("agent_mode must be offline or, for enrollment agents, llm")
    if patient_mode == "template":
        patient_mode = "mock"
    if patient_mode not in ("mock", "llm"):
        raise ValueError("patient_mode must be mock/template or llm")
    if patient_mode == "llm" and source != "patient_simulator":
        raise ValueError("patient LLM mode requires the integrated patient simulator")
    if agent_mode == "llm" or patient_mode == "llm":
        from virtualhuman.enrollment_agent import has_api_credentials
        if not has_api_credentials():
            raise ValueError("LLM mode requires ANTHROPIC_API_KEY or ANTHROPIC_AUTH_TOKEN. Select offline/template to run without credentials.")
        if find_spec("anthropic") is None:
            raise ValueError("Install the optional anthropic package to use LLM mode")
    cases = agent_cases(agent, mod, source)
    if enrollment and patient_id and patient_id not in cases:
        raise ValueError("Select a compatible study recruitment patient")
    if not patient_id or patient_id not in cases:
        patient_id = next(iter(cases), None)
    if patient_id is None:
        raise ValueError(f"no patients available for agent {agent!r}")
    if enrollment and scenario_id and scenario_id not in cases[patient_id]:
        raise ValueError("Enrollment agents require the study_recruitment scenario")
    if not scenario_id or scenario_id not in cases[patient_id]:
        scenario_id = cases[patient_id][0]
    recruitment = scenario_id == RECRUITMENT
    if agent == "responsive" and not recruitment:
        raise ValueError("the responsive agent runs only the study_recruitment scenario")
    max_turns = int(max_turns) if max_turns is not None else (7 if enrollment else (12 if recruitment else 6))
    if not (3 if enrollment else 1) <= max_turns <= 50:
        raise ValueError(f"max_turns must be between {3 if enrollment else 1} and 50")
    briefing = mod.get_agent_briefing(patient_id) if recruitment else None

    model = (model or AGENT_MODEL).strip() or AGENT_MODEL
    patient_model = (patient_model or os.environ.get("PATIENT_SIM_LLM_MODEL") or
                     (mod.get_config().llm_model if source == "patient_simulator" else None))
    patient = mod
    if source == "patient_simulator":
        settings = {"generation_mode": patient_mode, "llm_model": patient_model}
        if enrollment:
            settings["max_turns"] = min(50, max_turns + 2)  # same budget convention as run_enrollment.py
        patient = _patient_adapter(mod, **settings)
        gen = "llm" if patient_mode == "llm" else "template"
    target, mode = target_for(agent, agent_id, briefing, patient_id=patient_id, agent_mode=agent_mode,
                              max_turns=max_turns, model=model, effort=effort)
    with voice_run(voice_run_id, voice_provider, voice_speed) if voice else nullcontext() as playback:
        result = run_simulation(target, patient, patient_id=patient_id, scenario_id=scenario_id,
                                seed=int(seed), max_turns=max_turns, mode=mode,
                                on_utterance=playback.speak if playback else None)
        if playback:
            result["voice_playback"] = playback.status()
    result["agent"] = "elevenlabs-sam" if agent == "elevenlabs" else agent
    result["patient_simulator"] = mod.__name__
    result["patient_generation_mode"] = gen
    result["agent_mode"] = "elevenlabs_text" if agent == "elevenlabs" else agent_mode
    result["max_turns"] = max_turns
    if enrollment:
        result["model"] = model if agent_mode == "llm" else None
        result["effort"] = effort if agent_mode == "llm" else None
    if patient_mode == "llm":
        result["patient_model"] = patient_model
    if agent == "elevenlabs":
        result["elevenlabs"] = {"agent_id": target.agent_id, "conversation_id": target.conversation_id}
    if enrollment and agent_mode == "llm":
        result["claude"] = {"model": target.model, "effort": target.effort, "turn_budget": target.turn_budget,
                            "usage": dict(target.usage)}
    debug = result["private"]["patient_debug"]
    result["patient_generation_modes"] = sorted({t["debug"].get("generation_mode", gen) for t in debug})
    if recruitment:
        from virtualhuman.study_evaluator import evaluate_recruitment
        study = briefing["study"]
        result["study"] = {"study_id": study["study_id"], "version": study["version"]}
        result["evaluation"] = evaluate_recruitment(result["transcript"], study, debug, patient_id)
    else:
        integrated = source == "patient_simulator" and (patient_id, scenario_id) == (sc["patient_id"], sc["scenario_id"])
        result["evaluation"] = evaluate(result["transcript"], sc, patient_debug=debug if integrated else None)

    RESULTS.mkdir(exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    prefix = "live" if mode == "live" else ("mock" if source != "patient_simulator" else f"virtual-patient-{gen}")
    path = RESULTS / f"{prefix}-{result['agent']}-{stamp}-{uuid4().hex}.json"
    result["run_id"] = path.stem
    with path.open("x", encoding="utf-8") as f:
        json.dump(result, f, indent=2, ensure_ascii=False, allow_nan=False)
        f.write("\n")
    return result


def public_run(run):
    """Project evaluator-facing evidence without publishing raw patient debug."""
    public = {key: value for key, value in run.items() if key != "private"}
    original_agent = run.get("agent")
    if original_agent in CLAUDE_ALIASES:
        public["agent"] = CLAUDE_ALIASES[original_agent]
        public["original_agent"] = original_agent
        public.setdefault("agent_mode", "llm")
        claude = run.get("claude") or {}
        for key, source in (("model", "model"), ("effort", "effort"), ("max_turns", "turn_budget")):
            if source in claude:
                public.setdefault(key, claude[source])
    debug = [item.get("debug", {}) for item in (run.get("private") or {}).get("patient_debug", [])]
    labels = {
        label for item in debug
        for key in ("new_barrier_labels", "disclosed_barrier_labels", "disclosed_barriers")
        for label in (item.get(key) or []) if isinstance(label, str)
    }
    events = [event for item in debug for event in item.get("events", [])]
    labels.update(event["topic"] for event in events
                  if event.get("type") == "concern_disclosed" and event.get("topic"))
    public["disclosed"] = sorted(labels)
    study = debug[-1].get("study", {}) if debug else {}
    agreement = study.get("agreement", {})
    public["patient_insights"] = {
        "disclosure_observed": any(
            "disclosed_barrier_labels" in item or "new_barrier_labels" in item or "disclosed_barriers" in item
            or "events" in item for item in debug
        ),
        "misconception_status": study.get("misconception_status") or "unknown",
        "coordinator_contact": agreement.get("coordinator_contact", "unknown"),
        "participation": agreement.get("participation", "unknown"),
        "misconception_entries": [
            index for index, item in zip(
                (i for i, turn in enumerate(run["transcript"]) if turn.get("role") == "patient"), debug
            ) if any(event.get("type") == "misconception_expressed" for event in item.get("events", []))
        ],
    }
    evaluation = public.get("evaluation") or {}
    if evaluation.get("method") == "study_recruitment_heuristic" and "overall" not in evaluation:
        from virtualhuman.study_evaluator import recruitment_outcome
        public["evaluation"] = {**evaluation, "overall": recruitment_outcome(evaluation)}
    return public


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
        if isinstance(r, dict) and isinstance(r.get("transcript"), list) and r.get("agent"):
            runs.append(public_run(r))
    return sorted(runs, key=lambda run: run["transcript"][0].get("timestamp", "") if run["transcript"] else "")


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
        if self.path.startswith("/api/voice/"):
            playback = active_playback(self.path.removeprefix("/api/voice/"))
            return self._json(playback.status()) if playback else self._json({"error": "Voice run is not active"}, 404)
        if self.path.split("?")[0] == "/runs.js":
            runs = saved_runs()
            script = ("window.RUNS = " + json.dumps(runs, ensure_ascii=False) + ";") if runs else (
                (WEB / "runs.js").read_text(encoding="utf-8")
            )
            body = (script + "\nwindow.VH_CATALOG = " + json.dumps(catalog(), ensure_ascii=False)
                    + ";\nwindow.VH_LOCAL = true;\n").encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/javascript")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            return self.wfile.write(body)
        if self.path == "/api/catalog":
            return self._json(catalog())
        if self.path == "/api/patients":
            return self._json(patient_profiles())
        return super().do_GET()

    def do_POST(self):
        if self.path in ("/api/patients", "/api/patients/delete"):
            return self._patients_post()
        voice_control = self.path.startswith("/api/voice/")
        if self.path != "/api/run" and not voice_control:
            return self._json({"error": "not found"}, 404)
        try:
            n = int(self.headers.get("Content-Length") or 0)
            req = json.loads(self.rfile.read(n) or b"{}")
            if not isinstance(req, dict):
                raise ValueError("Run request must be a JSON object")
            if voice_control:
                playback = active_playback(self.path.removeprefix("/api/voice/"))
                if playback is None:
                    return self._json({"error": "Voice run is not active"}, 404)
                return self._json(playback.control(req.get("action"), req.get("speed")))
            r = run_one(req.get("agent", "improved"), req.get("patient_id"), req.get("scenario_id"),
                        req.get("seed", 42), req.get("agent_id"), req.get("max_turns"),
                        agent_mode=req.get("agent_mode"), patient_mode=req.get("patient_mode", "mock"),
                        model=req.get("model"), effort=req.get("effort", "low"),
                        patient_model=req.get("patient_model"), voice=req.get("voice", False),
                        voice_provider=req.get("voice_provider", "macos"),
                        voice_speed=req.get("voice_speed", 1), voice_run_id=req.get("voice_run_id"))
            return self._json(public_run(r))
        except (TypeError, ValueError) as exc:
            return self._json({"error": str(exc)}, 400)
        except Exception as exc:
            if type(exc).__name__ == "MissingCredentialsError":
                return self._json({"error": str(exc)}, 400)
            return self._json({"error": f"Simulation failed ({type(exc).__name__})."}, 500)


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
    with srv:
        try:
            srv.serve_forever()
        finally:
            stop_all_playback()


if __name__ == "__main__":
    main()

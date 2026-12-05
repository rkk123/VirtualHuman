"""VirtualHuman Studio, served locally and wired to the simulation backend.

    python -m studio.serve            # then open http://localhost:8787

Studio's agent pages get a "Run against virtual patients" panel. A click runs
Krishna's simulation loop (virtualhuman.simulator.run_simulation) with:
  - the target agent: a scripted mock (basic / improved) or the ElevenLabs agent
    (studio/elevenlabs_connector.py, text-only chat, uses ElevenLabs credits),
  - the patient: Svetlana's patient_simulator (falls back to virtualhuman.mock_patient),
  - the rubric: evaluations/clinical_trial.json via virtualhuman.evaluator.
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


def load_env(path=ROOT / ".env"):
    """Read KEY=VALUE lines into os.environ without overriding or printing anything."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def patient_module():
    try:
        import patient_simulator
        return patient_simulator, "patient_simulator"
    except Exception:  # missing optional deps (pydantic) -> Krishna's standalone mock
        return mock_patient, "virtualhuman.mock_patient"


def catalog():
    mod, name = patient_module()
    if name == "patient_simulator":
        return {"source": name, "patients": mod.list_patients(), "scenarios": mod.list_scenarios()}
    sc = json.loads((ROOT / "evaluations" / "clinical_trial.json").read_text(encoding="utf-8"))
    return {"source": name,
            "patients": [{"patient_id": sc["patient_id"], "display_name": "Maria (mock)", "compatible_scenarios": [sc["scenario_id"]]}],
            "scenarios": [{"scenario_id": sc["scenario_id"], "description": "Maria, transportation and cost barriers"}]}


def target_for(agent, agent_id=None):
    if agent in ("basic", "improved"):
        return MockConnector(agent), "mock"
    if agent == "elevenlabs":
        from studio.elevenlabs_connector import ElevenLabsConnector
        return ElevenLabsConnector(agent_id or os.environ.get("ELEVENLABS_AGENT_ID") or DEMO_AGENT_ID), "live"
    raise ValueError("agent must be basic, improved or elevenlabs")


def run_one(agent, patient_id=None, scenario_id=None, seed=42, agent_id=None, max_turns=6):
    rubric = json.loads((ROOT / "evaluations" / "clinical_trial.json").read_text(encoding="utf-8"))
    mod, source = patient_module()
    if source != "patient_simulator":
        patient_id, scenario_id = rubric["patient_id"], rubric["scenario_id"]
    target, mode = target_for(agent, agent_id)
    result = run_simulation(target, mod, patient_id=patient_id or rubric["patient_id"],
                            scenario_id=scenario_id or "normal", seed=int(seed), max_turns=int(max_turns), mode=mode)
    result["agent"] = "elevenlabs-sam" if agent == "elevenlabs" else agent
    result["patient_source"] = source
    if agent == "elevenlabs":
        result["elevenlabs"] = {"agent_id": target.agent_id, "conversation_id": target.conversation_id}
    result["evaluation"] = evaluate(result["transcript"], rubric)
    RESULTS.mkdir(exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    path = RESULTS / f"{mode}-{result['agent']}-{stamp}-{uuid4().hex}.json"
    with path.open("x", encoding="utf-8") as f:
        json.dump(result, f, indent=2, ensure_ascii=False, allow_nan=False)
        f.write("\n")
    return result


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
        return super().do_GET()

    def do_POST(self):
        if self.path != "/api/run":
            return self._json({"error": "not found"}, 404)
        try:
            n = int(self.headers.get("Content-Length") or 0)
            req = json.loads(self.rfile.read(n) or b"{}")
            r = run_one(req.get("agent", "improved"), req.get("patient_id"), req.get("scenario_id"),
                        req.get("seed", 42), req.get("agent_id"))
            return self._json(r)
        except Exception as e:  # report to the page; never echo credentials
            return self._json({"error": f"{type(e).__name__}: {e}"}, 500)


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

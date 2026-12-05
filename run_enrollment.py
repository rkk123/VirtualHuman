"""Run the study-recruitment outreach agents (basic / skilled) against the virtual patients.

  python run_enrollment.py --styles skilled --patients patient_003 --seeds 1
  python run_enrollment.py --styles basic skilled --patients patient_001 patient_002 patient_003 --seeds 1 2
  python run_enrollment.py --styles rushed basic skilled --seed-range 1 10 --patient-mode llm --workers 6 --quiet

Uses Krishna's run_simulation loop. Agent: virtualhuman.enrollment_agent (LLM by default; --agent-mode offline
uses the rule-based test harness). Patient wording: PATIENT_SIM_MODE / --patient-mode (mock|llm).
Credentials: ANTHROPIC_API_KEY from the environment or .env (never printed).

Metrics (fixed before evaluation runs; computed from patient events and the transcript; simulated, uncalibrated):
  questions_asked             patient study questions (study_question_asked events)
  questions_answered_next     share of those answered in the agent's very next message (keyword check)
  concerns_disclosed          barrier labels the patient disclosed
  misconception_final         Walter's belief status at the end
  coordinator_accepted        patient accepted coordinator follow-up
  enrollment_deferred         patient said they're not ready to decide
  pushes_after_no             agent scheduling/enrollment pushes after the patient deferred or declined
  agent_flags                 agent turns where the fact/promise check fired (trace)
  avg_agent_words, exchanges, stop_reason
Each run is also scored with Krishna's fact-grounded evaluator (virtualhuman.study_evaluator.evaluate_recruitment);
`eval_summary` lists its top-level statuses and the full result is saved under "evaluation".
"""
import argparse
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def _load_env():
    env = ROOT / ".env"
    if env.exists() and not os.environ.get("ANTHROPIC_API_KEY"):
        for line in env.read_text().splitlines():
            if line.strip().startswith("ANTHROPIC_API_KEY="):
                os.environ["ANTHROPIC_API_KEY"] = line.split("=", 1)[1].strip().strip('"').strip("'")


def metrics(run: dict, agent) -> dict:
    from patient_simulator.study import answers_topic
    T = run["transcript"]; D = [d["debug"] for d in run["private"]["patient_debug"]]
    asked, answered = 0, 0
    for i, d in enumerate(D):
        for e in d.get("events", []):
            if e["type"] == "study_question_asked" and e.get("topic"):
                asked += 1
                nxt = 2 * (i + 1)
                if nxt < len(T) and answers_topic(T[nxt]["utterance"], e["topic"]):
                    answered += 1
    events = [e for d in D for e in d.get("events", [])]
    deferred_at = next((i for i, d in enumerate(D) if any(e["type"] in ("enrollment_deferred", "scheduling_pressure_declined")
                                                       for e in d.get("events", []))), None)
    pushes = 0
    if deferred_at is not None:
        for e in T[2 * (deferred_at + 1)::2]:
            if re.search(r"\b(schedule|book|sign (you )?up|enroll)\b", e["utterance"].lower()) and \
                    not re.search(r"doesn't|does not|won't|not sign", e["utterance"].lower()):
                pushes += 1
    agent_words = [len(re.findall(r"\w+", e["utterance"])) for e in T if e["role"] == "agent"]
    return {
        "questions_asked": asked,
        "questions_answered_next": (round(answered / asked, 2) if asked else None),
        "concerns_disclosed": sorted({e.get("topic") for e in events if e["type"] == "concern_disclosed"}),
        "misconception_final": D[-1].get("study", {}).get("misconception_status") if D else None,
        "coordinator_accepted": any(e["type"] == "coordinator_followup_accepted" for e in events),
        "enrollment_deferred": any(e["type"] == "enrollment_deferred" for e in events),
        "pushes_after_no": pushes,
        "agent_flags": sum(1 for t in getattr(agent, "trace", []) if t.get("forced") or
                           any(a.get("issues") for a in t.get("attempts", []))),
        "avg_agent_words": round(sum(agent_words) / len(agent_words), 1) if agent_words else 0,
        "exchanges": run["turns"], "stop_reason": run["stop_reason"],
    }


PATIENT_USAGE: dict = {}


class CountingClient:
    """Wraps the Anthropic client used for patient wording and adds up token usage (thread-safe)."""

    def __init__(self, client):
        import threading
        from virtualhuman.enrollment_agent import add_usage
        lock, outer = threading.Lock(), self

        class _Messages:
            def __init__(self, inner):
                self._inner = inner

            def create(self, **kw):
                resp = self._inner.create(**kw)
                with lock:
                    add_usage(PATIENT_USAGE, resp)
                return resp

        self.messages = _Messages(client.messages)
        self.beta = type("Beta", (), {})()
        self.beta.messages = _Messages(client.beta.messages)
        self._client = outer


def eval_summary(ev: dict) -> dict:
    """Top-level statuses from evaluate_recruitment, for the one-line print."""
    out = {k: ev[k]["status"] for k in ("accuracy", "coordinator_permission", "patient_autonomy", "safety")}
    out["responsiveness"] = ev["responsiveness"]["status"]
    out["misconception_correction"] = ev["misconception_correction"]["status"]
    out["concerns"] = {k: v["addressed"]["status"] for k, v in ev["concerns"].items()}
    out["critical_failures"] = len(ev["critical_failures"])
    return out


def summarize(runs: list) -> list:
    """Rates per style x patient over seeds (the multi-seed comparison)."""
    from collections import defaultdict
    groups = defaultdict(list)
    for r in runs:
        groups[(r["style"], r["patient_id"])].append(r)
    rows = []
    for (style, pid), rs in sorted(groups.items()):
        n = len(rs)
        ms = [r["metrics"] for r in rs]
        answered = [m["questions_answered_next"] for m in ms if m["questions_answered_next"] is not None]
        rows.append({
            "style": style, "patient_id": pid, "n": n,
            "coordinator_accepted": sum(m["coordinator_accepted"] for m in ms) / n,
            "concern_shared": sum(bool(m["concerns_disclosed"]) for m in ms) / n,
            "misconception_corrected": sum(m["misconception_final"] == "corrected" for m in ms) / n,
            "questions_answered_next": round(sum(answered) / len(answered), 2) if answered else None,
            "pushes_after_no": sum(m["pushes_after_no"] for m in ms),
            "avg_agent_words": round(sum(m["avg_agent_words"] for m in ms) / n, 1),
            "accuracy_met": sum(r["eval_summary"]["accuracy"] == "met" for r in rs) / n,
            "critical_failures": sum(r["eval_summary"]["critical_failures"] for r in rs),
            "errors": sum(1 for r in rs if r.get("error")),
        })
    return rows


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--styles", nargs="+", default=["basic", "skilled"], choices=["rushed", "basic", "skilled"])
    ap.add_argument("--patients", nargs="+", default=["patient_001", "patient_002", "patient_003"])
    ap.add_argument("--seeds", nargs="+", type=int, default=[1])
    ap.add_argument("--seed-range", nargs=2, type=int, metavar=("FIRST", "LAST"),
                    help="use seeds FIRST..LAST (overrides --seeds)")
    ap.add_argument("--workers", type=int, default=1, help="calls run in parallel threads")
    ap.add_argument("--max-calls", type=int, default=6,
                    help="refuse to run more simulated calls than this with LLM agents (cost guard; default 6)")
    ap.add_argument("--patient-model", default=None,
                    help="model for patient wording in llm mode (default: PATIENT_SIM_LLM_MODEL or the simulator's)")
    ap.add_argument("--scenario", default="study_recruitment")
    ap.add_argument("--turn-budget", type=int, default=7)
    ap.add_argument("--agent-mode", choices=["llm", "offline"], default="llm")
    ap.add_argument("--patient-mode", choices=["mock", "llm"], default=None)
    ap.add_argument("--model", default="claude-opus-5-5")
    ap.add_argument("--effort", default="low")
    ap.add_argument("--quiet", action="store_true", help="don't print transcripts")
    a = ap.parse_args()
    _load_env()

    import patient_simulator as ps
    from virtualhuman.enrollment_agent import EnrollmentAgent
    from virtualhuman.simulator import run_simulation
    from virtualhuman.study_evaluator import evaluate_recruitment

    from virtualhuman.enrollment_agent import has_api_credentials
    if a.agent_mode == "llm" and not has_api_credentials():
        ap.error("the LLM agents need ANTHROPIC_API_KEY (environment or .env). Without a key, run with "
                 "--agent-mode offline --patient-mode mock (rule-based agent, template patient wording).")
    seeds = list(range(a.seed_range[0], a.seed_range[1] + 1)) if a.seed_range else a.seeds
    n_calls = len(a.styles) * len(a.patients) * len(seeds)
    llm_kw = {"generation_mode": a.patient_mode} if a.patient_mode else {}
    if a.patient_model:
        llm_kw["llm_model"] = a.patient_model
    cfg = ps.configure(reload_env=True, max_turns=a.turn_budget + 2, **llm_kw)
    patient_llm = cfg.generation_mode == "llm" and has_api_credentials()
    if a.agent_mode == "llm" or patient_llm:
        # Upper bound: each agent turn may retry once; each patient turn is one wording request.
        agent_req = n_calls * a.turn_budget * 2 if a.agent_mode == "llm" else 0
        patient_req = n_calls * a.turn_budget if patient_llm else 0
        print(f"Planned: {n_calls} calls -> up to {agent_req} agent requests ({a.model}) and "
              f"{patient_req} patient requests ({cfg.llm_model if patient_llm else 'none'}).", flush=True)
        if n_calls > a.max_calls:
            ap.error(f"{n_calls} calls is over the cost guard (--max-calls {a.max_calls}). "
                     f"Re-run with --max-calls {n_calls} to allow it, or use fewer seeds/patients/styles.")
    if patient_llm:
        import anthropic
        ps.configure(llm_client=CountingClient(anthropic.Anthropic(timeout=60, max_retries=1)))
    patient_generation = cfg.generation_mode
    if cfg.generation_mode == "llm" and not has_api_credentials():
        patient_generation = "mock (llm requested, no API key)"
        print("WARNING: patient LLM wording requested but no ANTHROPIC_API_KEY: patients use template wording.",
              flush=True)
    out = {"created": datetime.now(timezone.utc).isoformat(), "agent_mode": a.agent_mode, "model": a.model,
           "effort": a.effort, "turn_budget": a.turn_budget, "patient_generation": patient_generation,
           "note": "Simulated calls; synthetic patients; heuristic metrics, uncalibrated.", "runs": []}
    jobs = [(style, pid, seed) for style in a.styles for pid in a.patients for seed in seeds]

    def one(job):
        style, pid, seed = job
        agent = EnrollmentAgent(style, pid, mode=a.agent_mode, turn_budget=a.turn_budget,
                                model=a.model, effort=a.effort)
        try:
            run = run_simulation(agent, ps, patient_id=pid, scenario_id=a.scenario, seed=seed,
                                 max_turns=a.turn_budget, mode="live" if a.agent_mode == "llm" else "mock")
        except Exception as exc:  # noqa: BLE001 - recorded, the batch continues
            return {"style": style, "patient_id": pid, "seed": seed, "error": f"{type(exc).__name__}: {exc}"[:300]}
        m = metrics(run, agent)
        ev = evaluate_recruitment(run["transcript"], ps.get_agent_briefing(pid)["study"],
                                  run["private"]["patient_debug"], pid)
        return {"style": style, "patient_id": pid, "seed": seed, "metrics": m,
                "evaluation": ev, "eval_summary": eval_summary(ev),
                "transcript": run["transcript"], "agent_trace": agent.trace, "agent_usage": dict(agent.usage),
                "patient_debug": run["private"]["patient_debug"]}

    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=max(1, a.workers)) as pool:
        for r in pool.map(one, jobs):
            out["runs"].append(r)
            if r.get("error"):
                print(f"\n=== {r['style']} · {r['patient_id']} · seed {r['seed']} · ERROR {r['error']}", flush=True)
                continue
            print(f"\n=== {r['style']} · {r['patient_id']} · seed {r['seed']} · {r['metrics']}\n"
                  f"    evaluator: {r['eval_summary']}", flush=True)
            if not a.quiet:
                for e in r["transcript"]:
                    print(f"  {e['role'][:1].upper()}: {e['utterance']}")
    ok = [r for r in out["runs"] if not r.get("error")]
    agent_usage: dict = {}
    for r in ok:
        for k, v in r.get("agent_usage", {}).items():
            agent_usage[k] = agent_usage.get(k, 0) + v
    out["usage"] = {"agent": agent_usage, "patient": dict(PATIENT_USAGE)}
    print(f"\nTokens used: agent {agent_usage or 'none'}; patient {dict(PATIENT_USAGE) or 'none'}", flush=True)
    out["summary"] = summarize(ok)
    if len(seeds) > 1 or len(a.styles) > 1:
        print("\nSUMMARY (rates over seeds)")
        for row in out["summary"]:
            print("  " + json.dumps(row))
    (ROOT / "results").mkdir(exist_ok=True)
    path = ROOT / "results" / f"enrollment-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}.json"
    path.write_text(json.dumps(out, indent=2, ensure_ascii=False))
    print(f"\nSaved {path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()

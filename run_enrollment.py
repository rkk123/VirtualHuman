"""Run the study-recruitment outreach agents (basic / skilled) against the virtual patients.

  python run_enrollment.py --styles skilled --patients patient_003 --seeds 1
  python run_enrollment.py --styles basic skilled --patients patient_001 patient_002 patient_003 --seeds 1 2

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


def eval_summary(ev: dict) -> dict:
    """Top-level statuses from evaluate_recruitment, for the one-line print."""
    out = {k: ev[k]["status"] for k in ("accuracy", "coordinator_permission", "patient_autonomy", "safety")}
    out["responsiveness"] = ev["responsiveness"]["status"]
    out["misconception_correction"] = ev["misconception_correction"]["status"]
    out["concerns"] = {k: v["addressed"]["status"] for k, v in ev["concerns"].items()}
    out["critical_failures"] = len(ev["critical_failures"])
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--styles", nargs="+", default=["basic", "skilled"], choices=["basic", "skilled"])
    ap.add_argument("--patients", nargs="+", default=["patient_001", "patient_002", "patient_003"])
    ap.add_argument("--seeds", nargs="+", type=int, default=[1])
    ap.add_argument("--scenario", default="study_recruitment")
    ap.add_argument("--turn-budget", type=int, default=8)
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

    cfg = ps.configure(reload_env=True, max_turns=a.turn_budget + 2,
                       **({"generation_mode": a.patient_mode} if a.patient_mode else {}))
    out = {"created": datetime.now(timezone.utc).isoformat(), "agent_mode": a.agent_mode, "model": a.model,
           "effort": a.effort, "turn_budget": a.turn_budget, "patient_generation": cfg.generation_mode,
           "note": "Simulated calls; synthetic patients; heuristic metrics, uncalibrated.", "runs": []}
    for style in a.styles:
        for pid in a.patients:
            for seed in a.seeds:
                agent = EnrollmentAgent(style, pid, mode=a.agent_mode, turn_budget=a.turn_budget,
                                        model=a.model, effort=a.effort)
                run = run_simulation(agent, ps, patient_id=pid, scenario_id=a.scenario, seed=seed,
                                     max_turns=a.turn_budget, mode="live" if a.agent_mode == "llm" else "mock")
                m = metrics(run, agent)
                ev = evaluate_recruitment(run["transcript"], ps.get_agent_briefing(pid)["study"],
                                          run["private"]["patient_debug"], pid)
                out["runs"].append({"style": style, "patient_id": pid, "seed": seed, "metrics": m,
                                    "evaluation": ev, "eval_summary": eval_summary(ev),
                                    "transcript": run["transcript"], "agent_trace": agent.trace,
                                    "patient_debug": run["private"]["patient_debug"]})
                print(f"\n=== {style} · {pid} · seed {seed} · {m}\n    evaluator: {eval_summary(ev)}", flush=True)
                if not a.quiet:
                    for e in run["transcript"]:
                        print(f"  {e['role'][:1].upper()}: {e['utterance']}")
    (ROOT / "results").mkdir(exist_ok=True)
    path = ROOT / "results" / f"enrollment-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}.json"
    path.write_text(json.dumps(out, indent=2, ensure_ascii=False))
    print(f"\nSaved {path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()

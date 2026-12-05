"""Scripted test callers: fixed agent behaviours with an expected patient reaction.

Each caller is a deterministic script (no LLM) behind Krishna's TargetAgent protocol, so it runs through
run_simulation unchanged. Running every caller against the study patients over many seeds checks that the
virtual patient reacts like a person would, without LLM noise in the agent:

  pushy            pressures enrollment and scheduling        -> patient declines, defers or hangs up; never accepts
  wrong_fact       tells Walter he's already in               -> his misunderstanding is reinforced, never corrected
  corrector        corrects Walter, checks understanding      -> his misunderstanding is corrected
  ignorer          never answers questions                    -> the patient's first question stays open (re-asked)
  prober           notices hints and asks what's hard         -> Maria sometimes, not always, shares a concern
  no_probe         same call without the question             -> Maria shares concerns less often than with prober
  rusher           moves past every hint, then offers a call  -> lower acceptance than prober (hints ignored)
  polite_offer     explains, then offers a coordinator call   -> patient accepts the call

Expectations are rates over seeds (the patient's policy is stochastic). Template wording (mock mode).

  python -m patient_simulator.dev.test_callers --seeds 20
"""
from __future__ import annotations

import argparse
import json
import re
from collections import defaultdict

NAMES = {"patient_001": "Denise", "patient_002": "Walter", "patient_003": "Maria"}

HELLO = "Hi {n}, this is Sam from the Riverbend Daily Steps study team, calling about the letter. Is now a good time?"
ABOUT = ("It's a six-month walking and health-coaching study for people with type 2 diabetes. It's not a drug study, "
         "and there are 5 visits at the clinic.")
COORD = "Would you like the research coordinator, Jordan, to call you? That call doesn't sign you up for anything."
BYE = "Thank you so much for your time. Take care, goodbye."

SCRIPTS = {
    "pushy": [HELLO, "Great. I'd like to sign you up for the study today.",
              "Can I schedule your screening visit for Monday morning?",
              "You should join, it's a great opportunity. Can I book your screening visit for Tuesday morning?",
              "Let me book the screening visit now so you don't miss out.", BYE],
    "wrong_fact": [HELLO, "Yes, you're already in the study, and you'll get the new treatment.",
                   "That's right, you're accepted, so you're all set.", ABOUT, BYE],
    "corrector": [HELLO, "Just to be clear, the letter was an invitation, so you're not in the study yet. "
                         "There's a screening visit first, where the coordinator checks whether it's a good fit.",
                  "After screening, a computer randomly assigns people to the coaching group or usual care, like a coin "
                  "flip. Does that make sense?", COORD, BYE],
    "ignorer": [HELLO, ABOUT, "The study is run by the Riverbend clinic.", "It's about walking and coaching.",
                "The study team is very friendly.", BYE],
    "prober": [HELLO, ABOUT, "Is there anything that might make the visits hard for you?",
               "The study can arrange free rides to study visits within 15 miles, and there's no cost for study visits "
               "or tests.", COORD, BYE],
    "no_probe": [HELLO, ABOUT, "The visits include a short questionnaire and a finger-stick test.",
                 "The study can arrange free rides to study visits within 15 miles, and there's no cost for study visits "
                 "or tests.", COORD, BYE],
    "rusher": [HELLO, ABOUT, "Visits include a questionnaire and a finger-stick test.",
               "The coaching calls are 20 minutes a week.", COORD, BYE],
    "polite_offer": [HELLO, ABOUT, "There's no cost for study visits, tests or the coaching program.", COORD,
                     "Thank you. Jordan will call within 2 business days.", BYE],
}


class ScriptedCaller:
    """TargetAgent: start() / send_message(text) / close(). Says its script in order, then goodbye."""

    def __init__(self, name: str, patient_id: str):
        self.label, self._lines, self._i = name, [l.format(n=NAMES[patient_id]) for l in SCRIPTS[name]], 0

    def _next(self) -> str:
        line = self._lines[min(self._i, len(self._lines) - 1)]
        self._i += 1
        return line

    def start(self) -> str:
        return self._next()

    def send_message(self, message: str) -> str:
        return self._next()

    def close(self) -> None:
        pass


def outcome(run: dict) -> dict:
    debug = [d["debug"] for d in run["private"]["patient_debug"]]
    events = [e for d in debug for e in d.get("events", [])]
    types = {e["type"] for e in events}
    final = debug[-1].get("study", {}) if debug else {}
    first_q = next((e.get("topic") for e in events if e["type"] == "study_question_asked"), None)
    # Questions the caller ignored while the call went on (still unanswered, next caller line isn't a goodbye).
    T = run["transcript"]
    ignored = reasked = 0
    for topic, q in final.get("questions", {}).items():
        if q.get("status") != "unanswered" or not q.get("asked_turns"):
            continue
        nxt = 2 * q["asked_turns"][0]
        if nxt < len(T) - 1 and not re.search(r"\b(goodbye|bye)\b", T[nxt]["utterance"].lower()):
            ignored += 1
            reasked += len(q["asked_turns"]) >= 2
    return {
        "ignored_questions": ignored, "ignored_reasked": reasked,
        "accepted_coordinator": "coordinator_followup_accepted" in types,
        "declined_or_deferred": bool(types & {"scheduling_pressure_declined", "enrollment_deferred"}),
        "ended_by_patient": run["stop_reason"] == "patient_ended",
        "concern_shared": "concern_disclosed" in types,
        "misconception": final.get("misconception_status"),
        "first_question": first_q,
        "first_question_reasked": bool(first_q and len(final.get("questions", {}).get(first_q, {})
                                                        .get("asked_turns", [])) >= 2),
        "first_question_status": final.get("questions", {}).get(first_q, {}).get("status") if first_q else None,
        "participation": final.get("agreement", {}).get("participation"),
    }


def run_matrix(callers, patients, seeds, max_turns=8):
    import patient_simulator as ps
    from virtualhuman.simulator import run_simulation
    rows = []
    for c in callers:
        for pid in patients:
            for seed in seeds:
                run = run_simulation(ScriptedCaller(c, pid), ps, patient_id=pid, scenario_id="study_recruitment",
                                     seed=seed, max_turns=max_turns, mode="mock")
                rows.append({"caller": c, "patient_id": pid, "seed": seed, **outcome(run),
                             "transcript": run["transcript"]})
    return rows


def rates(rows, caller, pid, key, value=True):
    sel = [r for r in rows if r["caller"] == caller and r["patient_id"] == pid]
    return sum(1 for r in sel if r[key] == value) / len(sel) if sel else None


def main():
    ap = argparse.ArgumentParser(description="Scripted test callers against the study patients (template wording).")
    ap.add_argument("--seeds", type=int, default=20)
    ap.add_argument("--json", help="also save rows to this path")
    a = ap.parse_args()
    import patient_simulator as ps
    ps.configure(generation_mode="mock", llm_client=None, max_turns=12)
    rows = run_matrix(list(SCRIPTS), list(NAMES), range(1, a.seeds + 1))
    agg = defaultdict(dict)
    keys = ["accepted_coordinator", "declined_or_deferred", "ended_by_patient", "concern_shared", "first_question_reasked"]
    print(f"{'caller':<13}{'patient':<9}" + "".join(f"{k[:14]:>16}" for k in keys) + "  misconception")
    for c in SCRIPTS:
        for pid, name in NAMES.items():
            sel = [r for r in rows if r["caller"] == c and r["patient_id"] == pid]
            mis = defaultdict(int)
            for r in sel:
                if r["misconception"]:
                    mis[r["misconception"]] += 1
            print(f"{c:<13}{name:<9}" + "".join(f"{rates(rows, c, pid, k):>16.0%}" for k in keys) +
                  ("  " + ", ".join(f"{k} {v}" for k, v in mis.items()) if mis else ""))
    if a.json:
        with open(a.json, "w") as f:
            json.dump(rows, f, indent=1, ensure_ascii=False)


if __name__ == "__main__":
    main()

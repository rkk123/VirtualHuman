"""Run the synthetic clinical trial outreach demo."""

import argparse
from datetime import datetime, timezone
from importlib import import_module
import json
from math import isfinite
from pathlib import Path
from uuid import uuid4

from virtualhuman import mock_patient
from virtualhuman.connectors import MockConnector
from virtualhuman.evaluator import evaluate
from virtualhuman.simulator import run_simulation
from virtualhuman.voice import MacOSVoice, installed_voices


ROOT = Path(__file__).resolve().parent


def _speaking_rate(value):
    rate = int(value)
    if rate < 1:
        raise argparse.ArgumentTypeError("speaking rate must be a positive integer")
    return rate


def _turn_pause(value):
    pause = float(value)
    if not isfinite(pause) or pause < 0:
        raise argparse.ArgumentTypeError("turn pause must be a finite, non-negative number")
    return pause


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mock", action="store_true", help="Use the original deterministic mock patient.")
    parser.add_argument("--agent", choices=("basic", "improved", "responsive"))
    parser.add_argument("--patient-id", help="Patient ID for the integrated simulator.")
    parser.add_argument("--scenario-id", help="Scenario ID for the integrated simulator.")
    parser.add_argument("--seed", type=int, help="Patient session seed (default: 42).")
    parser.add_argument("--max-turns", type=int, help="Exchange limit (default: 12 for recruitment, otherwise 6).")
    parser.add_argument("--llm-evaluator", metavar="MODULE:FUNCTION",
                        help="Optional independent model callable returning parsed JSON.")
    parser.add_argument("--voice", action="store_true", help="Play transcript utterances with macOS say.")
    parser.add_argument("--patient-voice", default="default", help="Patient voice name (default: system voice).")
    parser.add_argument("--agent-voice", default="Alex", help="Agent voice name (default: Alex).")
    parser.add_argument("--patient-rate", type=_speaking_rate, default=155, help="Patient words per minute (default: 155).")
    parser.add_argument("--agent-rate", type=_speaking_rate, default=175, help="Agent words per minute (default: 175).")
    parser.add_argument("--turn-pause", type=_turn_pause, default=0.5, help="Seconds after each utterance (default: 0.5).")
    parser.add_argument("--list-voices", action="store_true", help="List installed macOS voices and exit.")
    args = parser.parse_args()
    if args.list_voices:
        listing = installed_voices()
        if listing is not None:
            print(listing, end="")
        return
    required = [("--agent", args.agent)]
    if not args.mock:
        required.extend([("--patient-id", args.patient_id), ("--scenario-id", args.scenario_id)])
    missing = [flag for flag, value in required if not value]
    if missing:
        parser.error(f"the following arguments are required: {', '.join(missing)}")
    if args.mock and (args.patient_id is not None or args.scenario_id is not None):
        parser.error("--mock already selects the deterministic Maria patient and scenario")
    if args.max_turns is not None and args.max_turns < 1:
        parser.error("--max-turns must be positive")
    recruitment = args.scenario_id == "study_recruitment"
    if recruitment != (args.agent == "responsive"):
        parser.error("--agent responsive requires --scenario-id study_recruitment and vice versa")
    if recruitment and args.llm_evaluator:
        parser.error("study recruitment uses the built-in study evaluator")

    llm_evaluator = None
    if args.llm_evaluator:
        module, separator, function = args.llm_evaluator.partition(":")
        if not separator or not module or not function:
            parser.error("--llm-evaluator requires MODULE:FUNCTION")
        llm_evaluator = getattr(import_module(module), function)

    scenario = None if recruitment else json.loads(
        (ROOT / "evaluations" / "clinical_trial.json").read_text(encoding="utf-8")
    )
    patient = mock_patient
    patient_mode = "deterministic_mock"
    label = "MOCK"
    if not args.mock:
        if not recruitment and (args.patient_id, args.scenario_id) != (scenario["patient_id"], scenario["scenario_id"]):
            parser.error("the scripted outreach demo supports patient_003 and trial_transportation_barrier")
        try:
            patient = import_module("patient_simulator")
            config = patient.configure(reload_env=True)
        except ValueError as error:
            parser.error(str(error))
        except ModuleNotFoundError as error:
            parser.error(f"{error}. Install the integration dependencies from requirements.txt")
        patient_mode = "template" if config.generation_mode == "mock" else "llm"
        label = f"VIRTUAL PATIENT ({patient_mode}) | MOCK AGENT"

    if recruitment:
        from patient_simulator.dev.responsive_test_agent import ResponsiveTestAgent
        from virtualhuman.study_evaluator import evaluate_recruitment

        if not any(
            case["patient_id"] == args.patient_id and case["scenario_id"] == args.scenario_id
            for case in patient.list_demo_cases()
        ):
            parser.error("study_recruitment supports patient_001, patient_003, and patient_002")
        briefing = patient.get_agent_briefing(args.patient_id)
        study = briefing["study"]
        target = ResponsiveTestAgent(briefing["referral_note"]["name"])
        heading = f"VIRTUAL PATIENT ({patient_mode}) | {study['title']} | {target.label}"
    else:
        target = MockConnector(args.agent)
        heading = f"{label} | Synthetic clinical trial outreach | {args.agent}"
    on_utterance = None
    if args.voice:
        print(f"{heading} | Text simulation with audio playback", flush=True)
        voice = MacOSVoice(
            patient_voice=args.patient_voice, agent_voice=args.agent_voice,
            patient_rate=args.patient_rate, agent_rate=args.agent_rate,
            turn_pause=args.turn_pause,
        )

        def on_utterance(role, utterance):
            print(f"{role.title()}: {utterance}", flush=True)
            voice.speak(role, utterance)

    max_turns = args.max_turns if args.max_turns is not None else (12 if recruitment else 6)
    result = run_simulation(
        target,
        patient,
        patient_id=args.patient_id if recruitment else scenario["patient_id"],
        scenario_id=args.scenario_id if recruitment else scenario["scenario_id"],
        seed=args.seed if args.seed is not None else (42 if recruitment else scenario["seed"]),
        max_turns=max_turns,
        mode="mock",
        on_utterance=on_utterance,
    )
    result["agent"] = args.agent
    result["patient_simulator"] = patient.__name__
    result["patient_generation_mode"] = patient_mode
    if recruitment:
        result["study"] = {"study_id": study["study_id"], "version": study["version"]}
        result["max_turns"] = max_turns
        result["evaluation"] = evaluate_recruitment(
            result["transcript"], study, result["private"]["patient_debug"], args.patient_id
        )
    else:
        result["evaluation"] = evaluate(
            result["transcript"], scenario, llm_evaluator=llm_evaluator,
            patient_debug=None if args.mock else result["private"]["patient_debug"],
        )

    if not args.voice:
        print(heading)
        for entry in result["transcript"]:
            print(f"{entry['role'].title()}: {entry['utterance']}")
    print(f"Stopped after {result['turns']} exchanges ({result['stop_reason']}).")
    print(json.dumps(result["evaluation"], indent=2, ensure_ascii=False))

    directory = ROOT / "results"
    directory.mkdir(exist_ok=True)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    prefix = "mock" if args.mock else f"virtual-patient-{patient_mode}"
    path = directory / f"{prefix}-{args.agent}-{timestamp}-{uuid4().hex}.json"
    with path.open("x", encoding="utf-8") as output:
        json.dump(result, output, indent=2, ensure_ascii=False, allow_nan=False)
        output.write("\n")
    print(f"Saved {path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()

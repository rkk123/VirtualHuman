"""Run the synthetic clinical trial outreach demo."""

import argparse
from datetime import datetime, timezone
from importlib import import_module
import json
from pathlib import Path
from uuid import uuid4

from virtualhuman import mock_patient
from virtualhuman.connectors import MockConnector
from virtualhuman.evaluator import evaluate
from virtualhuman.simulator import run_simulation


ROOT = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mock", action="store_true", required=True)
    parser.add_argument("--agent", choices=("basic", "improved"), required=True)
    parser.add_argument("--llm-evaluator", metavar="MODULE:FUNCTION",
                        help="Optional independent model callable returning parsed JSON.")
    args = parser.parse_args()

    llm_evaluator = None
    if args.llm_evaluator:
        module, separator, function = args.llm_evaluator.partition(":")
        if not separator or not module or not function:
            parser.error("--llm-evaluator requires MODULE:FUNCTION")
        llm_evaluator = getattr(import_module(module), function)

    scenario = json.loads((ROOT / "evaluations" / "clinical_trial.json").read_text(encoding="utf-8"))
    result = run_simulation(
        MockConnector(args.agent),
        mock_patient,
        patient_id=scenario["patient_id"],
        scenario_id=scenario["scenario_id"],
        seed=scenario["seed"],
        mode="mock",
    )
    result["agent"] = args.agent
    result["evaluation"] = evaluate(result["transcript"], scenario, llm_evaluator=llm_evaluator)

    print(f"MOCK | Synthetic clinical trial outreach | {args.agent}")
    for entry in result["transcript"]:
        print(f"{entry['role'].title()}: {entry['utterance']}")
    print(f"Stopped after {result['turns']} exchanges ({result['stop_reason']}).")
    print(json.dumps(result["evaluation"], indent=2, ensure_ascii=False))

    directory = ROOT / "results"
    directory.mkdir(exist_ok=True)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    path = directory / f"mock-{args.agent}-{timestamp}-{uuid4().hex}.json"
    with path.open("x", encoding="utf-8") as output:
        json.dump(result, output, indent=2, ensure_ascii=False, allow_nan=False)
        output.write("\n")
    print(f"Saved {path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()

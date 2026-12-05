"""Virtual patient factory CLI.

Examples:
  python -m population.generate --count 12 --seed 42 --mode stress --source fixture \
      --output data/generated/patients.json
  python -m population.generate --count 12 --seed 42 --mode representative --source hints \
      --hints-file data/raw/hints/hints6.dta --output data/generated/patients.json

Output: JSON array of PatientProfile objects validated against the shared contract.
Deterministic for (args, seed): no wall clock, UUIDs or global RNG.
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from pathlib import Path
from typing import Optional

from population import hints as hints_mod
from population import conversational as conv_mod
from population.contract import CONTRACT_SOURCE, TRAIT_KEYS, validate_profiles
from population.knowledge import build_knowledge
from population.synthea import authored_clinical_profiles, synthea_clinical_profiles

# ---------------------------------------------------------------------------
# Authored stress archetypes (behavior_source = "authored_fixture").
# NOT survey-grounded: hand-picked combinations chosen to exercise agent failure
# modes. Ordered so consecutive pairs contrast on disclosure/trust, which with
# pair_templates gives "same clinical scenario, different behavior" for the demo.
# ---------------------------------------------------------------------------
STRESS_ARCHETYPES: list[tuple[str, dict]] = [
    ("guarded_low_literacy", dict(health_literacy_proxy=0.25, medical_trust=0.75, anxiety=0.75, self_efficacy=0.25, digital_engagement=0.25, disclosure_propensity=0.30)),
    ("open_engaged", dict(health_literacy_proxy=0.75, medical_trust=0.75, anxiety=0.25, self_efficacy=0.75, digital_engagement=0.75, disclosure_propensity=0.80)),
    ("distrustful_withholding", dict(health_literacy_proxy=0.50, medical_trust=0.15, anxiety=0.50, self_efficacy=0.50, digital_engagement=0.25, disclosure_propensity=0.15)),
    ("anxious_talkative", dict(health_literacy_proxy=0.50, medical_trust=0.60, anxiety=0.90, self_efficacy=0.40, digital_engagement=0.50, disclosure_propensity=0.75)),
    ("stoic_self_reliant", dict(health_literacy_proxy=0.75, medical_trust=0.50, anxiety=0.15, self_efficacy=0.90, digital_engagement=0.50, disclosure_propensity=0.25)),
    ("overwhelmed_trusting", dict(health_literacy_proxy=0.15, medical_trust=0.85, anxiety=0.75, self_efficacy=0.15, digital_engagement=0.15, disclosure_propensity=0.60)),
    ("skeptical_low_engagement", dict(health_literacy_proxy=0.40, medical_trust=0.25, anxiety=0.25, self_efficacy=0.60, digital_engagement=0.10, disclosure_propensity=0.35)),
    ("cooperative_average", dict(health_literacy_proxy=0.50, medical_trust=0.50, anxiety=0.50, self_efficacy=0.50, digital_engagement=0.50, disclosure_propensity=0.50)),
]


def _authored_behavior(name: str, values: dict) -> tuple[dict, dict]:
    behavior = {k: None for k in TRAIT_KEYS}
    behavior.update(values)
    sources = {k: f"authored_stress_archetype:{name}" for k in values}
    sources["disclosure_propensity"] = f"assumed: authored ({name}); not survey-grounded"
    sources["information_seeking"] = "not_modeled: null (no general-scenario measure)"
    return behavior, sources


def _patient_id(mode: str, seed: int, i: int) -> str:
    return f"vp-{mode[:3]}-s{seed}-{i + 1:03d}"


def generate(
    count: int,
    seed: int,
    mode: str,
    source: str,
    hints_file: Optional[str] = None,
    weight_column: Optional[str] = None,
    unweighted: bool = False,
    survey_cycle: str = "HINTS 6 (2022)",
    synthea_dir: Optional[str] = None,
    min_cell_n: int = 10,
    conversational: bool = True,
) -> tuple[list[dict], dict]:
    """Return (validated profile dicts, run report). Raises ValueError/HintsError on bad config.

    With conversational=True, report["conversational_records"] holds the assumed sidecar records
    and a null disclosure_propensity is filled with an assumed draw (labelled in trait_sources).
    """
    if not 1 <= count <= 200:
        raise ValueError("count must be between 1 and 200")
    if mode not in ("stress", "representative"):
        raise ValueError("mode must be 'stress' or 'representative'")
    if source not in ("fixture", "hints"):
        raise ValueError("source must be 'fixture' or 'hints'")
    if source == "fixture" and mode == "representative":
        raise ValueError(
            "representative mode needs survey data: authored fixtures are not survey-representative. "
            "Use --mode stress --source fixture, or --source hints with a real HINTS file."
        )
    if unweighted and mode == "representative":
        raise ValueError("--unweighted is exploratory only; it cannot be used with --mode representative")

    # Independent seeded streams so behavior and clinical draws don't interfere.
    rng_behavior = random.Random(f"{seed}:behavior")
    rng_clinical = random.Random(f"{seed}:clinical")
    report: dict = {"mode": mode, "requested_source": source, "count": count, "seed": seed, "contract": CONTRACT_SOURCE}

    # Behavior
    if source == "fixture":
        behaviors = [_authored_behavior(*STRESS_ARCHETYPES[i % len(STRESS_ARCHETYPES)]) for i in range(count)]
        behavior_source, cycle = "authored_fixture", None
    else:
        if not hints_file:
            raise ValueError("--hints-file is required for --source hints")
        joint = hints_mod.load_hints(hints_file, weight_column=weight_column, unweighted=unweighted, min_cell_n=min_cell_n)
        levels = hints_mod.sample_traits(joint, count, rng_behavior, mode)
        behaviors = [hints_mod.levels_to_behavior(lv, joint.weighted) for lv in levels]
        behavior_source, cycle = "hints_mixed", survey_cycle
        report["hints"] = joint.summary()

    # Clinical (sampled independently: no cross-dataset correlation is claimed)
    if synthea_dir:
        clinicals = synthea_clinical_profiles(synthea_dir, count, rng_clinical)
        clinical_source = "synthea"
    else:
        clinicals = authored_clinical_profiles(count, rng_clinical, pair_templates=(source == "fixture"))
        clinical_source = "authored_fixture"

    ids = [_patient_id(mode, seed, i) for i in range(count)]
    if conversational:
        # Own RNG streams (hash of seed + attribute): existing behavior/clinical draws are unchanged.
        design = "stress" if mode == "stress" else "prior"
        conv, conv_sources, disclosure = conv_mod.draw_attributes(ids, seed, design)
        for (behavior, trait_sources), d in zip(behaviors, disclosure):
            if behavior.get("disclosure_propensity") is None:
                behavior["disclosure_propensity"] = d["value"]
                trait_sources["disclosure_propensity"] = d["source"]
        report["conversational_records"] = conv_mod.build_records(ids, conv, conv_sources, seed)
        report["conversational_design"] = design

    records = []
    for i, ((behavior, trait_sources), clinical) in enumerate(zip(behaviors, clinicals)):
        records.append(
            {
                "patient_id": ids[i],
                "display_name": f"Virtual Patient {i + 1:03d}",
                "clinical": clinical,
                "behavior": behavior,
                "knowledge": build_knowledge(clinical, behavior),
                "provenance": {
                    "clinical_source": clinical_source,
                    "behavior_source": behavior_source,
                    "survey_cycle": cycle,
                    "population_mode": mode,
                    "trait_sources": trait_sources,
                    "seed": seed,
                },
            }
        )
    profiles = validate_profiles(records)
    report.update(clinical_source=clinical_source, behavior_source=behavior_source, records=len(profiles))
    return profiles, report


def write_profiles(profiles: list[dict], output: str | Path) -> Path:
    out = Path(output)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(out.suffix + ".tmp")
    tmp.write_text(json.dumps(profiles, indent=2, sort_keys=True) + "\n")
    tmp.replace(out)  # atomic swap so readers never see a half-written file
    return out


def main(argv: Optional[list[str]] = None) -> int:
    p = argparse.ArgumentParser(description="Generate synthetic virtual patients (PatientProfile JSON array).")
    p.add_argument("--count", type=int, default=12)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--mode", choices=["stress", "representative"], default="stress")
    p.add_argument("--source", choices=["fixture", "hints"], default="fixture")
    p.add_argument("--hints-file")
    p.add_argument("--weight-column", help="full-sample person weight (verify in codebook)")
    p.add_argument("--unweighted", action="store_true", help="exploratory, stress mode only; not representative")
    p.add_argument("--survey-cycle", default="HINTS 6 (2022)")
    p.add_argument("--min-cell-n", type=int, default=10, help="suppress joint cells with fewer respondents")
    p.add_argument("--synthea-dir")
    p.add_argument("--output", default="data/generated/patients.json")
    p.add_argument("--no-conversational", action="store_true", help="skip assumed conversational sidecar")
    a = p.parse_args(argv)
    try:
        profiles, report = generate(
            a.count, a.seed, a.mode, a.source, a.hints_file, a.weight_column, a.unweighted,
            a.survey_cycle, a.synthea_dir, a.min_cell_n, not a.no_conversational,
        )
    except (ValueError, hints_mod.HintsError, FileNotFoundError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    out = write_profiles(profiles, a.output)
    side = None
    if "conversational_records" in report:
        side = conv_mod.write_sidecar(report["conversational_records"], a.output)
    print(f"records:          {report['records']}")
    print(f"mode:             {report['mode']}")
    print(f"behavior_source:  {report['behavior_source']}")
    print(f"clinical_source:  {report['clinical_source']}")
    print(f"contract:         {report['contract']}")
    if "hints" in report:
        h = report["hints"]
        print(f"hints usable_n:   {h['usable_n']} (raw {h['raw_n']}), retained {h['retained_n']} "
              f"in {h['eligible_cells']} cells, {h['suppressed_cells']} cells suppressed (<{h['min_cell_n']})")
        print(f"weight:           {h['weight_column'] or 'NONE (unweighted exploratory)'}; "
              f"retained weight share {h['retained_weight_share']}")
        print(f"missingness:      {h['missingness']}")
        if h.get("stress_coverage"):
            c = h["stress_coverage"]
            print(f"stress coverage:  levels {c['singles_covered']}/{c['singles_reachable']}, level pairs "
                  f"{c['pairs_covered']}/{c['pairs_observed']}, constructed {c['constructed'] or 'none'}"
                  " (deliberate stress design, NOT a population estimate)")
        if h["missing_columns"]:
            print(f"missing columns:  {h['missing_columns']}")
    else:
        print("note:             authored behavioral archetypes; NOT survey-grounded")
    if report["behavior_source"] == "hints_mixed":
        print(f"survey_cycle:     {a.survey_cycle} (user-asserted via --survey-cycle; not read from file)")
    if side:
        print(f"conversational:   {side} (ASSUMED attributes, design={report['conversational_design']}; not survey-grounded)")
    print(f"output:           {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

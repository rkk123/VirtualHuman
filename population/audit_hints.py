"""Aggregate-only audit of the HINTS population generator.

  python -m population.audit_hints data/raw/hints/HINTS6_STATA_20250731/hints6_public.dta \
      [--output data/generated/hints_audit.md]

Compares weighted trait-level distributions and trait relationships across:
  source     all usable respondents (weighted)
  retained   respondents in non-suppressed joint cells (weighted)
  rep_gen    representative-mode generated draws (default 2000, seeded)
  stress_gen stress-mode generated population (default 12, seeded)
and the effect of the v1 single-rule coarsening versus the v2 per-scale rules.
Never prints rows; level cells with fewer than 10 respondents are masked.
"""
from __future__ import annotations

import argparse
import random
import sys
from pathlib import Path

import pandas as pd

from population import hints as H

MASK_N = 10


def _wmean_corr(x: pd.Series, y: pd.Series, w: pd.Series) -> float | None:
    m = x.notna() & y.notna()
    if m.sum() < MASK_N:
        return None
    x, y, w = x[m], y[m], w[m]
    mx, my = (x * w).sum() / w.sum(), (y * w).sum() / w.sum()
    cov = (w * (x - mx) * (y - my)).sum()
    vx, vy = (w * (x - mx) ** 2).sum(), (w * (y - my) ** 2).sum()
    return float(cov / (vx * vy) ** 0.5) if vx > 0 and vy > 0 else None


def _level_dist(levels: pd.Series, w: pd.Series) -> dict:
    out = {}
    for lvl in H.LEVELS:
        m = levels == lvl
        n = int(m.sum())
        out[lvl] = None if 0 < n < MASK_N else round(float(w[m].sum() / w.sum()), 3)
    return out


def _corr_table(values: pd.DataFrame, w: pd.Series) -> dict:
    cols = list(values.columns)
    return {f"{a} x {b}": _wmean_corr(values[a], values[b], w) for i, a in enumerate(cols) for b in cols[i + 1:]}


def audit(path: str, seed: int = 42, rep_draws: int = 2000, stress_count: int = 12, min_cell_n: int = 10) -> dict:
    cols = [c for items in H.TRAIT_ITEMS.values() for c, *_ in items]
    with pd.read_stata(path, convert_categoricals=False, iterator=True) as r:
        all_cols = list(r.variable_labels())
    resolved = H.resolve_columns(all_cols, cols)
    wcol = H.detect_weight_column(all_cols)
    df = pd.read_stata(path, convert_categoricals=False, columns=list(resolved.values()) + [wcol])
    traits, _ = H.recode_traits(df)
    w = H.validate_weights(df[wcol])
    coarse = H.coarsen_frame(traits)
    usable = ~(coarse == "missing").all(axis=1)
    key = coarse[usable].apply(tuple, axis=1)
    sizes = key.map(key.value_counts())
    retained = pd.Series(False, index=df.index)
    retained[usable] = (sizes >= min_cell_n).values

    joint = H.build_joint(traits, w, min_cell_n=min_cell_n)
    rep = H.sample_traits(joint, rep_draws, random.Random(f"{seed}:audit-rep"), "representative")
    stress = H.sample_traits(joint, stress_count, random.Random(f"{seed}:behavior"), "stress")
    rep_df = pd.DataFrame(rep).drop(columns=[H.ORIGIN_KEY])
    stress_df = pd.DataFrame(stress).drop(columns=[H.ORIGIN_KEY])
    ones_r, ones_s = pd.Series(1.0, index=rep_df.index), pd.Series(1.0, index=stress_df.index)

    marg = {}
    for t in joint.traits:
        marg[t] = {
            "source": _level_dist(coarse.loc[usable, t], w[usable]),
            "retained": _level_dist(coarse.loc[retained, t], w[retained]),
            "rep_gen": _level_dist(rep_df[t], ones_r),
            # stress population is tiny and deliberately constructed; counts, not shares
            "stress_gen_counts": {l: int((stress_df[t] == l).sum()) for l in H.LEVELS},
        }

    lv = lambda frame: frame.apply(lambda c: c.map(H.LEVEL_VALUE)).astype(float)
    corr = {
        "source (continuous recodes)": _corr_table(traits[usable], w[usable]),
        "retained (continuous recodes)": _corr_table(traits[retained], w[retained]),
        "source (coarsened midpoints)": _corr_table(lv(coarse[usable]), w[usable]),
        "rep_gen (coarsened midpoints)": _corr_table(lv(rep_df), ones_r),
    }

    # v1 comparison: single rule for every scale
    saved = dict(H.COARSEN_CUTS)
    H.COARSEN_CUTS.clear()
    try:
        j1 = H.build_joint(traits, w, min_cell_n=min_cell_n)
        v1 = {"eligible_cells": len(j1.cells), "retained_weight_share": round(j1.retained_weight_share, 4),
              "low_trust_eligible_cells": sum(1 for c in j1.cells if c[j1.traits.index("medical_trust")] == "low")}
    finally:
        H.COARSEN_CUTS.update(saved)
    v2 = {"eligible_cells": len(joint.cells), "retained_weight_share": round(joint.retained_weight_share, 4),
          "low_trust_eligible_cells": sum(1 for c in joint.cells if c[joint.traits.index("medical_trust")] == "low")}
    raw_trust = (w.groupby(df[resolved["TrustHCSystem"]]).sum() / w.sum()).round(3)
    return {
        "usable_n": int(usable.sum()), "retained_n": int(retained.sum()), "weight_column": wcol,
        "trust_codes_weighted": {int(k): float(v) for k, v in raw_trust.items() if k > 0},
        "marginals": marg, "correlations": corr, "v1": v1, "v2": v2,
        "stress_coverage": joint.diagnostics.get("stress_coverage"),
        "rep_draws": rep_draws, "stress_count": stress_count, "seed": seed,
    }


def to_markdown(r: dict) -> str:
    L = ["# HINTS population generator audit (aggregate only)", "",
         f"Usable respondents: {r['usable_n']}. Retained after suppressing joint cells under 10 respondents: "
         f"{r['retained_n']}. Weight: `{r['weight_column']}`. Seed {r['seed']}.",
         "Shares are weighted. A cell shown as `<10` has fewer than 10 respondents and is masked.", "",
         "## Coarsening v1 (single rule) vs v2 (per-scale rules)", "",
         "| | eligible cells | retained weight share | low-trust eligible cells |", "|---|---|---|---|",
         f"| v1 | {r['v1']['eligible_cells']} | {r['v1']['retained_weight_share']} | {r['v1']['low_trust_eligible_cells']} |",
         f"| v2 | {r['v2']['eligible_cells']} | {r['v2']['retained_weight_share']} | {r['v2']['low_trust_eligible_cells']} |", "",
         f"TrustHCSystem weighted answer shares (1=A lot … 4=Not at all): {r['trust_codes_weighted']}", "",
         "## Trait-level distributions", ""]
    for t, d in r["marginals"].items():
        L += [f"### {t}", "", "| level | source | retained | representative draws | stress population (count) |",
              "|---|---|---|---|---|"]
        for lvl in H.LEVELS:
            f = lambda v: "<10" if v is None else v
            L.append(f"| {lvl} | {f(d['source'][lvl])} | {f(d['retained'][lvl])} | {f(d['rep_gen'][lvl])} | "
                     f"{d['stress_gen_counts'][lvl]} |")
        L.append("")
    L += ["## Pairwise relationships (weighted Pearson r)", ""]
    keys = list(next(iter(r["correlations"].values())).keys())
    L += ["| pair | " + " | ".join(r["correlations"]) + " |", "|---" * (len(r["correlations"]) + 1) + "|"]
    for k in keys:
        L.append(f"| {k} | " + " | ".join("n/a" if v[k] is None else f"{v[k]:.2f}" for v in r["correlations"].values()) + " |")
    L += ["", "## Stress coverage", "", f"{r['stress_coverage']}", "",
          "Representative draws reproduce the retained distribution, not the source distribution: rare levels "
          "thinned by suppression stay thin. The stress population is a deliberate coverage design and is not a "
          "population estimate."]
    return "\n".join(L) + "\n"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("path")
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--output", default="data/generated/hints_audit.md")
    a = p.parse_args(argv)
    if not Path(a.path).is_file():
        print(f"error: file not found: {a.path}", file=sys.stderr)
        return 2
    md = to_markdown(audit(a.path, seed=a.seed))
    Path(a.output).parent.mkdir(parents=True, exist_ok=True)
    Path(a.output).write_text(md)
    print(md)
    return 0


if __name__ == "__main__":
    sys.exit(main())

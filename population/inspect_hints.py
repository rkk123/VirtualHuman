"""Aggregate-only inspection of a HINTS Stata file, for verifying recodes against the codebook.

  python -m population.inspect_hints data/raw/hints/HINTS6_STATA_20250731/hints6_public.dta

Prints only metadata and per-code counts for the trait items (never individual
rows or identifiers). Codes with fewer than --min-count respondents are shown
as "<N" so small cells aren't exposed.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

import pandas as pd

from population import hints


def read_metadata(path: str | Path) -> tuple[list[str], dict[str, str], dict[str, dict]]:
    """Return (columns, variable labels, {column: {code: label}}) without loading data rows."""
    with pd.read_stata(path, convert_categoricals=False, iterator=True) as r:
        var_labels = r.variable_labels()
        label_sets = r.value_labels()
        cols = list(var_labels)
        # pandas does not expose the variable -> label-set mapping publicly.
        lbl_names = list(getattr(r, "_lbllist", []) or [])
    per_col = {}
    for col, name in zip(cols, lbl_names):
        if name and name in label_sets:
            per_col[col] = {int(k): v for k, v in label_sets[name].items()}
    return cols, var_labels, per_col


def inspect(path: str | Path, min_count: int = 10, min_cell_n: int = 10, weight_column: str | None = None) -> dict:
    cols, var_labels, value_labels = read_metadata(path)
    item_specs = {col: (lo, hi, kind, trait) for trait, items in hints.TRAIT_ITEMS.items() for col, lo, hi, kind in items}
    resolved = hints.resolve_columns(cols, list(item_specs))
    weight_candidates = [c for c in cols if re.search(r"wt0$", c, re.I)]
    replicate_count = len([c for c in cols if re.search(r"wt[1-9]\d*$", c, re.I)])
    try:
        weight = hints.detect_weight_column(cols, weight_column)
        weight_error = None
    except hints.HintsError as exc:
        weight, weight_error = None, str(exc)

    df = pd.read_stata(path, convert_categoricals=False, columns=list(resolved.values()) + ([weight] if weight else []))
    items = {}
    for want, actual in resolved.items():
        lo, hi, kind, trait = item_specs[want]
        counts = df[actual].value_counts(dropna=False).sort_index()
        rows = []
        for code, n in counts.items():
            code_i = int(code) if pd.notna(code) else None
            valid = code_i is not None and lo <= code_i <= hi
            rows.append({
                "code": code_i,
                "label": value_labels.get(actual, {}).get(code_i, ""),
                "n": int(n) if n >= min_count else f"<{min_count}",
                "recoded": round(hints._transform(code_i, kind), 3) if valid else None,
            })
        items[want] = {"column": actual, "trait": trait, "question": var_labels.get(actual, ""), "codes": rows}

    joint = hints.joint_from_frame(df, weight, min_cell_n=min_cell_n)
    return {
        "file": str(path),
        "n_columns": len(cols),
        "n_rows": int(len(df)),
        "missing_items": [w for w in item_specs if w not in resolved],
        "weight_column": weight,
        "weight_error": weight_error,
        "weight_candidates": weight_candidates,
        "replicate_weight_columns": replicate_count,
        "items": items,
        "joint": joint.summary(),
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Aggregate-only HINTS inspection for codebook verification.")
    p.add_argument("path")
    p.add_argument("--min-count", type=int, default=10)
    p.add_argument("--min-cell-n", type=int, default=10)
    p.add_argument("--weight-column")
    a = p.parse_args(argv)
    if not Path(a.path).is_file():
        print(f"error: file not found: {a.path}", file=sys.stderr)
        return 2
    try:
        r = inspect(a.path, a.min_count, a.min_cell_n, a.weight_column)
    except (hints.HintsError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(f"file: {r['file']}\nrows: {r['n_rows']}  columns: {r['n_columns']}")
    print(f"weight: {r['weight_column'] or 'NOT VERIFIED'}  candidates={r['weight_candidates']}  "
          f"replicate columns={r['replicate_weight_columns']}")
    if r["weight_error"]:
        print(f"weight error: {r['weight_error']}")
    if r["missing_items"]:
        print(f"MISSING ITEMS: {r['missing_items']}")
    for want, it in r["items"].items():
        print(f"\n{want} -> trait {it['trait']}\n  Q: {it['question']}")
        for c in it["codes"]:
            rec = "null" if c["recoded"] is None else c["recoded"]
            print(f"  {str(c['code']):>4}  n={str(c['n']):>6}  -> {rec:<6}  {c['label']}")
    j = r["joint"]
    print(f"\njoint: usable_n={j['usable_n']} retained_n={j['retained_n']} cells={j['eligible_cells']} "
          f"suppressed={j['suppressed_cells']} (<{j['min_cell_n']}) retained_weight_share={j['retained_weight_share']}")
    print(f"missingness: {j['missingness']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

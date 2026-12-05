"""HINTS survey loading, recoding and weighted joint-distribution sampling.

Privacy/ethics (NCI terms): only the selected trait columns plus the verified
full-sample weight are ever loaded; respondent identifiers are never read.
Nothing here returns or logs individual rows: downstream code only sees
aggregated, coarsened, sparse-cell-suppressed joint counts.

Recodes are engineering proxies, NOT validated scales. The code ranges and
scale directions below follow 01_DATA_AND_POPULATION.md and MUST be checked
against the official HINTS 6 codebook before results are presented as
survey-informed. `TRAIT_ITEMS` is the single place to correct them.
"""
from __future__ import annotations

import math
import random
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import pandas as pd

# trait -> list of (column, valid_min, valid_max, transform). Transform maps a
# valid code to [0, 1] with 1 = more of the trait. Codes outside the valid range
# (including HINTS negative sentinels for missing/skip/inapplicable) -> null.
ItemSpec = tuple[str, int, int, str]

TRAIT_ITEMS: dict[str, list[ItemSpec]] = {
    "health_literacy_proxy": [("ConfidentMedForms", 1, 4, "rev4")],
    "medical_trust": [("TrustHCSystem", 1, 4, "rev4")],
    "anxiety": [("Nervous", 1, 4, "rev4"), ("Worrying", 1, 4, "rev4")],
    "self_efficacy": [("OwnAbilityTakeCareHealth", 1, 5, "rev5")],
    "digital_engagement": [("AccessOnlineRecord2", 0, 4, "div4")],  # code 5 = not offered -> null
}
# Traits deliberately NOT survey-sourced:
NON_SURVEY_TRAITS = {
    "information_seeking": "not_modeled: HINTS SeekCancerInfo is cancer-specific, not general info seeking",
    "disclosure_propensity": "not_observed: no HINTS item measures disclosure; null (engine neutral fallback)",
}
TRAIT_NOTES = {
    "health_literacy_proxy": "hints:ConfidentMedForms (4-x)/3; form-confidence proxy, not full literacy",
    "medical_trust": "hints:TrustHCSystem (4-x)/3; health-system trust, not physician trust",
    "anxiety": "hints:mean(Nervous,Worrying) (4-x)/3; recent anxiety symptoms, not health anxiety",
    "self_efficacy": "hints:OwnAbilityTakeCareHealth (5-x)/4",
    "digital_engagement": "hints:AccessOnlineRecord2 x/4; 'not offered' -> null",
}

LEVELS = ("low", "medium", "high", "missing")
LEVEL_VALUE = {"low": 0.15, "medium": 0.5, "high": 0.85, "missing": None}

_REPLICATE_RE = re.compile(r"finwt([1-9]\d*)$", re.I)
_FULLSAMPLE_RE = re.compile(r"finwt0$", re.I)


class HintsError(RuntimeError):
    """Raised when the HINTS file or its weight cannot be validated. Never silently falls back."""


def _transform(code: float, kind: str) -> float:
    if kind == "rev4":
        return (4 - code) / 3
    if kind == "rev5":
        return (5 - code) / 4
    if kind == "div4":
        return code / 4
    raise ValueError(kind)


def recode_item(series: pd.Series, vmin: int, vmax: int, kind: str) -> pd.Series:
    """Map raw codes to [0,1]; anything non-integer or outside [vmin, vmax] becomes NaN."""
    s = pd.to_numeric(series, errors="coerce")
    valid = s.notna() & (s >= vmin) & (s <= vmax) & (s == s.round())
    out = pd.Series(float("nan"), index=series.index)
    out[valid] = s[valid].map(lambda c: _transform(float(c), kind))
    return out


def resolve_columns(df_columns, wanted: list[str]) -> dict[str, str]:
    """Case-insensitive column resolution: {wanted_name: actual_name} for those present."""
    lookup = {c.lower(): c for c in df_columns}
    return {w: lookup[w.lower()] for w in wanted if w.lower() in lookup}


def detect_weight_column(df_columns, explicit: Optional[str] = None) -> str:
    """Return the verified full-sample person weight column name or raise HintsError.

    Accepts an explicit name (case-insensitive) unless it looks like a replicate
    weight. Otherwise requires exactly one column ending in 'finwt0'.
    """
    cols = list(df_columns)
    if explicit:
        match = resolve_columns(cols, [explicit])
        if not match:
            raise HintsError(f"weight column '{explicit}' not found in file")
        name = match[explicit]
        if _REPLICATE_RE.search(name):
            raise HintsError(f"'{name}' looks like a replicate weight; pass the full-sample weight")
        return name
    candidates = [c for c in cols if _FULLSAMPLE_RE.search(c)]
    if len(candidates) != 1:
        raise HintsError(
            f"could not verify a single full-sample weight column (found {candidates or 'none'}); "
            "check the codebook and pass --weight-column, or use --unweighted with --mode stress"
        )
    return candidates[0]


def validate_weights(w: pd.Series) -> pd.Series:
    w = pd.to_numeric(w, errors="coerce")
    bad = int((w.isna() | (w <= 0)).sum())
    if bad:
        raise HintsError(f"weight column has {bad} missing or non-positive values; refusing to use it")
    return w.astype(float)


def recode_traits(df: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Return (trait frame with values in [0,1] or NaN, diagnostics). Missing items -> all-NaN trait."""
    wanted = [item[0] for items in TRAIT_ITEMS.values() for item in items]
    resolved = resolve_columns(df.columns, wanted)
    traits = pd.DataFrame(index=df.index)
    diag: dict = {"resolved_columns": resolved, "missing_columns": [w for w in wanted if w not in resolved]}
    supported = []
    for trait, items in TRAIT_ITEMS.items():
        parts = [recode_item(df[resolved[col]], lo, hi, kind) for col, lo, hi, kind in items if col in resolved]
        if parts:
            # Mean of available items per respondent (documented: anxiety uses both when present).
            traits[trait] = pd.concat(parts, axis=1).mean(axis=1, skipna=True)
            supported.append(trait)
        else:
            traits[trait] = float("nan")
    diag["supported_traits"] = supported
    diag["missingness"] = {t: round(float(traits[t].isna().mean()), 4) for t in TRAIT_ITEMS}
    return traits, diag


# Coarsening rules, stated in answer categories (v2, after the low-trust audit).
# (low_max, high_min): level = low if v <= low_max, high if v >= high_min, else medium.
#   health_literacy_proxy  ConfidentMedForms: Very=high, Somewhat=medium, A little/Not at all=low
#   medical_trust          TrustHCSystem:     A lot=high, Some=medium, A little/Not at all=low
#   anxiety                mean(Nervous, Worrying): Not at all on both=low; average at or above
#                          "More than half the days" side of the midpoint (>=0.5, GAD-2-like) = high
#   self_efficacy          Completely/Very confident=high, Somewhat=medium, A little/Not at all=low
#   digital_engagement     0 portal visits=low, 1-5=medium, 6+=high ('not offered' stays null)
# v1 used one rule (<=0.25 low, >=0.75 high) for every scale, which put "A little" trust into
# medium and left only "Not at all" (3.4% weighted) as low trust.
COARSEN_CUTS: dict[str, tuple[float, float]] = {
    "health_literacy_proxy": (0.34, 0.99),
    "medical_trust": (0.34, 0.99),
    "anxiety": (0.0, 0.5),
    "self_efficacy": (0.25, 0.75),
    "digital_engagement": (0.0, 0.75),
}
_DEFAULT_CUTS = (0.25, 0.75)


def coarsen(value: float, trait: Optional[str] = None) -> str:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return "missing"
    low_max, high_min = COARSEN_CUTS.get(trait, _DEFAULT_CUTS)
    return "low" if value <= low_max + 1e-9 else "high" if value >= high_min - 1e-9 else "medium"


@dataclass
class JointDistribution:
    """Weighted joint counts over coarsened trait levels, after sparse-cell suppression."""

    traits: list[str]
    cells: list[tuple[str, ...]]
    weights: list[float]
    usable_n: int
    retained_n: int
    retained_weight_share: float
    suppressed_cells: int
    min_cell_n: int
    weighted: bool
    diagnostics: dict = field(default_factory=dict)
    # Unweighted respondent counts per (trait, level) among usable rows; aggregate only.
    level_support: dict = field(default_factory=dict)

    def summary(self) -> dict:
        """Aggregate-only summary safe to print (no rows, no small cells)."""
        return {
            "traits": self.traits,
            "usable_n": self.usable_n,
            "retained_n": self.retained_n,
            "retained_weight_share": round(self.retained_weight_share, 4),
            "eligible_cells": len(self.cells),
            "suppressed_cells": self.suppressed_cells,
            "min_cell_n": self.min_cell_n,
            "weighted": self.weighted,
            **self.diagnostics,
        }


def coarsen_frame(traits: pd.DataFrame) -> pd.DataFrame:
    cols = [t for t in TRAIT_ITEMS if t in traits.columns]
    return pd.DataFrame({t: traits[t].map(lambda v, t=t: coarsen(v, t)) for t in cols}, index=traits.index)


def build_joint(
    traits: pd.DataFrame, weights: Optional[pd.Series], min_cell_n: int = 10, diagnostics: Optional[dict] = None
) -> JointDistribution:
    coarse = coarsen_frame(traits)
    cols = list(coarse.columns)
    # A respondent with every trait missing carries no information.
    usable = ~(coarse == "missing").all(axis=1)
    coarse = coarse[usable]
    w = (weights[usable] if weights is not None else pd.Series(1.0, index=coarse.index)).astype(float)
    key = coarse.apply(tuple, axis=1)
    grouped = pd.DataFrame({"key": key, "w": w}).groupby("key")["w"].agg(["size", "sum"])
    eligible = grouped[grouped["size"] >= min_cell_n].sort_index()  # sorted -> deterministic order
    if eligible.empty:
        raise HintsError(f"no joint cells have >= {min_cell_n} respondents; cannot sample safely")
    total_w = float(grouped["sum"].sum())
    support = {t: {lvl: int(n) for lvl, n in coarse[t].value_counts().items()} for t in cols}
    return JointDistribution(
        traits=cols,
        cells=list(eligible.index),
        weights=[float(x) for x in eligible["sum"]],
        usable_n=int(usable.sum()),
        retained_n=int(eligible["size"].sum()),
        retained_weight_share=float(eligible["sum"].sum()) / total_w,
        suppressed_cells=int((grouped["size"] < min_cell_n).sum()),
        min_cell_n=min_cell_n,
        weighted=weights is not None,
        diagnostics=diagnostics or {},
        level_support=support,
    )


ORIGIN_KEY = "__origin__"  # "weighted_draw" | "coverage_observed" | "constructed"


def _singles(cell: tuple, traits: list[str]) -> set:
    return {(t, l) for t, l in zip(traits, cell) if l != "missing"}


def _pairs(cell: tuple, traits: list[str]) -> set:
    items = [(t, l) for t, l in zip(traits, cell) if l != "missing"]
    return {(a, b) for i, a in enumerate(items) for b in items[i + 1:]}


def _distance(a: tuple, b: tuple) -> int:
    return sum(x != y for x, y in zip(a, b))


def coverage_select(
    joint: JointDistribution, count: int, rng: random.Random, allow_constructed: bool = True
) -> tuple[list[tuple], list[str], dict]:
    """Greedy stress design over eligible observed cells.

    Each pick maximizes, in order: new (trait, level) singles covered, new level pairs covered,
    minimum Hamming distance to already-picked cells (contrast). Ties broken by the seeded RNG.
    "missing" never counts as a level to cover. If a level with >= min_cell_n respondents is
    still uncovered, a CONSTRUCTED vector is made by overriding one trait of an observed cell;
    it is labelled as not observed jointly. Returns (cells, origins, coverage report).
    """
    traits = joint.traits
    pool = list(joint.cells)
    rng.shuffle(pool)  # random tie-break order, deterministic for the seed
    picked: list[tuple] = []
    origins: list[str] = []
    cov_s: set = set()
    cov_p: set = set()
    while len(picked) < count:
        candidates = [c for c in pool if c not in picked] or pool
        def score(c):
            mind = min((_distance(c, p) for p in picked), default=len(traits))
            return (len(_singles(c, traits) - cov_s), len(_pairs(c, traits) - cov_p), mind)
        best = max(candidates, key=score)  # max() keeps first among ties -> shuffled order
        picked.append(best)
        origins.append("coverage_observed")
        cov_s |= _singles(best, traits)
        cov_p |= _pairs(best, traits)

    reachable = {(t, l) for t, levels in joint.level_support.items() for l, n in levels.items()
                 if l != "missing" and n >= joint.min_cell_n}
    uncovered = sorted(reachable - cov_s)
    constructed = []
    if allow_constructed and uncovered:
        for t, l in uncovered:
            if (t, l) in cov_s:
                continue
            idx = traits.index(t)
            # Override trait t on the observed pick where doing so keeps the most coverage.
            best_i, best_cov = None, -1
            for i, c in enumerate(picked):
                if origins[i] == "constructed":
                    continue
                trial = picked[:i] + [c[:idx] + (l,) + c[idx + 1:]] + picked[i + 1:]
                cov = len(set().union(*(_singles(x, traits) for x in trial)))
                if cov > best_cov:
                    best_i, best_cov = i, cov
            if best_i is None:
                break
            c = picked[best_i]
            picked[best_i] = c[:idx] + (l,) + c[idx + 1:]
            origins[best_i] = "constructed"
            constructed.append(f"{t}={l}")
            cov_s = set().union(*(_singles(c, traits) for c in picked))
            cov_p = set().union(*(_pairs(c, traits) for c in picked))
    all_singles = reachable
    observed_pairs = set().union(*(_pairs(c, traits) for c in joint.cells))
    report = {
        "singles_covered": len(cov_s & all_singles),
        "singles_reachable": len(all_singles),
        "pairs_covered": len(cov_p & observed_pairs),
        "pairs_observed": len(observed_pairs),
        "uncovered_levels": sorted(f"{t}={l}" for t, l in all_singles - cov_s),
        "constructed": constructed,
    }
    return picked, origins, report


def sample_traits(
    joint: JointDistribution, count: int, rng: random.Random, mode: str, allow_constructed: bool = True
) -> list[dict]:
    """Draw joint trait vectors; each dict carries ORIGIN_KEY.

    representative: proportional to eligible weighted counts (requires weighted joint).
    stress: greedy coverage/contrast design (see coverage_select); NOT a population estimate.
    """
    if mode == "representative":
        if not joint.weighted:
            raise HintsError("representative mode requires a verified survey weight")
        picks = rng.choices(joint.cells, weights=joint.weights, k=count)
        origins = ["weighted_draw"] * count
    elif mode == "stress":
        picks, origins, report = coverage_select(joint, count, rng, allow_constructed)
        joint.diagnostics["stress_coverage"] = report
    else:
        raise ValueError(mode)
    return [{**{t: lvl for t, lvl in zip(joint.traits, cell)}, ORIGIN_KEY: o} for cell, o in zip(picks, origins)]


_ORIGIN_NOTE = {
    "weighted_draw": "representative-informed: weighted draw from eligible observed cells",
    "coverage_observed": "STRESS DESIGN: coverage-selected observed cell, not a population estimate",
    "constructed": "STRESS DESIGN: CONSTRUCTED combination (levels observed, joint combination not an eligible observed cell)",
}


def levels_to_behavior(levels: dict, weighted: bool = True) -> tuple[dict, dict]:
    """Convert sampled levels to contract trait values and per-trait sources."""
    behavior, sources = {}, {}
    tag = "" if weighted else "; UNWEIGHTED EXPLORATORY (not representative)"
    origin = levels.get(ORIGIN_KEY)
    otag = f"; {_ORIGIN_NOTE[origin]}" if origin else ""
    for trait in TRAIT_ITEMS:
        lvl = levels.get(trait, "missing")
        behavior[trait] = LEVEL_VALUE[lvl]
        sources[trait] = (
            (f"{TRAIT_NOTES[trait]}; level={lvl} midpoint" if lvl != "missing" else f"{TRAIT_NOTES[trait]}; missing in sampled cell -> null") + otag + tag
        )
    for trait, note in NON_SURVEY_TRAITS.items():
        behavior[trait] = None
        sources[trait] = note
    return behavior, sources


def load_hints(
    path: str | Path, weight_column: Optional[str] = None, unweighted: bool = False, min_cell_n: int = 10
) -> JointDistribution:
    """Load a HINTS Stata file, recode, and build the suppressed joint distribution."""
    path = Path(path)
    if not path.is_file():
        raise HintsError(f"HINTS file not found: {path} (download manually from hints.cancer.gov; see 01 brief)")
    # Read header only first so we load only selected columns (never identifiers).
    try:
        with pd.read_stata(path, convert_categoricals=False, iterator=True) as reader:
            all_cols = list(reader.variable_labels().keys())
    except Exception as exc:  # noqa: BLE001 - surface any parse failure clearly
        raise HintsError(f"could not parse Stata file {path}: {exc}") from exc

    wanted = [item[0] for items in TRAIT_ITEMS.values() for item in items]
    resolved = resolve_columns(all_cols, wanted)
    if not resolved:
        raise HintsError("none of the expected HINTS trait columns were found; verify the file/cycle")
    weight_col = None if unweighted else detect_weight_column(all_cols, weight_column)
    usecols = list(resolved.values()) + ([weight_col] if weight_col else [])
    df = pd.read_stata(path, convert_categoricals=False, columns=usecols)
    return joint_from_frame(df, weight_col, min_cell_n)


def joint_from_frame(df: pd.DataFrame, weight_col: Optional[str], min_cell_n: int = 10) -> JointDistribution:
    """Testable core: recode + weight validation + joint aggregation from an in-memory frame."""
    traits, diag = recode_traits(df)
    weights = validate_weights(df[weight_col]) if weight_col else None
    diag["weight_column"] = weight_col
    diag["raw_n"] = int(len(df))
    return build_joint(traits, weights, min_cell_n=min_cell_n, diagnostics=diag)

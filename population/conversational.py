"""Assumed conversational behavioral attributes (NOT survey-derived).

These attributes are not in the frozen v0.1 `BehavioralProfile`, so they are kept
in a SIDECAR file keyed by patient_id (`<output>.conversational.json`). That
keeps `patients.json` v0.1-valid. See population/SCHEMA_PROPOSAL.md for the
proposed optional schema extension, pending Person 3.

`disclosure_propensity` already exists in v0.1 `BehavioralProfile`, so it is
filled there (when null) and labelled assumed. It is not duplicated in the sidecar.

Every value is drawn from its own seeded RNG stream, independently of
demographics, clinical data and the HINTS-derived traits. Nothing here is
inferred from other attributes.
"""
from __future__ import annotations

import hashlib
import json
import random
from pathlib import Path
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

SIDECAR_VERSION = "conversational-v0.1-proposal"

CONVERSATIONAL_KEYS = (
    "talkativeness",          # 1 = long, elaborated answers
    "history_recall",         # 1 = remembers medical history details well
    "topic_switching",        # 1 = often drifts to other topics
    "patience",               # 1 = tolerates long or repetitive conversations
    "directness",             # 1 = says plainly what they think or need
    "risk_tolerance",         # 1 = comfortable deferring or skipping care steps
    "human_preference",       # 1 = strongly prefers a human over an automated agent
)

_Score = Optional[float]


class ConversationalProfile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    talkativeness: _Score = Field(default=None, ge=0, le=1)
    history_recall: _Score = Field(default=None, ge=0, le=1)
    topic_switching: _Score = Field(default=None, ge=0, le=1)
    patience: _Score = Field(default=None, ge=0, le=1)
    directness: _Score = Field(default=None, ge=0, le=1)
    risk_tolerance: _Score = Field(default=None, ge=0, le=1)
    human_preference: _Score = Field(default=None, ge=0, le=1)


class ConversationalRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")
    patient_id: str
    conversational: ConversationalProfile
    sources: dict[str, str]
    seed: int
    schema_version: str = SIDECAR_VERSION


def _stream(seed: int, label: str) -> random.Random:
    digest = hashlib.sha256(f"{seed}:conversational:{label}".encode()).hexdigest()
    return random.Random(int(digest[:16], 16))


def _stratified(n: int, rng: random.Random) -> list[float]:
    """Balanced low/medium/high levels in shuffled order, with small jitter (stress designs)."""
    centers = [0.15, 0.5, 0.85]
    vals = [centers[i % 3] for i in range(n)]
    rng.shuffle(vals)
    return [round(min(1.0, max(0.0, v + rng.uniform(-0.1, 0.1))), 2) for v in vals]


def draw_attributes(patient_ids: list[str], seed: int, design: str) -> tuple[list[dict], list[dict], list[dict]]:
    """Return (conversational dicts, sources dicts, disclosure draws) for each patient.

    design="stress": per-attribute stratified levels, independently shuffled per attribute, so the
                     population covers low/medium/high on each dimension and mixes them.
    design="prior":  independent Beta(2,2) draws per attribute and patient (weak, centred prior).
    """
    keys = list(CONVERSATIONAL_KEYS) + ["disclosure_propensity"]
    n = len(patient_ids)
    if design == "stress":
        cols = {k: _stratified(n, _stream(seed, k)) for k in keys}
        note = "assumed: stratified stress design (low/medium/high balanced, independent per attribute); not survey-grounded"
    elif design == "prior":
        cols = {k: [round(_stream(seed, f"{k}:{pid}").betavariate(2, 2), 2) for pid in patient_ids] for k in keys}
        note = "assumed: independent Beta(2,2) prior draw; not survey-grounded"
    else:
        raise ValueError(design)
    conv = [{k: cols[k][i] for k in CONVERSATIONAL_KEYS} for i in range(n)]
    sources = [{k: note for k in CONVERSATIONAL_KEYS} for _ in range(n)]
    disclosure = [{"value": cols["disclosure_propensity"][i], "source": note} for i in range(n)]
    return conv, sources, disclosure


def sidecar_path(output: str | Path) -> Path:
    out = Path(output)
    return out.with_name(out.stem + ".conversational.json")


def build_records(patient_ids: list[str], conv: list[dict], sources: list[dict], seed: int) -> list[dict]:
    return [
        ConversationalRecord(patient_id=pid, conversational=ConversationalProfile(**c), sources=s, seed=seed).model_dump(mode="json")
        for pid, c, s in zip(patient_ids, conv, sources)
    ]


def write_sidecar(records: list[dict], output: str | Path) -> Path:
    path = sidecar_path(output)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(records, indent=2, sort_keys=True) + "\n")
    tmp.replace(path)
    return path


def load_sidecar(patients_path: str | Path) -> dict[str, dict]:
    """{patient_id: conversational dict}; empty if no sidecar exists. Validates records."""
    path = sidecar_path(patients_path)
    if not path.exists():
        return {}
    data = json.loads(path.read_text())
    return {r["patient_id"]: ConversationalRecord.model_validate(r).conversational.model_dump() for r in data}

"""Single import point for the shared contract.

Prefers Person 3's `shared.models`; falls back to the temporary mirror in
`population._contract` only if the `shared` package does not exist at all.
A broken shared/models.py raises instead of silently falling back.
`CONTRACT_SOURCE` says which is in use.
"""
from __future__ import annotations

TRAIT_KEYS = (
    "health_literacy_proxy",
    "medical_trust",
    "anxiety",
    "information_seeking",
    "self_efficacy",
    "digital_engagement",
    "disclosure_propensity",
)

try:  # pragma: no cover - depends on teammate's commit
    from shared.models import PatientProfile  # type: ignore

    CONTRACT_SOURCE = "shared.models"
except ModuleNotFoundError as exc:
    if exc.name not in ("shared", "shared.models"):
        raise
    from population._contract import PatientProfile

    CONTRACT_SOURCE = "population._contract (temporary mirror)"

__all__ = ["PatientProfile", "TRAIT_KEYS", "CONTRACT_SOURCE", "validate_profiles"]


def validate_profiles(records: list[dict]) -> list[dict]:
    """Validate against the contract plus factory invariants; return JSON-ready dicts."""
    out = []
    for r in records:
        missing = [k for k in TRAIT_KEYS if k not in r["provenance"]["trait_sources"]]
        if missing:
            raise ValueError(f"{r['patient_id']}: trait_sources missing keys {missing}")
        out.append(PatientProfile.model_validate(r).model_dump(mode="json"))
    ids = [r["patient_id"] for r in out]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate patient_id values in generated population")
    return out

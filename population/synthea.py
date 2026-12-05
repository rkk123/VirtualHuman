"""Clinical profile sources: authored synthetic fallback and optional Synthea FHIR ingestion.

Both return plain dicts shaped like `ClinicalProfile` (see shared contract) plus
nothing else: no source person IDs, names or addresses are ever emitted.

Medication entries use real, commonly prescribed drug NAMES chosen to fit each
synthetic condition template (demo realism). Instructions are always "per
discharge paperwork": this module never produces doses, schedules, regimen or
treatment advice, and the pairing is illustrative, not a recommendation.
"""
from __future__ import annotations

import json
import random
import re
from datetime import date
from pathlib import Path
from typing import Any

SCENARIO_ID = "followup_barriers"
GENERIC_MED_INSTRUCTIONS = "per discharge paperwork"

# ---------------------------------------------------------------------------
# Authored fallback (clinical_source = "authored_fixture")
# ---------------------------------------------------------------------------
# Each template is a clinically plausible, fully synthetic post-discharge
# situation. Every template carries a patient-perceivable logistics barrier for
# the followup_barriers scenario. Age is drawn from the band with a seeded RNG.
AUTHORED_TEMPLATES: list[dict[str, Any]] = [
    {
        "template_id": "dm_htn_transport",
        "age_band": (58, 74),
        "conditions": ["type 2 diabetes", "hypertension"],
        "medications": ["metformin", "lisinopril"],
        "discharge_summary": "Discharged after a short stay for high blood sugar; primary care follow-up within 7 days planned.",
        "symptoms": ["fatigue"],
        "barriers": ["transportation"],
    },
    {
        "template_id": "hf_scheduling",
        "age_band": (62, 82),
        "conditions": ["heart failure", "hypertension"],
        "medications": ["furosemide", "carvedilol"],
        "discharge_summary": "Discharged after treatment for fluid buildup; cardiology follow-up within 7 days planned.",
        "symptoms": ["shortness of breath on exertion", "ankle swelling"],
        "barriers": ["work schedule conflicts with clinic hours"],
    },
    {
        "template_id": "copd_caregiver",
        "age_band": (55, 78),
        "conditions": ["COPD"],
        "medications": ["albuterol inhaler", "tiotropium inhaler"],
        "discharge_summary": "Discharged after a breathing flare-up; follow-up visit and new inhaler review planned.",
        "symptoms": ["cough", "tiredness"],
        "barriers": ["caregiving duties for a family member"],
    },
    {
        "template_id": "pneumonia_cost",
        "age_band": (45, 70),
        "conditions": ["pneumonia (recovering)", "type 2 diabetes"],
        "medications": ["amoxicillin-clavulanate", "metformin"],
        "discharge_summary": "Discharged after treatment for pneumonia; follow-up visit in 1-2 weeks planned.",
        "symptoms": ["lingering cough", "low energy"],
        "barriers": ["worried about out-of-pocket cost of the visit"],
    },
    {
        "template_id": "cabg_transport",
        "age_band": (60, 80),
        "conditions": ["coronary artery disease", "hyperlipidemia"],
        "medications": ["aspirin", "atorvastatin", "metoprolol"],
        "discharge_summary": "Discharged after a heart procedure; cardiology and cardiac rehab follow-up planned.",
        "symptoms": ["chest wall soreness", "fatigue"],
        "barriers": ["transportation", "cannot drive for several weeks"],
    },
    {
        "template_id": "ckd_phone_access",
        "age_band": (50, 76),
        "conditions": ["chronic kidney disease", "hypertension"],
        "medications": ["amlodipine", "losartan"],
        "discharge_summary": "Discharged after an admission for kidney function changes; lab work and follow-up planned.",
        "symptoms": ["swelling", "poor appetite"],
        "barriers": ["unreliable phone service makes scheduling hard"],
    },
    {
        "template_id": "hip_fx_mobility",
        "age_band": (68, 90),
        "conditions": ["hip fracture (repaired)", "osteoporosis"],
        "medications": ["acetaminophen", "alendronate"],
        "discharge_summary": "Discharged home after hip repair; orthopedic follow-up and home therapy planned.",
        "symptoms": ["hip pain", "limited walking"],
        "barriers": ["difficulty getting out of the house"],
    },
    {
        "template_id": "afib_language",
        "age_band": (55, 80),
        "conditions": ["atrial fibrillation"],
        "medications": ["apixaban", "metoprolol"],
        "discharge_summary": "Discharged after treatment for an irregular heartbeat; follow-up visit and lab check planned.",
        "symptoms": ["occasional palpitations"],
        "barriers": ["confused by the discharge paperwork"],
    },
]


def authored_clinical_profiles(count: int, rng: random.Random, pair_templates: bool = False) -> list[dict]:
    """Return `count` authored clinical profiles.

    pair_templates=True assigns the same template (and age) to consecutive pairs
    of patients, so the demo can show one clinical situation with two different
    behavioral profiles.
    """
    ages = {t["template_id"]: rng.randint(*t["age_band"]) for t in AUTHORED_TEMPLATES}
    order = list(range(len(AUTHORED_TEMPLATES)))
    if not pair_templates:
        rng.shuffle(order)
    out = []
    for i in range(count):
        slot = (i // 2) if pair_templates else i
        t = AUTHORED_TEMPLATES[order[slot % len(order)]]
        out.append(
            {
                "age_years": ages[t["template_id"]],
                "conditions": list(t["conditions"]),
                "medications": [{"name": m, "instructions": GENERIC_MED_INSTRUCTIONS} for m in t["medications"]],
                "discharge_summary": t["discharge_summary"],
                "symptoms": list(t["symptoms"]),
                "barriers": list(t["barriers"]),
                "scenario_id": SCENARIO_ID,
            }
        )
    return out


# ---------------------------------------------------------------------------
# Synthea FHIR ingestion (clinical_source = "synthea") — optional P1
# ---------------------------------------------------------------------------
_SNOMED_SUFFIX = re.compile(r"\s*\((disorder|finding|situation|procedure|morphologic abnormality)\)\s*$", re.I)
# Synthea emits many social/administrative "findings"; they are not clinical conditions.
_NON_CLINICAL = re.compile(
    r"employment|education|housing|stress|social|criminal|refugee|unemployed|"
    r"received higher|limited social|lack of access|medication review due|"
    r"not in labor force|part-time|full-time|reports of violence|risk activity",
    re.I,
)
# Synthea has no notion of logistics barriers; these are authored scenario elements.
_SCENARIO_BARRIERS = [t["barriers"] for t in AUTHORED_TEMPLATES]


def _concept_text(concept: dict | None) -> str | None:
    if not concept:
        return None
    text = concept.get("text")
    if not text:
        codings = concept.get("coding") or []
        text = next((c.get("display") for c in codings if c.get("display")), None)
    return _SNOMED_SUFFIX.sub("", text).strip() if text else None


def _is_active(resource: dict) -> bool:
    status = resource.get("clinicalStatus")
    if isinstance(status, dict):
        codes = {c.get("code") for c in status.get("coding", [])}
        return "active" in codes or not codes
    return True


def _parse_date(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def parse_fhir_bundle(bundle: dict) -> dict | None:
    """Turn one Synthea patient bundle into a ClinicalProfile-shaped dict (without barriers).

    Returns None if the bundle lacks a usable adult patient. Age is computed
    against the latest encounter date in the bundle (deterministic, no wall clock).
    """
    resources: dict[str, list[dict]] = {}
    for entry in bundle.get("entry", []):
        res = entry.get("resource") or {}
        resources.setdefault(res.get("resourceType", ""), []).append(res)

    patients = resources.get("Patient", [])
    if not patients:
        return None
    birth = _parse_date(patients[0].get("birthDate"))

    encounters = resources.get("Encounter", [])
    enc_dates = [d for d in (_parse_date((e.get("period") or {}).get("start")) for e in encounters) if d]
    ref_date = max(enc_dates) if enc_dates else None
    if not birth or not ref_date:
        return None
    age = ref_date.year - birth.year - ((ref_date.month, ref_date.day) < (birth.month, birth.day))
    if not 18 <= age <= 110:
        return None

    conditions: list[str] = []
    for c in resources.get("Condition", []):
        name = _concept_text(c.get("code"))
        if name and _is_active(c) and not _NON_CLINICAL.search(name) and name not in conditions:
            conditions.append(name)

    meds: list[dict] = []
    for m in resources.get("MedicationRequest", []):
        if m.get("status") not in (None, "active"):
            continue
        name = _concept_text(m.get("medicationCodeableConcept"))
        if name and name not in [x["name"] for x in meds]:
            # Never carry Synthea dosage text through: generic instructions only.
            meds.append({"name": name, "instructions": GENERIC_MED_INSTRUCTIONS})

    inpatient = [
        e for e in encounters if ((e.get("class") or {}).get("code") or "").upper() in {"IMP", "ACUTE", "EMER"}
    ]
    if inpatient:
        latest = max(inpatient, key=lambda e: (e.get("period") or {}).get("start", ""))
        reason = None
        for rc in latest.get("reasonCode") or []:
            reason = _concept_text(rc)
            if reason:
                break
        summary = f"Recently discharged after a hospital stay{f' related to {reason}' if reason else ''}; follow-up planned."
    else:
        summary = "Recent hospital or clinic encounter; follow-up planned."

    return {
        "age_years": age,
        "conditions": conditions[:6],
        "medications": meds[:6],
        "discharge_summary": summary,
        "symptoms": [],  # Synthea Observations are lab/vital values, not patient-reported symptoms.
        "barriers": [],
        "scenario_id": SCENARIO_ID,
    }


def load_synthea_dir(directory: str | Path) -> list[dict]:
    """Parse every *.json FHIR bundle in `directory` (sorted for determinism)."""
    directory = Path(directory)
    if not directory.is_dir():
        raise FileNotFoundError(f"Synthea directory not found: {directory}")
    out = []
    for path in sorted(directory.glob("*.json")):
        try:
            bundle = json.loads(path.read_text())
        except (OSError, json.JSONDecodeError):
            continue
        if bundle.get("resourceType") != "Bundle":
            continue
        parsed = parse_fhir_bundle(bundle)
        if parsed and parsed["conditions"]:
            out.append(parsed)
    if not out:
        raise ValueError(f"No usable adult Synthea patient bundles in {directory}")
    return out


def synthea_clinical_profiles(directory: str | Path, count: int, rng: random.Random) -> list[dict]:
    """Sample `count` Synthea-derived profiles and attach an authored scenario barrier to each."""
    pool = load_synthea_dir(directory)
    picks = rng.sample(pool, count) if count <= len(pool) else [rng.choice(pool) for _ in range(count)]
    out = []
    for p in picks:
        p = json.loads(json.dumps(p))  # deep copy
        p["barriers"] = list(rng.choice(_SCENARIO_BARRIERS))
        out.append(p)
    return out

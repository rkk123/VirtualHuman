"""TEMPORARY mirror of the frozen v0.1 shared contract (00_SHARED_ARCHITECTURE.md).

`shared/models.py` is owned by Person 3 and did not exist when this workstream
started. `population.contract` imports from `shared.models` when it is present
and only falls back to this file otherwise. Delete this file once
shared/models.py lands; do not extend it independently of the shared schema.
"""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

Score = Optional[float]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Medication(_Strict):
    name: str
    instructions: str


class ClinicalProfile(_Strict):
    age_years: int = Field(ge=18, le=110)
    conditions: list[str]
    medications: list[Medication]
    discharge_summary: str
    symptoms: list[str]
    barriers: list[str]
    scenario_id: str


class BehavioralProfile(_Strict):
    health_literacy_proxy: Score = Field(default=None, ge=0, le=1)
    medical_trust: Score = Field(default=None, ge=0, le=1)
    anxiety: Score = Field(default=None, ge=0, le=1)
    information_seeking: Score = Field(default=None, ge=0, le=1)
    self_efficacy: Score = Field(default=None, ge=0, le=1)
    digital_engagement: Score = Field(default=None, ge=0, le=1)
    disclosure_propensity: Score = Field(default=None, ge=0, le=1)


class PatientKnowledge(_Strict):
    known_facts: list[str]
    uncertain_facts: list[str]
    beliefs: list[str]
    private_facts: list[str]
    goal: str


class Provenance(_Strict):
    clinical_source: Literal["authored_fixture", "synthea"]
    behavior_source: Literal["authored_fixture", "hints_mixed"]
    survey_cycle: Optional[str] = None
    population_mode: Literal["fixture", "representative", "stress"]
    trait_sources: dict[str, str]
    seed: int


class PatientProfile(_Strict):
    patient_id: str
    display_name: str
    clinical: ClinicalProfile
    behavior: BehavioralProfile
    knowledge: PatientKnowledge
    provenance: Provenance

    # trait_sources coverage is checked in population.contract.validate_profiles

"""Load patient profiles (generated population + labelled synthetic fixtures).

Profiles are validated with the population package's contract. Loading is cached
by file modification time, so a regenerated patients.json is picked up without
a restart. Profiles handed to sessions are deep copies; nothing here mutates files.
"""
from __future__ import annotations

import copy
import json
import threading
from pathlib import Path
from typing import Optional

from population.contract import validate_profiles
from population.conversational import load_sidecar

from patient_simulator.config import FIXTURE_PATH, get_config, resolve


class UnknownPatientError(KeyError):
    pass


_lock = threading.Lock()
_cache: dict = {"key": None, "patients": {}}


def _mtime(p: Path) -> float:
    return p.stat().st_mtime if p.exists() else -1.0


def _load(patients_path: Path, include_fixtures: bool) -> dict[str, dict]:
    out: dict[str, dict] = {}
    if patients_path.exists():
        profiles = validate_profiles(json.loads(patients_path.read_text()))
        side = load_sidecar(patients_path)
        for p in profiles:
            out[p["patient_id"]] = {"profile": p, "conversational": side.get(p["patient_id"]), "source": str(patients_path)}
    if include_fixtures:
        data = json.loads(FIXTURE_PATH.read_text())
        fixture_profiles = validate_profiles([r["profile"] for r in data["patients"]])
        for prof, rec in zip(fixture_profiles, data["patients"]):
            pid = prof["patient_id"]
            if pid in out:
                raise ValueError(f"duplicate patient_id across population and fixtures: {pid}")
            out[pid] = {"profile": prof, "conversational": rec.get("conversational"),
                        "source": "patient_simulator/fixtures/synthetic_diabetes.json (SYNTHETIC AUTHORED)"}
    # Patients built in Studio (data/studio/patients.json); a clash with an existing id is an error, as above.
    from patient_simulator.custom import custom_path, load_records
    recs = load_records()
    for prof, rec in zip(validate_profiles([r["profile"] for r in recs]) if recs else [], recs):
        if prof["patient_id"] in out:
            raise ValueError(f"duplicate patient_id from Studio patients: {prof['patient_id']}")
        out[prof["patient_id"]] = {"profile": prof, "conversational": rec.get("conversational"),
                                   "source": f"{custom_path().name} (SYNTHETIC, built in Studio)"}
    if not out:
        raise FileNotFoundError(f"no patients found: {patients_path} missing and fixtures disabled")
    return out


def all_patients(patients_path: Optional[Path] = None, include_fixtures: Optional[bool] = None) -> dict[str, dict]:
    cfg = get_config()
    path = resolve(patients_path or cfg.patients_path)
    inc = cfg.include_fixtures if include_fixtures is None else include_fixtures
    from patient_simulator.custom import custom_path
    key = (str(path), _mtime(path), inc, _mtime(FIXTURE_PATH), str(custom_path()), _mtime(custom_path()))
    with _lock:
        if _cache["key"] != key:
            _cache["patients"] = _load(path, inc)
            _cache["key"] = key
        return _cache["patients"]


def get_patient(patient_id: str, patients_path: Optional[Path] = None, include_fixtures: Optional[bool] = None) -> dict:
    """Return a deep copy {profile, conversational, source}; raise UnknownPatientError."""
    pats = all_patients(patients_path, include_fixtures)
    if patient_id not in pats:
        raise UnknownPatientError(
            f"unknown patient_id {patient_id!r}; known ids include {sorted(pats)[:5]}… (see list_patients())")
    return copy.deepcopy(pats[patient_id])

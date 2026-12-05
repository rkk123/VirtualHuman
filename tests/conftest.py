"""Shared test setup."""
import pytest


@pytest.fixture(autouse=True)
def _no_local_studio_patients(tmp_path, monkeypatch):
    """Tests never read the patients saved in this machine's Studio (data/studio/patients.json)."""
    monkeypatch.setenv("PATIENT_SIM_CUSTOM", str(tmp_path / "studio_patients.json"))

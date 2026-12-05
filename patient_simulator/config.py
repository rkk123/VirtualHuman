"""Simulator configuration (module-level, set once at startup).

Environment variables (read when the module is first imported or on `configure(reload_env=True)`):
  PATIENT_SIM_MODE          mock (default) | llm
  PATIENT_SIM_PATIENTS      path to patients JSON (default data/generated/patients.json)
  PATIENT_SIM_LLM_MODEL     model id for llm mode (default claude-opus-5-5)
  PATIENT_SIM_MAX_TURNS     patient replies before the session ends (default 12)
No API key is read or stored here; the Anthropic SDK resolves credentials itself in llm mode.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Optional

PROJECT_ROOT = Path(__file__).resolve().parent.parent
FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "synthetic_diabetes.json"


@dataclass(frozen=True)
class SimulatorConfig:
    patients_path: Path = PROJECT_ROOT / "data" / "generated" / "patients.json"
    include_fixtures: bool = True            # add the labelled synthetic diabetes fixtures
    generation_mode: str = "mock"            # mock | llm
    llm_model: str = "claude-opus-5-5"
    llm_effort: str = "low"                  # output_config.effort for patient replies (configurable, not tuned)
    generation_style: str = "intent"         # llm mode: "intent" (write from a turn plan) | "reword" (legacy)
    llm_timeout_s: float = 30.0
    max_turns: int = 12                      # patient replies before the session ends
    policy_temperature: float = 1.0
    auto_reveal_after: int = 2               # agent messages after a complication fact before auto-reveal
    use_backstory: bool = True               # give the LLM realizer the patient's saved backstory (llm mode only)
    tuning: dict = field(default_factory=dict)  # overrides for patient_simulator.tuning.DEFAULT_TUNING (all patients)
    llm_client: Any = field(default=None, compare=False, repr=False)  # injectable (tests); else SDK client


def _from_env(base: SimulatorConfig) -> SimulatorConfig:
    kw: dict[str, Any] = {}
    if os.environ.get("PATIENT_SIM_MODE"):
        kw["generation_mode"] = os.environ["PATIENT_SIM_MODE"].strip().lower()
    if os.environ.get("PATIENT_SIM_PATIENTS"):
        kw["patients_path"] = Path(os.environ["PATIENT_SIM_PATIENTS"])
    if os.environ.get("PATIENT_SIM_LLM_MODEL"):
        kw["llm_model"] = os.environ["PATIENT_SIM_LLM_MODEL"]
    if os.environ.get("PATIENT_SIM_LLM_EFFORT"):
        kw["llm_effort"] = os.environ["PATIENT_SIM_LLM_EFFORT"].strip().lower()
    if os.environ.get("PATIENT_SIM_STYLE"):
        kw["generation_style"] = os.environ["PATIENT_SIM_STYLE"].strip().lower()
    if os.environ.get("PATIENT_SIM_BACKSTORY"):
        kw["use_backstory"] = os.environ["PATIENT_SIM_BACKSTORY"].strip().lower() not in ("0", "false", "no", "off")
    if os.environ.get("PATIENT_SIM_MAX_TURNS"):
        kw["max_turns"] = int(os.environ["PATIENT_SIM_MAX_TURNS"])
    return replace(base, **kw)


_CONFIG = _from_env(SimulatorConfig())


def get_config() -> SimulatorConfig:
    return _CONFIG


def configure(reload_env: bool = False, **overrides: Any) -> SimulatorConfig:
    """Update configuration, e.g. configure(generation_mode="llm", patients_path="...").

    Affects sessions started afterwards (each session snapshots the config at start).
    """
    global _CONFIG
    base = _from_env(SimulatorConfig()) if reload_env else _CONFIG
    if "patients_path" in overrides and overrides["patients_path"] is not None:
        overrides["patients_path"] = Path(overrides["patients_path"])
    cfg = replace(base, **overrides)
    if cfg.generation_style not in ("intent", "reword"):
        raise ValueError("generation_style must be 'intent' or 'reword'")
    if cfg.generation_mode not in ("mock", "llm"):
        raise ValueError("generation_mode must be 'mock' or 'llm'")
    from .tuning import resolve_tuning
    resolve_tuning(cfg.tuning)                # validate keys and ranges early
    if not 1 <= cfg.max_turns <= 50:
        raise ValueError("max_turns must be between 1 and 50")
    _CONFIG = cfg
    return cfg


def reset_config() -> SimulatorConfig:
    """Back to defaults plus environment (used by tests)."""
    global _CONFIG
    _CONFIG = _from_env(SimulatorConfig())
    return _CONFIG


def resolve(path: Optional[Path]) -> Path:
    p = Path(path) if path else get_config().patients_path
    return p if p.is_absolute() else PROJECT_ROOT / p

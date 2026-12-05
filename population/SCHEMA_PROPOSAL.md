# Proposal: optional conversational attributes (for Person 3, who owns `shared/models.py`)

**Status:** proposed, **not yet agreed**. The frozen v0.1 contract is unchanged.

## What exists today, without any schema change

- **`patients.json`** stays strictly v0.1. When `behavior.disclosure_propensity` is null (HINTS mode), it is now filled with a seeded, **assumed** value, and `provenance.trait_sources.disclosure_propensity` says so (it starts with "assumed").
- **Seven other attributes** live in a sidecar file next to the patients file: `<name>.conversational.json`, keyed by `patient_id`:
  ```json
  {"patient_id": "vp-str-s42-001", "schema_version": "conversational-v0.1-proposal", "seed": 42,
   "conversational": {"talkativeness": 0.12, "history_recall": 0.18, "topic_switching": 0.86, "patience": 0.95,
                      "directness": 0.06, "risk_tolerance": 0.9, "human_preference": 0.84},
   "sources": {"talkativeness": "assumed: stratified stress design ...; not survey-grounded", "...": "..."}}
  ```

## Proposed v0.2 change (additive and optional, so v0.1 files still validate)

```python
class ConversationalProfile(BaseModel):     # every field Optional[float] in [0, 1]
    talkativeness: float | None = None
    history_recall: float | None = None
    topic_switching: float | None = None
    patience: float | None = None
    directness: float | None = None
    risk_tolerance: float | None = None
    human_preference: float | None = None   # 1 = strongly prefers a human over an automated agent

class PatientProfile(BaseModel):
    ...
    conversational: ConversationalProfile | None = None
    # provenance.trait_sources would also cover these keys when present
```

## Rules either way

- These attributes are **assumed**, not taken from HINTS.
- Each is drawn independently from its own seeded stream. None is inferred from demographics, clinical data or the HINTS-derived traits.
- The UI must label them as assumed.
- **The target agent must never see them**, nor any other trait, as the 02 brief requires.

If Person 3 agrees, I'll move the sidecar contents into the profile and keep `load_sidecar` reading old files for one release.

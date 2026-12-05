# population/: virtual patient factory (Person 1)

## Generating patients

```bash
python -m population.generate --count 12 --seed 42 --mode stress --source fixture --output data/generated/patients.json
python -m population.generate --count 12 --seed 42 --mode representative --source hints \
    --hints-file data/raw/hints/hints6.dta [--weight-column <full-sample weight>] --output data/generated/patients.json
python -m pytest tests/test_population.py -q
```

The output is a JSON array of `PatientProfile` objects. Output is deterministic for the same arguments and seed, and IDs follow the pattern `vp-<mode>-s<seed>-NNN`.

Dependencies: `pydantic>=2` and `pandas`. `pyreadstat` is not required, because `pandas.read_stata` is enough.

## Files the API serves

`data/generated/patients.json` is the **HINTS 6 stress set**, as of 2026-12-04. To regenerate it:
`python -m population.generate --count 12 --seed 42 --mode stress --source hints --hints-file data/raw/hints/HINTS6_STATA_20250731/hints6_public.dta --output data/generated/patients.json`
The previous hand-authored set is kept in `data/generated/patients_authored.json`.

## Sources and what they mean

| Path | `behavior_source` | `clinical_source` | Meaning |
|---|---|---|---|
| `--source fixture --mode stress` | authored_fixture | authored_fixture | Eight hand-authored archetypes, **not survey-grounded**. Consecutive pairs share one clinical template and contrast in disclosure and trust. |
| `--source fixture --mode representative` | — | — | **Rejected.** Authored data is not representative. |
| `--source hints --mode representative` | hints_mixed | authored_fixture / synthea | Weighted joint draw from coarsened HINTS levels after small cells are suppressed. Not certified as representative once cells are suppressed. |
| `--source hints --mode stress [--unweighted]` | hints_mixed | ... | A greedy coverage design over the eligible observed cells: it maximizes new trait levels, then new level pairs, then contrast. Any level still uncovered is filled by a **constructed** combination, labelled as such. A deliberate stress design, not a population estimate. |
| `--synthea-dir DIR` | — | synthea | Parses Synthea FHIR bundles. Scenario barriers are authored, because Synthea has no logistics barriers. |

Clinical and behavioral records are drawn **independently**. The factory claims no correlation between datasets.

## HINTS notes

**Checked against the HINTS 6 public file on 2026-12-04** (`hints6_public.dta`, 6,252 rows), using the value labels stored in the file. Every scale direction and valid code range in `TRAIT_ITEMS` matches, and the weight column is `PERSON_FINWT0`, with 50 replicate weights. Rerun the check with:
`python -m population.inspect_hints data/raw/hints/HINTS6_STATA_20250731/hints6_public.dta`


- Recodes live in `hints.TRAIT_ITEMS`. Codes outside the valid range, including negative sentinels, become null. For `AccessOnlineRecord2`, code 5 ("not offered") becomes null, not zero.
- Each trait is grouped by answer categories (v2, see `hints.COARSEN_CUTS`). For trust and literacy: top answer = high, second = medium, bottom two = low. Anxiety: "Not at all" on both items = low, an average of 0.5 or more = high. Self-efficacy: Completely/Very confident = high, Somewhat = medium, A little/Not at all = low. Portal visits: 0 = low, 1–5 = medium, 6 or more = high. The emitted values are midpoints: 0.15, 0.5 and 0.85, or null. v1 used one ≤0.25 / ≥0.75 rule for every scale, which left almost no low-trust patients; see `hints_audit.md`.
- Joint cells with fewer than `--min-cell-n` respondents (default 10) are suppressed. The CLI prints the usable N, the retained N and weight share, the number of suppressed cells and per-trait missingness. It never prints rows.
- Weight: either `--weight-column` or exactly one column ending in `finwt0`, which must be positive and not a replicate weight. Otherwise the run fails. `--unweighted` is exploratory and works with stress mode only.
- `information_seeking` is null in HINTS mode, because the HINTS item is cancer-specific. `disclosure_propensity` is filled with a seeded **assumed** value, labelled in `trait_sources`. `--no-conversational` leaves it null.
- Only the selected columns and the weight are read from the `.dta`. Identifier columns are never loaded.

## Contract

`population/contract.py` imports `shared.models` (owned by Person 3) when it exists. Until then it falls back to the temporary mirror in `population/_contract.py`. Delete the mirror once `shared/models.py` lands.

## Conversational behavior (prototype)

- `python -m population.audit_hints <dta>`: a summary-only audit comparing trait distributions and correlations across the source data, the retained cells and generated populations. It writes `data/generated/hints_audit.md`.
- `conversational.py`: seven **assumed** conversational attributes stored in a sidecar `*.conversational.json` file, with disclosure filled as assumed. See `SCHEMA_PROPOSAL.md`.
- `behavior_policy.py`: a stochastic next-action policy with 16 actions. Its heuristic weights are **uncalibrated**, its eligibility rules are hard, and its model interface can be swapped out. See `POLICY_INTERFACE.md`.
- `python -m population.policy_demo`: picks three contrasting patients, presents each with five agent contexts and draws 100 samples per patient per context. It writes `data/generated/policy_demo.html`.

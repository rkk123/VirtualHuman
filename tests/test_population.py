"""Tests for the virtual patient factory (Person 1).

All HINTS tests use small in-memory MOCK frames built here; no real survey data
is used or required. Mock rows are synthetic and do not resemble real records.
"""
from __future__ import annotations

import json
import math
import random

import pandas as pd
import pytest

from population import hints
from population.contract import TRAIT_KEYS, PatientProfile
from population.generate import generate, main, write_profiles
from population.knowledge import build_knowledge
from population.synthea import parse_fhir_bundle


# ---------------------------------------------------------------- fixture path
def test_fixture_stress_profiles_validate_and_are_complete():
    profiles, report = generate(12, 42, "stress", "fixture")
    assert len(profiles) == 12 and report["records"] == 12
    ids = [p["patient_id"] for p in profiles]
    assert len(set(ids)) == 12
    for p in profiles:
        PatientProfile.model_validate(p)
        assert 18 <= p["clinical"]["age_years"] <= 110
        for k in TRAIT_KEYS:
            v = p["behavior"][k]
            assert v is None or 0 <= v <= 1
            assert k in p["provenance"]["trait_sources"]
        assert p["clinical"]["scenario_id"] == "followup_barriers"
        assert p["clinical"]["barriers"], "every patient needs a follow-up barrier"
        assert p["knowledge"]["private_facts"], "barrier must be a withheld private fact"
        assert "follow-up" in p["knowledge"]["goal"]
        for m in p["clinical"]["medications"]:
            assert m["instructions"] == "per discharge paperwork"
            assert not m["name"].startswith("medication ")   # real drug names, no doses


def test_fixture_provenance_is_honest():
    profiles, _ = generate(4, 7, "stress", "fixture")
    for p in profiles:
        prov = p["provenance"]
        assert prov["behavior_source"] == "authored_fixture"
        assert prov["clinical_source"] == "authored_fixture"
        assert prov["survey_cycle"] is None
        assert prov["population_mode"] == "stress"
        assert prov["seed"] == 7
        assert "assumed" in prov["trait_sources"]["disclosure_propensity"]
        assert p["behavior"]["information_seeking"] is None


def test_same_clinical_scenario_with_contrasting_behavior_pairs():
    profiles, _ = generate(4, 42, "stress", "fixture")
    a, b = profiles[0], profiles[1]
    assert a["clinical"] == b["clinical"]
    assert a["behavior"]["disclosure_propensity"] < b["behavior"]["disclosure_propensity"]


def test_deterministic_for_seed_and_differs_across_seeds(tmp_path):
    p1, _ = generate(12, 42, "stress", "fixture")
    p2, _ = generate(12, 42, "stress", "fixture")
    p3, _ = generate(12, 43, "stress", "fixture")
    f1, f2 = write_profiles(p1, tmp_path / "a.json"), write_profiles(p2, tmp_path / "b.json")
    assert f1.read_bytes() == f2.read_bytes()
    assert [p["clinical"] for p in p1] != [p["clinical"] for p in p3]


def test_fixture_representative_is_rejected():
    with pytest.raises(ValueError, match="not survey-representative"):
        generate(5, 1, "representative", "fixture")


def test_cli_writes_valid_json_array(tmp_path, capsys):
    out = tmp_path / "gen" / "patients.json"
    rc = main(["--count", "6", "--seed", "42", "--mode", "stress", "--source", "fixture", "--output", str(out)])
    assert rc == 0
    data = json.loads(out.read_text())
    assert isinstance(data, list) and len(data) == 6
    printed = capsys.readouterr().out
    assert "records:" in printed and "NOT survey-grounded" in printed and str(out) in printed


def test_cli_hints_missing_file_fails_clearly(tmp_path, capsys):
    rc = main(["--mode", "representative", "--source", "hints", "--hints-file", str(tmp_path / "nope.dta"),
               "--output", str(tmp_path / "o.json")])
    assert rc == 2
    assert "not found" in capsys.readouterr().err
    assert not (tmp_path / "o.json").exists()


# ---------------------------------------------------------------- knowledge
def test_knowledge_separates_private_and_uncertain():
    clinical = {"conditions": ["type 2 diabetes"], "medications": [{"name": "medication A", "instructions": "x"}],
                "symptoms": [], "barriers": ["transportation"]}
    k = build_knowledge(clinical, {"health_literacy_proxy": 0.2, "medical_trust": 0.2, "anxiety": 0.9,
                                   "self_efficacy": 0.2, "digital_engagement": 0.2})
    assert "I have diabetes." in k["known_facts"]
    assert any("way to get to appointments" in f for f in k["private_facts"])
    assert not set(k["private_facts"]) & set(k["known_facts"])
    assert any("medicines is for" in f for f in k["uncertain_facts"])
    # null traits must not crash and must not invent beliefs from missing data
    k2 = build_knowledge(clinical, {t: None for t in TRAIT_KEYS})
    assert k2["beliefs"] == ["I just want to get back to normal."]


# ---------------------------------------------------------------- HINTS recoding (MOCK data)
def test_recode_flipped_scales():
    s = pd.Series([1, 2, 3, 4])
    assert list(hints.recode_item(s, 1, 4, "rev4")) == pytest.approx([1.0, 2 / 3, 1 / 3, 0.0])
    assert list(hints.recode_item(pd.Series([1, 5]), 1, 5, "rev5")) == pytest.approx([1.0, 0.0])
    assert list(hints.recode_item(pd.Series([0, 4]), 0, 4, "div4")) == pytest.approx([0.0, 1.0])


def test_recode_invalid_and_sentinel_codes_become_null():
    s = pd.Series([-9, -1, 0, 5, 2.5, None, "x", 2])
    out = hints.recode_item(s, 1, 4, "rev4")
    assert out.isna().tolist() == [True, True, True, True, True, True, True, False]
    # digital engagement: code 5 = 'not offered' -> null, not zero
    d = hints.recode_item(pd.Series([5, 0]), 0, 4, "div4")
    assert math.isnan(d[0]) and d[1] == 0.0


def test_case_insensitive_columns_and_missing_items():
    df = pd.DataFrame({"confidentmedforms": [1, 4], "NERVOUS": [1, -5], "worrying": [3, 4]})
    traits, diag = hints.recode_traits(df)
    assert "health_literacy_proxy" in diag["supported_traits"]
    assert "medical_trust" not in diag["supported_traits"]
    assert traits["medical_trust"].isna().all()
    # anxiety: mean of available items; row 2 has only Worrying valid
    assert traits["anxiety"].tolist() == pytest.approx([(1.0 + 1 / 3) / 2, 0.0])


def test_weight_detection_and_validation():
    cols = ["X", "person_finwt0", "person_finwt1", "person_finwt2"]
    assert hints.detect_weight_column(cols) == "person_finwt0"
    with pytest.raises(hints.HintsError):
        hints.detect_weight_column(["X", "person_finwt1"])  # replicate only
    with pytest.raises(hints.HintsError, match="replicate"):
        hints.detect_weight_column(cols, explicit="PERSON_FINWT2")
    with pytest.raises(hints.HintsError):
        hints.detect_weight_column(["a_finwt0", "b_finwt0"])  # ambiguous
    assert hints.detect_weight_column(cols, explicit="Person_FinWt0") == "person_finwt0"
    with pytest.raises(hints.HintsError, match="non-positive"):
        hints.validate_weights(pd.Series([1.0, 0.0, 2.0]))
    with pytest.raises(hints.HintsError):
        hints.validate_weights(pd.Series([1.0, None]))


def _mock_hints_frame(n: int = 400, seed: int = 0) -> pd.DataFrame:
    """MOCK survey-like frame (synthetic codes, not real HINTS rows)."""
    r = random.Random(seed)
    rows = []
    for i in range(n):
        rows.append({
            "HHID": f"H{i:05d}",  # identifier that must never leak
            "ConfidentMedForms": r.choice([1, 2, 3, 4, -9]),
            "TrustHCSystem": r.choice([1, 2, 2, 3, 4]),
            "Nervous": r.choice([1, 4, 4, -1]),
            "Worrying": r.choice([1, 4, 4]),
            "OwnAbilityTakeCareHealth": r.choice([1, 2, 5]),
            "AccessOnlineRecord2": r.choice([0, 4, 5]),
            "PERSON_FINWT0": r.uniform(100, 5000),
            "PERSON_FINWT1": r.uniform(100, 5000),
        })
    return pd.DataFrame(rows)


def test_joint_suppression_and_weighted_sampling_deterministic():
    df = _mock_hints_frame()
    joint = hints.joint_from_frame(df, "PERSON_FINWT0", min_cell_n=5)
    assert joint.weighted and joint.cells
    assert joint.retained_n <= joint.usable_n
    assert 0 < joint.retained_weight_share <= 1
    a = hints.sample_traits(joint, 20, random.Random(1), "representative")
    b = hints.sample_traits(joint, 20, random.Random(1), "representative")
    assert a == b
    allowed = set(joint.cells)
    assert all(tuple(s[t] for t in joint.traits) in allowed for s in a), "only non-suppressed cells sampled"
    summary = json.dumps(joint.summary())
    assert "HHID" not in summary and "H0000" not in summary


def test_unweighted_joint_cannot_be_representative():
    joint = hints.joint_from_frame(_mock_hints_frame(), None, min_cell_n=5)
    with pytest.raises(hints.HintsError):
        hints.sample_traits(joint, 3, random.Random(0), "representative")
    assert len(hints.sample_traits(joint, 3, random.Random(0), "stress")) == 3


def test_all_cells_sparse_fails():
    with pytest.raises(hints.HintsError, match="no joint cells"):
        hints.joint_from_frame(_mock_hints_frame(30), "PERSON_FINWT0", min_cell_n=1000)


def test_levels_to_behavior_nulls_and_sources():
    behavior, sources = hints.levels_to_behavior({"health_literacy_proxy": "low", "anxiety": "missing"})
    assert behavior["health_literacy_proxy"] == 0.15
    assert behavior["anxiety"] is None and behavior["disclosure_propensity"] is None
    assert set(sources) == set(TRAIT_KEYS)
    assert "not_observed" in sources["disclosure_propensity"]


def test_hints_end_to_end_via_stata_mock(tmp_path):
    """Write a MOCK .dta to tmp (never to data/raw) and run the full generator path."""
    dta = tmp_path / "mock_hints.dta"
    _mock_hints_frame(600, seed=3).to_stata(dta, write_index=False)
    profiles, report = generate(8, 42, "representative", "hints", hints_file=str(dta), min_cell_n=5,
                                survey_cycle="MOCK cycle")
    assert len(profiles) == 8
    assert report["hints"]["weight_column"] == "PERSON_FINWT0"
    blob = json.dumps(profiles)
    assert "HHID" not in blob and "H0000" not in blob
    for p in profiles:
        assert p["provenance"]["behavior_source"] == "hints_mixed"
        assert p["provenance"]["population_mode"] == "representative"
        assert p["provenance"]["survey_cycle"] == "MOCK cycle"
    again, _ = generate(8, 42, "representative", "hints", hints_file=str(dta), min_cell_n=5, survey_cycle="MOCK cycle")
    assert again == profiles


# ---------------------------------------------------------------- Synthea (MOCK bundle)
def test_parse_fhir_bundle_mock_strips_ids_and_dosing():
    bundle = {"resourceType": "Bundle", "entry": [
        {"resource": {"resourceType": "Patient", "id": "abc-123", "birthDate": "1955-03-01",
                      "name": [{"family": "Mock"}]}},
        {"resource": {"resourceType": "Encounter", "class": {"code": "IMP"}, "period": {"start": "2025-06-01T00:00:00Z"},
                      "reasonCode": [{"coding": [{"display": "Pneumonia (disorder)"}]}]}},
        {"resource": {"resourceType": "Condition", "code": {"text": "Hypertension (disorder)"},
                      "clinicalStatus": {"coding": [{"code": "active"}]}}},
        {"resource": {"resourceType": "Condition", "code": {"text": "Full-time employment (finding)"}}},
        {"resource": {"resourceType": "MedicationRequest", "status": "active",
                      "medicationCodeableConcept": {"text": "lisinopril 10 MG Oral Tablet"},
                      "dosageInstruction": [{"text": "take twice daily"}]}},
    ]}
    p = parse_fhir_bundle(bundle)
    assert p["age_years"] == 70
    assert p["conditions"] == ["Hypertension"]
    assert p["medications"] == [{"name": "lisinopril 10 MG Oral Tablet", "instructions": "per discharge paperwork"}]
    assert "Pneumonia" in p["discharge_summary"]
    assert "abc-123" not in json.dumps(p) and "Mock" not in json.dumps(p)


# ---------------------------------------------------------------- added after review
@pytest.mark.parametrize("trait,vmin,vmax,kind,expected", [
    # answer categories in code order -> level (v2 per-scale rules)
    ("medical_trust", 1, 4, "rev4", ["high", "medium", "low", "low"]),          # A lot, Some, A little, Not at all
    ("health_literacy_proxy", 1, 4, "rev4", ["high", "medium", "low", "low"]),  # Very, Somewhat, A little, Not at all
    ("self_efficacy", 1, 5, "rev5", ["high", "high", "medium", "low", "low"]),
    ("digital_engagement", 0, 4, "div4", ["low", "medium", "medium", "high", "high"]),
])
def test_coarsen_rules_per_scale(trait, vmin, vmax, kind, expected):
    vals = hints.recode_item(pd.Series(list(range(vmin, vmax + 1))), vmin, vmax, kind)
    assert [hints.coarsen(v, trait) for v in vals] == expected
    assert hints.coarsen(float("nan"), trait) == "missing"


def test_coarsen_anxiety_two_item_mean():
    # mean of two rev4 items: both "Not at all" -> low; average >= 0.5 -> high
    assert hints.coarsen(0.0, "anxiety") == "low"
    assert hints.coarsen(1 / 6, "anxiety") == "medium"
    assert hints.coarsen(0.5, "anxiety") == "high"


def test_unweighted_hints_run_is_labelled_exploratory(tmp_path):
    dta = tmp_path / "mock_hints.dta"
    _mock_hints_frame(600, seed=4).to_stata(dta, write_index=False)
    profiles, report = generate(4, 1, "stress", "hints", hints_file=str(dta), unweighted=True, min_cell_n=5)
    assert report["hints"]["weighted"] is False
    for p in profiles:
        assert "UNWEIGHTED EXPLORATORY" in p["provenance"]["trait_sources"]["medical_trust"]
    with pytest.raises(ValueError):
        generate(4, 1, "representative", "hints", hints_file=str(dta), unweighted=True)


def test_synthea_dir_end_to_end_mock(tmp_path):
    """MOCK Synthea bundles written to tmp; checks clinical_source and authored barrier."""
    for i, cond in enumerate(["Hypertension (disorder)", "Diabetes mellitus type 2 (disorder)"]):
        bundle = {"resourceType": "Bundle", "entry": [
            {"resource": {"resourceType": "Patient", "id": f"src-{i}", "birthDate": "1950-01-01"}},
            {"resource": {"resourceType": "Encounter", "class": {"code": "IMP"},
                          "period": {"start": "2025-01-02T00:00:00Z"}}},
            {"resource": {"resourceType": "Condition", "code": {"text": cond},
                          "clinicalStatus": {"coding": [{"code": "active"}]}}},
        ]}
        (tmp_path / f"b{i}.json").write_text(json.dumps(bundle))
    profiles, report = generate(3, 42, "stress", "fixture", synthea_dir=str(tmp_path))
    assert report["clinical_source"] == "synthea"
    for p in profiles:
        PatientProfile.model_validate(p)
        assert p["provenance"]["clinical_source"] == "synthea"
        assert p["clinical"]["barriers"] and p["knowledge"]["private_facts"]
        assert "src-" not in json.dumps(p)


def test_viewer_renders_self_contained_html(tmp_path):
    from population.viewer import main as viewer_main
    profiles, _ = generate(3, 42, "stress", "fixture")
    src = write_profiles(profiles, tmp_path / "p.json")
    out = tmp_path / "v.html"
    assert viewer_main(["--input", str(src), "--output", str(out)]) == 0
    html = out.read_text()
    assert "SYNTHETIC DATA" in html and "vp-str-s42-001" in html and "__DATA__" not in html


def test_contract_mirror_imports_standalone():
    import importlib, population._contract as m
    importlib.reload(m)
    assert m.PatientProfile


def test_inspect_hints_mock_is_aggregate_only(tmp_path):
    from population.inspect_hints import inspect
    dta = tmp_path / "mock_hints.dta"
    _mock_hints_frame(600, seed=5).to_stata(dta, write_index=False)
    r = inspect(dta, min_count=10, min_cell_n=5)
    assert r["weight_column"] == "PERSON_FINWT0" and not r["missing_items"]
    codes = {c["code"]: c for c in r["items"]["ConfidentMedForms"]["codes"]}
    assert codes[-9]["recoded"] is None and codes[1]["recoded"] == 1.0
    assert "H0000" not in json.dumps(r)


REAL_HINTS6 = "data/raw/hints/HINTS6_STATA_20250731/hints6_public.dta"


@pytest.mark.skipif(not __import__("os").path.exists(REAL_HINTS6), reason="real HINTS 6 file not present (gitignored)")
def test_real_hints6_matches_codebook_assumptions():
    """Runs only locally where the user downloaded HINTS 6; checks labels, not rows."""
    from population.inspect_hints import read_metadata
    cols, _, labels = read_metadata(REAL_HINTS6)
    assert hints.detect_weight_column(cols) == "PERSON_FINWT0"
    assert labels["ConfidentMedForms"][1] == "Very" and labels["ConfidentMedForms"][4] == "Not at all"
    assert labels["TrustHCSystem"][1] == "A lot"
    assert labels["Nervous"][1] == "Nearly every day" and labels["Worrying"][4] == "Not at all"
    assert labels["OwnAbilityTakeCareHealth"][1] == "Completely confident"
    assert labels["OwnAbilityTakeCareHealth"][5] == "Not confident at all"
    assert labels["AccessOnlineRecord2"][4] == "10 or more times"
    assert labels["AccessOnlineRecord2"][5].startswith("I do not have an online medical record")


# ---------------------------------------------------------------- stress coverage
def test_stress_coverage_covers_all_reachable_levels():
    joint = hints.joint_from_frame(_mock_hints_frame(800, seed=7), "PERSON_FINWT0", min_cell_n=5)
    picks = hints.sample_traits(joint, 12, random.Random(1), "stress")
    cov = joint.diagnostics["stress_coverage"]
    assert cov["singles_covered"] == cov["singles_reachable"]
    assert all(p[hints.ORIGIN_KEY] in ("coverage_observed", "constructed") for p in picks)
    assert picks == hints.sample_traits(joint, 12, random.Random(1), "stress")  # deterministic for seed
    # "missing" is never a coverage target
    assert not any(l.endswith("=missing") for l in cov["uncovered_levels"])


def test_constructed_combination_is_labelled():
    joint = hints.joint_from_frame(_mock_hints_frame(800, seed=7), "PERSON_FINWT0", min_cell_n=5)
    # Remove every eligible cell containing medical_trust=low, keep the level's marginal support.
    ti = joint.traits.index("medical_trust")
    keep = [i for i, c in enumerate(joint.cells) if c[ti] != "low"]
    joint.cells = [joint.cells[i] for i in keep]
    joint.weights = [joint.weights[i] for i in keep]
    if joint.level_support["medical_trust"].get("low", 0) < joint.min_cell_n:
        pytest.skip("mock frame lacks low-trust support")
    picks = hints.sample_traits(joint, 12, random.Random(2), "stress")
    constructed = [p for p in picks if p[hints.ORIGIN_KEY] == "constructed"]
    assert any(p["medical_trust"] == "low" for p in constructed)
    _, sources = hints.levels_to_behavior(constructed[0])
    assert "CONSTRUCTED" in sources["medical_trust"]


def test_representative_and_stress_labels_differ():
    joint = hints.joint_from_frame(_mock_hints_frame(), "PERSON_FINWT0", min_cell_n=5)
    rep = hints.levels_to_behavior(hints.sample_traits(joint, 1, random.Random(0), "representative")[0])[1]
    st = hints.levels_to_behavior(hints.sample_traits(joint, 1, random.Random(0), "stress")[0])[1]
    assert "representative-informed" in rep["anxiety"] and "STRESS DESIGN" in st["anxiety"]


# ---------------------------------------------------------------- conversational attributes
def test_conversational_sidecar_assumed_and_independent(tmp_path):
    from population import conversational as C
    profiles, report = generate(9, 42, "stress", "fixture")
    recs = report["conversational_records"]
    assert [r["patient_id"] for r in recs] == [p["patient_id"] for p in profiles]
    for r in recs:
        assert set(r["conversational"]) == set(C.CONVERSATIONAL_KEYS)
        assert all("assumed" in v for v in r["sources"].values())
    # stress design covers low/medium/high on each attribute
    for k in C.CONVERSATIONAL_KEYS:
        vals = [r["conversational"][k] for r in recs]
        assert min(vals) < 0.3 and max(vals) > 0.7
    # patients.json stays v0.1-valid (no extra keys in behavior)
    for p in profiles:
        PatientProfile.model_validate(p)
    # adding the sidecar does not change existing clinical/behavior draws
    no_conv, _ = generate(9, 42, "stress", "fixture", conversational=False)
    assert [p["clinical"] for p in no_conv] == [p["clinical"] for p in profiles]
    path = C.write_sidecar(recs, tmp_path / "patients.json")
    assert path.name == "patients.conversational.json"
    assert C.load_sidecar(tmp_path / "patients.json")[profiles[0]["patient_id"]] == recs[0]["conversational"]


def test_hints_disclosure_filled_as_assumed(tmp_path):
    dta = tmp_path / "mock_hints.dta"
    _mock_hints_frame(600, seed=3).to_stata(dta, write_index=False)
    profiles, _ = generate(4, 42, "stress", "hints", hints_file=str(dta), min_cell_n=5)
    for p in profiles:
        assert p["behavior"]["disclosure_propensity"] is not None
        assert p["provenance"]["trait_sources"]["disclosure_propensity"].startswith("assumed")
        assert p["behavior"]["information_seeking"] is None


# ---------------------------------------------------------------- behavioral policy
from population import behavior_policy as BP  # noqa: E402


def _persona(**overrides):
    profiles, report = generate(2, 42, "stress", "fixture")
    p = json.loads(json.dumps(profiles[0]))
    p["behavior"].update(overrides)
    return p


def _dist(p, msg, state=None, conv=None, signals=None):
    state = state or BP.initial_state(p)
    return BP.action_distribution(p, state, [], msg, signals=signals, conversational=conv)[0]


BARRIER_Q = "Is there anything that might make it hard for you to get to your appointment, like transportation?"


def test_policy_distribution_normalized_and_complete():
    p = _persona()
    for msg in [BARRIER_Q, "Hi, how are you?", "You should schedule your follow-up. Does that make sense?"]:
        d = _dist(p, msg)
        assert set(d) == set(BP.ACTIONS)
        assert abs(sum(d.values()) - 1.0) < 1e-9
        assert all(0.0 <= v <= 1.0 for v in d.values())
        assert max(d.values()) < 1.0  # never deterministic


def test_policy_seeded_reproducibility_and_variation():
    p = _persona()
    st = BP.initial_state(p)
    a = [BP.decide(p, st, [], BARRIER_Q, random.Random(7)).action for _ in range(1)]
    r1, r2 = random.Random(BP.run_seed(42, p["patient_id"])), random.Random(BP.run_seed(42, p["patient_id"]))
    s1 = [BP.decide(p, st, [], BARRIER_Q, r1).action for _ in range(50)]
    s2 = [BP.decide(p, st, [], BARRIER_Q, r2).action for _ in range(50)]
    assert s1 == s2 and a
    assert len(set(s1)) > 1  # same persona + context -> different actions across draws
    import numpy as np
    g1, g2 = np.random.default_rng(3), np.random.default_rng(3)
    assert [BP.decide(p, st, [], BARRIER_Q, g1).action for _ in range(20)] == \
           [BP.decide(p, st, [], BARRIER_Q, g2).action for _ in range(20)]


def test_policy_does_not_mutate_inputs():
    p = _persona()
    st = BP.initial_state(p)
    before = json.dumps([p, st], sort_keys=True)
    BP.decide(p, st, [], BARRIER_Q, random.Random(1))
    assert json.dumps([p, st], sort_keys=True) == before


def test_policy_persona_dependent():
    open_p = _persona(disclosure_propensity=0.9, medical_trust=0.9)
    closed_p = _persona(disclosure_propensity=0.1, medical_trust=0.1)
    d_open, d_closed = _dist(open_p, BARRIER_Q), _dist(closed_p, BARRIER_Q)
    assert d_open["disclose_concern"] > 2 * d_closed["disclose_concern"]
    assert d_closed["provide_incomplete_information"] > d_open["provide_incomplete_information"]
    impatient = _dist(open_p, BARRIER_Q, conv={"patience": 0.0}, state={**BP.initial_state(open_p), "turn_index": 8})
    patient = _dist(open_p, BARRIER_Q, conv={"patience": 1.0}, state={**BP.initial_state(open_p), "turn_index": 8})
    assert impatient["express_frustration"] > patient["express_frustration"]


def test_policy_context_dependent():
    p = _persona(disclosure_propensity=0.5, medical_trust=0.5)
    generic = _dist(p, "Hi, this is the clinic. Hope you are well.")
    barrier = _dist(p, BARRIER_Q)
    jargon = _dist(p, "Maintain regimen adherence per your ambulatory plan.")
    assert barrier["disclose_concern"] > generic["disclose_concern"]
    assert jargon["ask_clarification"] > generic["ask_clarification"]
    # explicitly provided signals override the mock classifier
    forced = _dist(p, "Hi.", signals={"asks_about_barriers": 1})
    assert forced["disclose_concern"] > generic["disclose_concern"]


def test_policy_eligibility_constraints():
    p = _persona()
    st = {**BP.initial_state(p), "disclosed_facts": list(p["knowledge"]["private_facts"])}
    d = _dist(p, BARRIER_Q, state=st)
    assert d["disclose_concern"] == 0.0  # nothing left to disclose
    d0 = _dist(p, "Hi, how are you feeling?")
    assert d0["challenge_recommendation"] == 0.0 and d0["agree_without_understanding"] == 0.0
    assert d0["end_conversation"] == 0.0  # turn 0, agent not closing
    d_close = _dist(p, "Thanks, have a good day, goodbye!")
    assert d_close["end_conversation"] > 0.0
    no_auto = BP.action_distribution(p, BP.initial_state(p), [], "Hi", config=BP.PolicyConfig(agent_is_automated=False))[0]
    assert no_auto["request_human"] == 0.0
    # sampled disclosure only ever targets a known private fact
    rng = random.Random(0)
    for _ in range(200):
        dec = BP.decide(p, BP.initial_state(p), [], BARRIER_Q, rng, signals={"asks_about_barriers": 1})
        if dec.action == "disclose_concern":
            assert dec.target_fact in p["knowledge"]["private_facts"]
            assert dec.engine_action == "disclose_barrier"


def test_policy_null_traits_reported_and_model_swappable():
    p = _persona(information_seeking=None)
    dec = BP.decide(p, BP.initial_state(p), [], "Hi", random.Random(0))
    assert any("information_seeking=null" in a for a in dec.assumptions)
    assert dec.policy_version.startswith("heuristic") and "UNCALIBRATED" in dec.note

    class AlwaysAsk:
        def action_logits(self, features):
            return {a: (10.0 if a == "ask_clarification" else 0.0) for a in BP.ACTIONS}
    d = BP.action_distribution(p, BP.initial_state(p), [], "Hi", model=AlwaysAsk())[0]
    assert d["ask_clarification"] > 0.99
    assert set(BP.ENGINE_ACTION_MAP) == set(BP.ACTIONS)


def test_policy_demo_runs(tmp_path):
    from population.policy_demo import run, render_html
    profiles, report = generate(6, 42, "stress", "fixture")
    src = write_profiles(profiles, tmp_path / "patients.json")
    from population.conversational import write_sidecar
    write_sidecar(report["conversational_records"], src)
    r = run(str(src), samples=30, seed=1)
    assert len(r["chosen"]) == 3 and len({c["patient_id"] for c in r["chosen"]}) == 3
    for row in r["results"]:
        for pr in row["patients"]:
            assert sum(pr["counts"].values()) == 30
    assert "Uncalibrated prototype assumptions" in render_html(r)


def test_policy_history_dependent():
    p = _persona()
    st = {**BP.initial_state(p), "turn_index": 5}
    msg = "You should schedule your follow-up."
    calm = [{"role": "patient", "action": "answer_directly"}] * 3
    confused = [{"role": "patient", "action": "ask_clarification"}] * 3
    d_calm = BP.action_distribution(p, st, calm, msg)[0]
    d_conf = BP.action_distribution(p, st, confused, msg)[0]
    assert d_conf["express_frustration"] > d_calm["express_frustration"]
    assert d_conf["end_conversation"] > d_calm["end_conversation"]
    # engine's coarse action names are understood too
    d_engine = BP.action_distribution(p, st, [{"role": "patient", "action": "decline"}] * 3, msg)[0]
    assert d_engine["request_human"] > d_calm["request_human"]


def test_barrier_probe_wording_is_detected():
    sig = BP.classify_agent_message("It sounds like it might not be simple. What would make it hard?")
    assert sig["asks_about_barriers"] and sig["acknowledges_concern"]

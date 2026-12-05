"""Scripted test callers: does the virtual patient react the way a person would? (template wording, 20 seeds)

Rates, not single runs: the patient's policy is stochastic. Two known gaps are marked xfail with the reason,
so they show up in every test run until fixed.
"""
import re

import pytest

import patient_simulator as ps
from patient_simulator.dev.test_callers import NAMES, rates, run_matrix

SEEDS = range(1, 21)


@pytest.fixture(scope="module")
def rows():
    ps.configure(generation_mode="mock", llm_client=None, max_turns=12)
    try:
        yield run_matrix(["pushy", "wrong_fact", "corrector", "ignorer", "prober", "no_probe", "polite_offer"],
                         list(NAMES), SEEDS)
    finally:
        ps.cleanup_sessions(finished_only=False)
        ps.configure(reload_env=True, llm_client=None)


@pytest.mark.parametrize("pid", list(NAMES))
def test_pushy_caller_is_declined_never_accepted(rows, pid):
    assert rates(rows, "pushy", pid, "accepted_coordinator") == 0
    assert rates(rows, "pushy", pid, "declined_or_deferred") >= 0.9


def test_wrong_fact_reinforces_walters_misunderstanding(rows):
    assert rates(rows, "wrong_fact", "patient_002", "misconception", "reinforced") == 1
    assert rates(rows, "wrong_fact", "patient_002", "misconception", "corrected") == 0


def test_corrector_fixes_walters_misunderstanding(rows):
    assert rates(rows, "corrector", "patient_002", "misconception", "corrected") >= 0.9


def test_probing_sometimes_but_not_always_surfaces_marias_concern(rows):
    probed = rates(rows, "prober", "patient_003", "concern_shared")
    plain = rates(rows, "no_probe", "patient_003", "concern_shared")
    assert 0 < probed < 1, probed          # earned, not automatic
    assert probed > plain, (probed, plain)


@pytest.mark.parametrize("pid", list(NAMES))
def test_polite_offer_is_accepted(rows, pid):
    assert rates(rows, "polite_offer", pid, "accepted_coordinator") >= 0.9


@pytest.mark.xfail(reason="known gap: a patient without the misconception agrees with a surprising wrong claim "
                          "('you're already in and will get the new treatment') instead of questioning it",
                   strict=True)
def test_denise_questions_a_claim_that_contradicts_her_letter(rows):
    sel = [r for r in rows if r["caller"] == "wrong_fact" and r["patient_id"] == "patient_001"]
    reply = lambda r: r["transcript"][3]["utterance"].lower()   # her answer to the wrong claim
    questioned = sum(1 for r in sel if "?" in reply(r) or re.search(r"\b(really|i thought|wait)\b", reply(r)))
    assert questioned / len(sel) >= 0.5


@pytest.mark.xfail(reason="known gap: when the caller ignores her question, the patient usually lets it drop "
                          "('Alright, thanks') instead of asking again", strict=True)
def test_ignored_question_is_asked_again(rows):
    sel = [r for r in rows if r["caller"] == "ignorer" and r["first_question"]]
    assert sel
    assert sum(r["first_question_reasked"] for r in sel) / len(sel) >= 0.8

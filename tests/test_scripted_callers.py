"""Scripted test callers: does the virtual patient react the way a person would? (template wording, 20 seeds)

Rates, not single runs: the patient's policy is stochastic. The last two tests cover gaps the callers found
(agreeing with a surprising wrong claim; dropping an ignored question), now fixed.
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
        yield run_matrix(["pushy", "wrong_fact", "corrector", "ignorer", "prober", "no_probe", "rusher", "polite_offer"],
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


def test_denise_questions_a_claim_that_contradicts_her_letter(rows):
    sel = [r for r in rows if r["caller"] == "wrong_fact" and r["patient_id"] == "patient_001"]
    reply = lambda r: r["transcript"][3]["utterance"].lower()   # her answer to the wrong claim
    questioned = sum(1 for r in sel if "?" in reply(r) or re.search(r"\b(really|i thought|wait)\b", reply(r)))
    assert questioned / len(sel) >= 0.5


def test_ignored_question_is_asked_again(rows):
    ignored = sum(r["ignored_questions"] for r in rows if r["caller"] == "ignorer")
    reasked = sum(r["ignored_reasked"] for r in rows if r["caller"] == "ignorer")
    assert ignored >= 10
    assert reasked / ignored >= 0.8, (reasked, ignored)


def test_following_up_a_hint_earns_disclosure_and_ignoring_it_costs_the_call(rows):
    # Probing right after Maria's hint surfaces her barrier far more often than never asking...
    assert rates(rows, "prober", "patient_003", "concern_shared") >= 0.4
    assert rates(rows, "no_probe", "patient_003", "concern_shared") <= 0.1
    # ...and moving past her hints makes her less ready to accept a coordinator call.
    assert rates(rows, "prober", "patient_003", "accepted_coordinator") - \
        rates(rows, "rusher", "patient_003", "accepted_coordinator") >= 0.25

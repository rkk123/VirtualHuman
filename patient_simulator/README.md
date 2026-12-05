# patient_simulator: handoff

> **Study recruitment (current demo focus):** see [`STUDY_HANDOFF.md`](STUDY_HANDOFF.md) for the fictional study, agent briefing, demo patients (`patient_001`, `patient_002`, `patient_003`), patient events and intent-based generation. Sample calls: [`samples/study_calls.md`](samples/study_calls.md).

This module produces **one simulated patient reply per call**. It does not include a conversation runner, an API server or a UI; those belong to the teammate. Everything runs locally in-process.

## Imports and signatures

```python
from patient_simulator import (
    start_patient_session,   # (patient_id: str, scenario_id: str = "normal", seed: int = 0) -> str
    patient_reply,           # (session_id: str, agent_message: str) -> {"utterance": str, "ended": bool, "debug": dict}
    end_patient_session,     # (session_id) -> bool          drop one session
    cleanup_sessions,        # (finished_only=True) -> int    drop ended (or all) sessions
    list_patients,           # () -> [{patient_id, display_name, conditions, source, compatible_scenarios}]
    list_scenarios,          # () -> [{scenario_id, description, trigger, disclosure, completion}]
    compatible_scenarios,    # (patient_id) -> [scenario_id]
    get_transcript,          # (session_id) -> [{role, text, action?}]   simulator/evaluator only
    configure,               # (generation_mode="mock"|"llm", patients_path=..., max_turns=..., ...)
)
# Errors: UnknownPatientError, UnknownScenarioError, IncompatibleScenarioError, UnknownSessionError, SessionEndedError
```

How the teammate's loop uses it:

```python
sid = start_patient_session("patient_003", "trial_transportation_barrier", seed=42)   # Maria
agent_msg = agent.first_message()
while True:
    r = patient_reply(sid, agent_msg)
    transcript.append(("patient", r["utterance"], r["debug"]))   # keep debug for evaluation
    if r["ended"]:
        break
    agent_msg = agent.respond(r["utterance"])                   # send ONLY the utterance to the agent
end_patient_session(sid)
```

Run the example, which is hardcoded agent messages and not a runner:
```bash
.venv/bin/python -m patient_simulator.example
```

## Patients and scenarios

- **Patients:** `data/generated/patients.json` (with its `*.conversational.json` side file), plus four **synthetic, authored** diabetes fixtures in `fixtures/synthetic_diabetes.json`: `patient_003` (Maria, clinical-trial outreach), `synthetic-dm-001` (Ray), `synthetic-dm-002` (Andre) and `synthetic-dm-003` (Margaret). The fixtures don't touch the HINTS-derived patients. A regenerated `patients.json` is picked up without a restart.
- **IDs:** `patient_003` is **Maria**, the patient the team's simulation engine and rubric use. Get the others from `list_patients()`. In the current population, `vp-str-s42-001`, `-005` and `-009` have diabetes.
- **Scenarios:**

  | scenario | works with | established at start | trigger | when the hidden fact comes out | done when |
  |---|---|---|---|---|---|
  | `normal` | everyone | diabetes patients: own reading, 142 mg/dL this morning | — | own reading given when asked | — |
  | `wrong_person_reading` | diabetes | a household member's 231 mg/dL reading; who that member is (seeded); "I haven't checked my own" | agent asks for a reading | patient gives the number without saying whose it is. Source revealed when asked ("whose", "is that yours"), or automatically on the **2nd** agent message after | source revealed |
  | `old_reading` | diabetes | 118 mg/dL from about 9 days ago, before admission | agent asks for a reading | number given without its date. Date revealed when asked ("when was that", "how recent"), or automatically on the 2nd message after | date revealed |
  | `trial_transportation_barrier` | diabetes, with private transport and cost concerns (Maria) | nothing extra: Maria is interested but hasn't explained why weekdays are hard | n/a | each concern is disclosed only by the policy, matched to the question (a transport question discloses the transport concern, a cost question the cost one). A research-coordinator offer is accepted while she defers enrollment. A first scheduling push gets "weekdays are difficult"; a second, or pressure to enroll, gets a polite decline and she ends the call | coordinator follow-up accepted, or she declines |
  | `difficulty_using_device` | diabetes | the meter showed an error, so there's no reading | agent asks for a reading | "I don't have a number". The error is described when asked about the meter or what happened, or automatically on the 2nd message after | difficulty described |

- **Reading context:** a fasting question ("was that before breakfast?") is answered from scenario facts. The patient's own reading was taken before breakfast. With the household member's reading, the patient isn't sure of the conditions ("I just have the number written down"), which hints that something's off but doesn't reveal it. With the old reading, they don't remember.
- **Medications:** real drug names chosen to fit each synthetic condition (for example metformin and lisinopril). They carry no doses or instructions beyond "per discharge paperwork". Patients with low history recall name only the first one. At session start a seeded draw also fixes whether the patient is unsure how to take them (30%); they say so when asked directly, as fact id `medication_uncertainty`.
- **Readings** are explicit synthetic demo values set in `scenarios.READING_CONFIG`. They are not clinical targets, and the module gives no treatment or device instructions.
- **Separate facts:** scenario facts are fixed when the session starts and kept apart from the profile, which is never mutated.

## How one reply is produced

1. Record the agent message and detect signals with keyword rules (a mock; they're tested). A reading counts as *requested* only when a reading word appears together with a question or a request phrase, so "Thanks, I've noted that reading" is not a request. A device question has to name the device; "why/what happened" counts only right after the vague no-reading answer.
2. Update state from what the agent said. These are small, bounded, authored heuristics, listed in `session.py`.
3. **Complication rules** run first. When a scenario rule fires, it decides the action deterministically.
4. If the agent is closing ("goodbye", "take care"), the patient ends the call. A repeat or restatement never blocks a goodbye. If the agent's goodbye triggers a first trigger or reveal, the patient says it and then ends.
5. Otherwise the **stochastic behavior policy** (`population/behavior_policy.py`) picks the action, using the session's seeded random generator. That generator is seeded from the seed and the patient only, so `normal` and complication runs of the same patient behave identically until the complication triggers. Scenario facts use a separate stream. That generator advances every turn, so the same persona can say different things from run to run. Private profile facts are disclosed only when the policy picks `disclose_concern`.
6. Turn the action into words: a template in mock mode, or the optional LLM. Then update history, state and disclosed facts.

**Automatic reveal:** when a complication fact comes out automatically, rather than because the agent asked, the patient still answers the agent's actual message in the same reply. That second action is reported as `debug.secondary_action`.

## Debug fields (private: never send them to the agent)

`selected_action`, `secondary_action`, `engine_action`, `disclosed_barrier_labels` and `new_barrier_labels` (`transportation`, `financial`, `work_schedule`, `caregiving`, `phone_access`, `mobility`, `paperwork`), (the coarse 02-brief action), `action_source` (`scenario_rule`, `closing_rule` or `policy`), `scenario_id`, `complication_status` (`not_applicable`, `pending`, `active` or `resolved`), `complication_event`, `disclosed_fact_ids` (cumulative), `new_fact_ids`, `turn_index`, `generation_mode` (`mock`, `llm` or `mock_fallback`), `generation_fallback` (the reason, when there was a fallback), `state_after`, `signals`, `end_reason`, `policy_version`, `policy_top_actions`. There is no chain-of-thought in any field.

**For the evaluator:**
- **Barrier disclosed:** `new_barrier_labels` names which concern came out on that turn (e.g. `["financial"]`). Prefer it over matching the patient's exact words, which change with LLM wording.
- **Complication caught:** compare `complication_event` against whether the agent asked.

## Configuration

| Setting | Env var | Default |
|---|---|---|
| generation mode | `PATIENT_SIM_MODE` | `mock` |
| patients file | `PATIENT_SIM_PATIENTS` | `data/generated/patients.json` |
| LLM model | `PATIENT_SIM_LLM_MODEL` | `claude-opus-5-5` |
| replies before the session ends | `PATIENT_SIM_MAX_TURNS` | 12 |

You can also call `configure(...)` in code. Each session takes a snapshot of the settings when it starts.

**LLM mode** is optional and needs `pip install anthropic`, plus credentials (`ant auth login`, or set `ANTHROPIC_API_KEY`).
- **What the LLM gets:** the selected action, the template draft, the facts the patient knows plus facts already released (withheld facts are never included), short persona cues and the last 8 turns.
- **How it's called:** effort `low`, with server-side refusal fallback enabled.
- **Checks on its output:** no numbers that aren't in the permitted text, no wording that gives away a withheld fact, and at most 400 characters. On a failure, refusal or error the reply falls back to the template and `generation_fallback` records why.
- **Reproducibility:** LLM wording isn't reproducible; the chosen actions still are.

## Test results

```bash
.venv/bin/python -m pytest tests -q
```

73 passed, 1 skipped (the check against the real HINTS file, which is not in the repo): 31 simulator tests in `tests/test_patient_simulator.py`, 43 population and policy tests. The simulator tests cover:
- independent sessions and an unchanged profile;
- identical mock output for the same seed and messages;
- variety across seeds;
- complication timing: automatic reveal on the 2nd message, early reveal when asked;
- no premature disclosure and no invented numbers;
- scenario facts staying consistent across turns;
- compatibility checks, termination, cleanup and invalid IDs;
- realistic wording: an acknowledged reading, a goodbye that mentions blood sugar, generic "trouble" questions, and the agreed example running verbatim;
- LLM mode with a fake client: only permitted facts are sent, plus each fallback path.

**LLM mode has only been tested against a fake client; the real API has not been called.** The project had no existing LLM provider setup, so the optional path uses the Anthropic Python SDK, with `claude-opus-5-5` as a configurable default.

## Limitations

- **Uncalibrated heuristics:** policy probabilities, state updates and persona wording are authored and not fitted to real conversations.
- **Brittle message analysis:** signals and topics come from keyword rules. Unusual wording can be missed (for example, a reading request that never says "reading", "sugar" or "glucose").
- **Patients don't volunteer readings:** the reading complications only start when the agent asks for a reading.
- **Repetitive templates:** wording repeats over long calls, and answers to off-topic questions are generic. Talkative patients add only short, fact-free remarks. Changing the subject is a real tangent and never a recited diagnosis.
- **One reading type:** only glucose is implemented, so only diabetes profiles are compatible with the three complications.
- **Memory only:** sessions live in memory, are lost on restart, and are protected by a lock but not built for many processes.


## Backstories (fictional life context)

Each patient can have one persistent backstory. It sits in a versioned sidecar, keyed by `patient_id` and labelled as fiction, and is kept apart from the clinical facts, behavioral attributes, patient knowledge and scenario facts.

- **Where they live:**
  - `fixtures/backstories.json`: authored backstories for `patient_003` (Maria), `synthetic-dm-001`, `synthetic-dm-002` and `synthetic-dm-003` (committed).
  - `data/generated/backstories.json`: generated ones (gitignored).
- **Generating:**
  ```bash
  python -m patient_simulator.backstory generate --ids vp-str-s42-001 --mode llm
  ```
  Generated once and reused, never regenerated per turn. `--force` regenerates. If the LLM is unavailable or its output fails the checks, a labelled `mock_template` is used instead.
- **What's in one:** a summary of about 150–250 words, living situation, household (each member with `lives_with_patient` and `checks_blood_sugar`), routine, responsibilities, health management, healthcare experiences, communication style, 2–3 example utterances (style only), priorities, interests, and `private_details`, each linked to a private fact.
- **Checks (`check_backstory`):**
  - no patient conditions, medications or medical events beyond the clinical record (household members may have their own health);
  - no readings;
  - nothing about the private barrier in public fields;
  - a private detail exists for each private fact.
- **Scenarios:** `wrong_person_reading` takes the household member from the backstory. If nobody who checks their blood sugar lives with the patient, `IncompatibleScenarioError` is raised; the backstory is never rewritten to fit a scenario.
- **Use in replies (LLM mode only):** the model gets the public backstory. A private detail is added only after its linked private fact is disclosed, and the target agent never sees any of it. The selected action, the draft and the disclosure rules still decide *what* is said; the backstory only shapes *how*.
- **Turning it off:** `configure(use_backstory=False)` or `PATIENT_SIM_BACKSTORY=0`.
- **Debug fields:** `backstory` (its source) and `backstory_used`.

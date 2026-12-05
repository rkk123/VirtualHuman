# Study-recruitment handoff (patient side)

This is for Krishna, who owns the target agent and the conversation loop, and Elsa, who owns Studio and ElevenLabs. It covers what the patient simulator now provides for clinical-study recruitment calls.

## 1. The fictional study

`fixtures/study_fact_sheet.json` describes the **Riverbend Daily Steps Study**. It's fictional, with no sponsor and no affiliation, and every name, place, phone number and amount is invented.

| Item | Details |
|---|---|
| Purpose and intervention | A 6-month walking and health-coaching program (step-counter wristband, walking plan, weekly 20-minute coaching call) versus usual care. No drug, so no placebo. Participants are randomized 1:1, like a coin flip. |
| Visits | 5 in person: screening (about 2 hours) plus months 1, 2, 4 and 6 (about 1 hour each). Weekdays 8–4; Saturday mornings only if the coordinator confirms. |
| Eligibility | Preliminary only: ages 40–75, type 2 diabetes for at least 1 year, no insulin, able to walk 10 minutes. The final decision is made at screening. |
| Costs and compensation | No cost for study visits, tests or the program. A $40 gift card per completed visit, up to $200. |
| Transport | Free rides within 15 miles, booked 2 business days ahead; free parking. Mileage reimbursement for people farther away needs coordinator confirmation. |
| Next step | With permission, the coordinator calls within 2 business days. **Agreeing to the call is not agreeing to join.** Consent happens only at screening. |
| Voluntary | People can decline or leave at any time without affecting their regular care. |

The fact sheet is the **source of truth** for checking whether the agent was accurate. Patients never see it.

## 2. Agent briefing (Krishna)

```python
from patient_simulator import get_agent_briefing, list_demo_cases
briefing = get_agent_briefing("patient_003")   # {"study": {...}, "referral_note": {...}, "call_goal": "..."}
```

Or as Markdown, ready to paste into a system prompt:
```bash
python -m patient_simulator.study briefing --patient patient_003
```

- **What's in it:** the fact sheet, a synthetic **referral note** (name, age, condition and diabetes medicine, how they showed interest, preferred contact time, language, earlier contact attempts) and the call goal.
- **What's never in it:** hidden concerns, misconceptions, persona scores or evaluation expectations.
- **Request:** give the **basic** and **skilled** agents the **same** briefing, model and turn budget, and vary only their conversational guidance. Then any difference in outcomes comes from conversation skill, not from information.

## 3. Demo patients and scenarios (Elsa)

`list_demo_cases()` returns:

| patient_id | Persona | scenario_id |
|---|---|---|
| `patient_001` | **Denise**: straightforward and interested. Asks what she'd do, how many visits, and whether she can stop. No hidden concerns. | `study_recruitment` |
| `patient_003` | **Maria**: interested, with private transport and cost concerns. Asks about visit frequency and costs, and what a coordinator call means. Accepts coordinator contact but defers enrollment; repeated pressure leads her to decline. | `study_recruitment` (or `trial_transportation_barrier`, Krishna's ID; same behavior) |
| `patient_002` | **Walter**: interested but believes the letter means he's already in and will get "the new treatment". This is a fictional belief. He states it, and can restate a correct understanding once the agent clearly corrects it. | `study_recruitment` |

The glucose-reading scenarios still work, but they aren't part of the study demo list.

## 4. What the patient knows

- **Invitation:** each patient starts with the letter, which says the study is about walking and coaching, lasts several months, may come with gift cards, and that someone will call. Plus their own memory of how they heard about it.
- **What the agent says:** recorded as **heard**, exactly as said, without verification. If the agent says something wrong, such as "2 visits, $500 each", the patient believes it, and the fact sheet doesn't change. Checking accuracy is the evaluator's job.
- **No unheard details:** the patient can't state study details they haven't heard. LLM wording that mentions an unheard detail (for example "$40") is rejected and falls back to the template.

## 5. Patient events (in `debug["events"]`, private)

Each event is `{"type", "turn", "topic"?}` and is emitted **only if the final utterance supports it**. If LLM wording doesn't support an event, the reply falls back to the template.

| Event | Meaning |
|---|---|
| `study_question_asked` | The patient asked one of their own questions. Topics: `involvement`, `visits`, `costs`, `compensation`, `placebo`, `withdrawal`, `coordinator`, `eligibility`. |
| `concern_disclosed` | A private concern came out. Topic is the barrier label, e.g. `transportation`, `financial`. Same as `new_barrier_labels`. |
| `misconception_expressed` | The patient stated their mistaken belief. |
| `patient_restated_understanding` | The patient said back what they understood on a topic. |
| `coordinator_followup_accepted` | The patient agreed to a coordinator call. |
| `enrollment_deferred` | The patient isn't ready to decide or join yet. |
| `scheduling_pressure_declined` | The patient declined after repeated scheduling pushes. |
| `conversation_ended` | The session ended; `reason` is `agent_closed`, `patient_declined`, `patient_ended` or `max_turns`. |

`debug["study"]` also holds question status (`unanswered`, `partially_answered`, `answered`; a deferral like "the coordinator can explain" counts as partial), the topics heard, and the misconception status (`held`, `expressed`, `corrected`, `reinforced`).

**These events describe the patient, not the agent.** An event never proves the agent handled something correctly; judge that from the transcript and the fact sheet. Only `utterance` may reach the target agent.

## 6. Generation

- **Template mode** (default, no key): reproducible per seed.
- **LLM mode** (`PATIENT_SIM_MODE=llm`): `generation_style="intent"` is the default. The model writes the reply from a turn plan:
  - the intent, plus a question to ask if there is one;
  - what the patient knows, and the study knowledge they've heard;
  - facts allowed this turn, and permitted backstory;
  - state, style and history.

  Withheld concerns and private backstory details are not included. `generation_style="reword"` keeps the old behavior for comparison.
- **Model and effort:** configurable (`PATIENT_SIM_LLM_MODEL`, `PATIENT_SIM_LLM_EFFORT`, default `low`). Not tuned yet.

## 7. Not done yet (deliberately deferred)

Live trait editing, new challenge generation, branching search, model and effort tuning, and more personas.

## 8. Agent side: a fixed script can't hold a conversation (for Krishna)

**Why the earlier sample calls felt incoherent:** they were driven by a **fixed list of agent messages**, a manual harness on the patient side. Krishna's `basic` and `improved` agents are fixed scripts too. Neither can respond to what the patient says. In those calls Denise asked how long the call would take and whether she could stop, and Maria asked about costs; each time the script simply moved on. **Fixing the patient alone can't solve this.**

**Proposed agent behavior (basic and skilled agents get the same briefing, model and turn budget):**
1. **Patient first:** address the patient's latest question or concern before anything else.
2. **Answer from the fact sheet:** defer details that need the coordinator, and say so.
3. **Then resume:** continue the remaining call agenda, one small chunk at a time.
4. **No repeats:** don't ask what the patient already answered, and don't re-explain topics already covered unless asked.
5. **Clarify ambiguity:** if a reply is vague ("I'd have to see"), check gently, at most once.
6. **Respect no:** take a no or a "not yet". Keep **coordinator follow-up** separate from **enrollment**; this call never enrolls anyone.
7. **Track the agenda as topics,** not a list of sentences. Remaining topics: interest, what's involved, not-yet-eligible and screening, randomization, visits, costs and compensation, voluntary, questions, coordinator offer, close.

**Test harness used meanwhile:** `patient_simulator/dev/responsive_test_agent.py` is a **rule-based responsive test harness, not the team's agent**. It follows the steps above with keyword rules and fact-sheet snippets, and it implements your `TargetAgent` protocol (`start` / `send_message` / `close`), so it runs through `run_simulation` unchanged. Use it as a reference for the behavior, not as the demo agent. For the demo, the skilled agent should be an LLM agent with the briefing and this guidance.

## Running without an Anthropic API key

Everything except the LLM agents works without a key:

- `pytest` (no network; the LLM agents are tested with a fake client)
- `python run_simulation.py ...` (Krishna's demos; patients use template wording)
- `python run_enrollment.py --agent-mode offline --patient-mode mock` (rule-based agent, template patients)
- `python -m patient_simulator.dev.test_callers --seeds 20` (scripted test callers)

`run_enrollment.py` with the LLM agents (the default) stops with a clear error when `ANTHROPIC_API_KEY` is missing.
If patient LLM wording is requested without a key, the patients fall back to templates, a warning is printed, and the
results file records `patient_generation: "mock (llm requested, no API key)"`. Put the key in `.env`
(`ANTHROPIC_API_KEY=...`, gitignored) or the environment.

## Keeping API spend bounded

- `run_enrollment.py` prints the planned number of calls and requests before starting, and refuses more than
  `--max-calls` simulated calls with LLM agents (default 6). Allow a bigger run explicitly, e.g. `--max-calls 30`.
- Each call is up to `turn_budget` agent requests (x2 with a retry) plus `turn_budget` patient requests in llm mode.
- Token usage (agent and patient, including prompt-cache reads) is printed at the end and saved under `"usage"`.
- The agent's rules and briefing are sent as a cached system prompt, so later turns read them from the cache.
- Cheaper options: `--patient-mode mock` (template wording, no patient requests), `--patient-model <id>` for patient
  wording, `--model <id>` for the agents, fewer seeds. Use the scripted callers (free) for patient-behaviour checks.

## Tuning patient behaviour

From safest to deepest; check every change with the scripted callers (free) and `pytest`:

| Level | Where | What |
|---|---|---|
| Persona | `fixtures/study_personas.json` | question agenda, disposition, misconception, invitation knowledge, optional `"tuning"` |
| Hidden facts, voice | `fixtures/synthetic_diabetes.json`, `fixtures/backstories.json` | private facts, traits (trust, disclosure, literacy...), communication style |
| Policy weights | `population/behavior_policy.py` `DEFAULT_WEIGHTS` | how traits and caller signals turn into action probabilities |
| Authored rule numbers | `patient_simulator/tuning.py` `DEFAULT_TUNING` | follow-up boost, decline per ignored cue, re-ask trust cost, limits, ask-back chances |
| Wording | `patient_simulator/realize.py` | `INTENT_SYSTEM`, `INTENT_TEXT`, template lines |

Override the rule numbers for everyone with `ps.configure(tuning={"decline_per_ignored_cue": 0.3})`, or for one patient
with `"tuning": {...}` in that persona. Precedence: defaults < persona < configure. Unknown keys and out-of-range values
raise an error.

```bash
python -m patient_simulator.dev.test_callers --seeds 40
python -m pytest -q
```

Justify a change by realism ("a real patient would..."), not by which agent it makes win.

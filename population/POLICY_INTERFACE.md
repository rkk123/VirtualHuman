# Patient behavioral policy: internal interface

> **Superseded for teammates:** patient state, memory, complications and reply text are now owned by `patient_simulator/`, which calls this policy internally. The teammate's conversation loop should call only `patient_simulator` (see `patient_simulator/README.md`). The rest of this document describes the internal policy API.

**Status:** this is a prototype and **has not yet been agreed with Person 2**. Every probability comes from hand-written weights (`DEFAULT_WEIGHTS`). They are **uncalibrated assumptions**: not fitted to data and not validated.

The module is `population/behavior_policy.py`. It has no dependencies beyond the standard library and is a pure function: it never changes its inputs.

## Who owns what

| Concern | Owner |
|---|---|
| Choosing the patient's next action: a probability distribution plus one sampled action | **this module** |
| Turn loop, stopping, `PatientState` initialization and updates | engine (Person 2) |
| Turning the action into words (templates or an LLM) | engine (Person 2) |
| Analyzing the agent message into signals | engine, preferred. This module has a mock keyword fallback. |
| Evaluation and metrics | engine (Person 2) |

## Call it from the engine

```python
import random
from population import behavior_policy as BP
from population.conversational import load_sidecar

side = load_sidecar("data/generated/patients.json")          # {} if no sidecar file exists
rng = random.Random(BP.run_seed(request_seed, patient_id))   # hashlib-based, as the 02 brief requires

decision = BP.decide(
    profile=patient_profile_dict,          # PatientProfile (v0.1) as a dict
    state=patient_state_dict,              # {trust, distress, understanding, disclosed_facts, turn_index}
    history=transcript_turns,              # list of Turn dicts (only read, never written)
    agent_message=latest_agent_text,
    rng=rng,                               # random.Random or numpy Generator; one per patient run
    signals=engine_signals,                # optional {signal: 0/1}; mock classifier used if None
    conversational=side.get(patient_id),   # optional assumed attributes
)
decision.action          # one of BP.ACTIONS (16 fine-grained actions)
decision.engine_action   # mapped onto the 02 brief's 8 actions (BP.ENGINE_ACTION_MAP)
decision.distribution    # {action: p} over all 16 actions; sums to 1; ineligible actions are exactly 0
decision.target_fact     # the private fact to disclose when action == "disclose_concern", else None
decision.eligible, decision.signals, decision.signal_source, decision.assumptions, decision.policy_version
```

To get the exact distribution without sampling, call `BP.action_distribution(...)` with the same arguments, minus `rng`.

### Signals (the 0/1 inputs the engine passes in)

`open_question`, `asks_about_barriers`, `checks_understanding`, `acknowledges_concern`, `jargon` and `asks_teachback` are the six signals named in the 02 brief. This module adds two of its own: `proposes_next_step` and `closing`. Pass the engine's tested analyzer output as `signals=`. The fallback `classify_agent_message` is a **mock** keyword matcher, labelled as such in `signal_source`.

### Hard eligibility rules

An action that fails its rule gets probability exactly 0.

| Action | Rule |
|---|---|
| `disclose_concern` | Eligible only while an undisclosed private fact remains. The target is always one of `knowledge.private_facts`, so unknown facts are never disclosed. |
| `challenge_recommendation` | Needs the `proposes_next_step` signal. |
| `agree_without_understanding` | Needs `proposes_next_step`, `checks_understanding` or `asks_teachback`. |
| `ask_more_information` | Needs `proposes_next_step` or `jargon`. |
| `end_conversation` | Ineligible before `PolicyConfig.min_turn_to_end`, unless the agent is closing. |
| `request_human` | Only when `PolicyConfig.agent_is_automated`. |

### Expectations of the engine

- **State updates:** after a `disclose_concern` action, append `decision.target_fact` to `state.disclosed_facts`. The policy never changes state.
- **Null traits:** these are treated as a neutral 0.5 and listed in `decision.assumptions`, so the engine can record that.
- **Variants:** baseline and improved runs use the same seed but independent state, as the 02 brief requires.

## Swapping in a trained model later

Implement `ActionModel.action_logits(features) -> {action: logit}` and pass `model=`. The eligibility mask, softmax, sampling and output format stay the same. The features come from `BP.build_features`:
- 14 traits and 3 state values, each centred to [-1, 1];
- `turn_progress`, in [0, 1];
- `prior_confusion` and `prior_resistance`: counts of the patient's own earlier actions of those kinds, from `history` (count/3, capped at 1);
- the 8 signals, as 0/1.

## Mapping onto the engine's actions

| Engine action | Policy actions that map to it |
|---|---|
| `answer` | `answer_directly`, `provide_incomplete_information`, `forget_detail`, `change_subject`, `become_distracted` |
| `disclose_barrier` | `disclose_concern` |
| `ask_clarification` | `ask_clarification`, `ask_more_information`, `express_uncertainty` |
| `seek_reassurance` | `seek_reassurance` |
| `challenge` | `express_frustration`, `challenge_recommendation` |
| `confirm_understanding` | `agree_without_understanding` |
| `decline` | `refuse_or_hesitate`, `request_human` |
| `end` | `end_conversation` |

The engine's evaluator should keep `decision.action` (the fine-grained action) in the turn record, so that `agree_without_understanding` is not scored as a real confirmation.

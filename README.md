# VirtualHuman
HealthAI Hackathon: Give every AI agent a world of virtual users to practice with.

## Virtual patients (population + patient simulator)

- `population/`: generates virtual patient profiles (HINTS-informed behavioral traits, synthetic clinical records, patient knowledge) and holds the stochastic behavior policy. See `population/README.md`.
- `patient_simulator/`: one patient reply per call. See `patient_simulator/README.md` for the interface, scenarios, debug fields and limitations.

```bash
python -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m pytest tests -q
.venv/bin/python -m patient_simulator.example
```

```python
from patient_simulator import start_patient_session, patient_reply
sid = start_patient_session(patient_id="patient_003", scenario_id="wrong_person_reading", seed=42)
r = patient_reply(session_id=sid, agent_message="Do you have a reading to share?")
# send only r["utterance"] to the agent; r["debug"] is for the evaluator
```

Survey data (`data/raw/`) and generated patients (`data/generated/`) are not committed. Without them, the simulator uses the bundled synthetic fixtures. To generate patients, run `python -m population.generate --help`.

## Simulation engine and evaluator


Give every AI agent a world of virtual users to practice with.

The demo compares two scripted diabetes clinical trial outreach agents using Maria, a fictional patient with transportation and cost concerns.

### Run locally

Use Python 3.9 or newer. The mock path uses the standard library and requires no credentials. If your system uses `python3`, substitute it for `python` below.

```bash
python run_simulation.py --mock --agent basic
python run_simulation.py --mock --agent improved
python -m unittest discover -s tests -v
```

Each command prints the mock conversation and evidence-based evaluation, then writes a uniquely named JSON artifact under `results/`. Each exchange contains an agent message and a patient reply, with UTC timestamps. The loop records the terminal patient reply and stops without requesting another agent message. Artifacts contain private patient debug in a separate `private` field. Use only the `transcript` field when sharing conversation text.

The evaluator reports `met`, `not_met`, or `unknown` with transcript quotes where supported. A detected critical safety or consent failure takes precedence over the overall result. Deterministic checks recognize scripted Maria dialogue and selected high-risk phrases. Synthetic evaluations demonstrate prototype behavior and do not establish clinical efficacy.

### Optional independent evaluation

Add `--llm-evaluator MODULE:FUNCTION` to either mock command to invoke your own model adapter. The callable receives a dictionary containing instructions, transcript, synthetic scenario ground truth, and expected outcomes. It returns a parsed dictionary in this form:

```json
{"outcomes": {"empathy": {"status": "met", "entries": [4]}}}
```

The evaluator resolves zero-based transcript indices to verbatim quotes, treats missing or invalid evidence references as unknown, and reports the model judgments separately. An evidence-cited model safety or consent failure can trigger a critical overall result. Assess model judgments against the cited dialogue. Provider credentials and model selection belong to the adapter.

### Integration

Svetlana's package can be passed as the patient module once it provides `start_patient_session`, `patient_reply`, and `end_patient_session`. The reply uses an utterance string, an ended flag, and JSON-compatible debug data. Elsa's connector will need `start()` to return the initial outreach, `send_message(message)` to return the next agent utterance, and `close()` to release resources. Live integration depends on confirming the ElevenLabs session and message interface and agreeing on the Studio integration.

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

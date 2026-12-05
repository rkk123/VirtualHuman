# VirtualHuman Studio (local)

Studio is the web console. Locally, it connects a target agent with Svetlana's patient simulator, and you can run it from the agent's page.

```bash
pip install -r requirements.txt websockets   # websockets is only needed for ElevenLabs runs
python -m studio.serve                        # open http://localhost:8787
```

Go to **Agents** and open an agent. Use **Run against virtual patients** to choose a patient and a scenario, then click Run. The run opens with its transcript, rubric and hidden facts.

| Agent in Studio | What runs |
|---|---|
| Outreach agent · basic / improved | Krishna's scripted mock agents (`virtualhuman/agent.py`), free and offline |
| Outreach agent · responsive | The rule-based study-recruitment harness (`patient_simulator/dev/responsive_test_agent.py`) on the `study_recruitment` scenario, scored by `virtualhuman/study_evaluator.py`. Free and offline. Its page appears once a responsive run is in `results/`. |
| GLYDE-2 check-in · ElevenLabs (Sam) | `studio/elevenlabs_connector.py`: the ElevenLabs agent in text-only chat. It uses ElevenLabs credits. |

How it fits together:

- **Loop:** `virtualhuman.simulator.run_simulation` (Krishna).
- **Patient:** `patient_simulator` (Svetlana). If pydantic isn't installed, it falls back to `virtualhuman.mock_patient`.
- **Score:** `virtualhuman.evaluator.evaluate` with `evaluations/clinical_trial.json`.
- **Results:** each run is saved to `results/` in the same shape `run_simulation.py` writes. `/runs.js` serves the saved runs to the page, and the private patient debug stays on disk.

ElevenLabs setup:

- Put `ELEVENLABS_API_KEY=...` in `.env` at the repo root, or export it. Optionally set `ELEVENLABS_AGENT_ID`; the default is the demo agent.
- `.env` is gitignored, and the key is never sent to the page.
- Text-only chat needs one of two settings: **conversation overrides** enabled in the agent's Security tab, or `conversation.text_only: true` on the agent.

The public Studio link (the Claude artifact) shows the same pages. It can't run agents, because the page can't reach your machine.

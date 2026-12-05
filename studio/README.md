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

### Claude study-recruitment agents (Svetlana)

| Agent in Studio | What runs |
|---|---|
| Study recruiter · Claude · Rushed / Basic / Skilled | `virtualhuman/enrollment_agent.py` on the `study_recruitment` scenario (Denise, Walter, Maria), scored by `virtualhuman/study_evaluator.py`. Same briefing and model; only the guidance differs (rushed is a deliberately weak baseline). |

- **Needs** `ANTHROPIC_API_KEY` in `.env` (or the environment) and `pip install anthropic`; restart Studio after adding it. Without a key the run fails with a clear message.
- **Cost:** one 7-turn call per click, about 7–14 agent requests (the fixed prompt is cached). Patients use template wording unless `PATIENT_SIM_MODE=llm` is set, which adds about 7 patient requests.
- The pages show only when Studio runs locally, or once a run exists in `results/`. Each result records the model, turn budget and token usage under `"claude"`.

### Patients tab: view and build virtual patients

**Patients** (left nav, local Studio only) lists the study-recruitment patients with their traits, hidden concerns,
misunderstanding, questions and how they tend to end the call. **+ New patient** builds a synthetic patient: name, age,
years with diabetes, six personality sliders, hidden concerns (transport, costs, work schedule, caring for family),
1–3 questions, an optional misunderstanding, how they end the call, best time to call and how they talk.

- Saved to `data/studio/patients.json` (gitignored; override with `PATIENT_SIM_CUSTOM`), validated with the same
  profile contract as every other patient (`patient_simulator/custom.py`).
- Saved patients appear in every agent's **Run against virtual patients** list for `study_recruitment`; the card's
  **Run an agent →** opens the skilled Claude agent with that patient selected.
- The agent sees only the referral note (name, age, condition, contact preference); hidden concerns stay hidden.
- Patients built in Studio can be deleted from their card; authored patients can't.

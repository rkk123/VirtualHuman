# VirtualHuman Studio

Run the local server from the repository root with Python 3.11 or newer.

```bash
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m studio.serve --port 8787
```

Open [Studio](http://localhost:8787/#agents). Under **Agents**, open a runnable agent and use **Run against virtual patients**. Select a compatible patient and scenario, set the seed and turn budget, and click **Run**. The transcript, rubric, and evaluator-facing patient summary open when the run completes. Saved runs remain on the agent page and the JSON artifacts are in `results/`. The existing GLYDE-2 dashboard uses illustrative results. Riverbend agent pages show outcomes from actual backend simulations with synthetic patients.

| Agent | Execution |
|---|---|
| Outreach agent · basic / improved | Original scripted outreach against the legacy Maria scenario |
| Outreach agent · responsive | Rule-based Riverbend harness. Twelve exchanges by default. |
| Recruitment Agent — Rushed / Basic / Skilled | Riverbend enrollment agents. Offline agent and template patient by default, with seven exchanges. |
| GLYDE-2 check-in · ElevenLabs (Sam) | Text-only chat with a configured ElevenLabs agent. Uses credits. |

Offline enrollment styles use the same responsive harness in the current `EnrollmentAgent`. Their guidelines differ in LLM mode. For optional LLM runs, install `anthropic` and set `ANTHROPIC_API_KEY` or `ANTHROPIC_AUTH_TOKEN` in the shell or root `.env`. Agent and patient LLM modes are independent. Studio reports missing credentials explicitly and records the patient wording modes actually used, including any template fallback.

Choose **LLM** on the same enrollment card to run Claude. The agent uses the selected model and turn budget. Each Claude result records the model, effort, turn budget, request count, input and output tokens, and cache-read and cache-creation tokens under `claude`. The rubric view displays that usage. Budget seven allows up to fourteen agent model requests, with at most one retry per turn. Patient LLM wording can add up to seven more requests. Historical `claude-*` and `enrollment_*` runs appear together under their enrollment style.

The run files keep raw patient debug locally under `private`. Studio receives the transcript and evaluator-facing summaries. Enrollment agents receive the public study briefing and patient utterances.

## Controlled comparison

The batch runner reuses the same enrollment agent and study evaluator. This credential-free command generates one artifact with the three styles under identical settings. Compare the transcripts and rubric evidence in that artifact. Offline mode exercises the shared harness, so it does not measure differences in style guidance.

```bash
python run_enrollment.py --styles rushed basic skilled --patients patient_003 \
  --scenario study_recruitment --seeds 42 --agent-mode offline \
  --patient-mode mock --turn-budget 7 --model claude-opus-5-5 --quiet
```

## ElevenLabs

- Install the optional `websockets` package. Set `ELEVENLABS_API_KEY` in the shell or local `.env`. The server uses it to obtain a signed URL. Without a key the connector can try a public agent. Use `ELEVENLABS_AGENT_ID` to set the default target, or import a specific ElevenLabs agent in Studio.
- The connector requests `conversation.text_only: true`. Enable conversation overrides in the ElevenLabs agent’s Security settings or configure the agent itself for text-only operation. The connector sends text messages and reads agent response events. Studio does not generate or play ElevenLabs audio. The **Talk to it** link opens ElevenLabs separately, and the CLI’s macOS playback reads a text transcript aloud.
- For Riverbend, configure the chosen agent with the public study briefing before running it. Studio does not override the ElevenLabs system prompt. The default Sam agent is configured for the illustrative GLYDE-2 experience. Generate the referral-specific public briefing with the following command and use only that briefing for the matching patient. Keep private patient data and evaluation metadata outside the agent configuration.

```bash
python -m patient_simulator.study briefing --patient patient_003
```

The hosted reviewer experience is separate from the local simulator. Local simulation controls need the local Studio server.

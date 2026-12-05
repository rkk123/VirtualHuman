# VirtualHuman-as-a-Service

Give every AI agent a world of virtual users to practice with.

The backend runs synthetic research recruitment calls for the fictional Riverbend Daily Steps Study. It also includes the original deterministic Maria demo.

## Quick Start

Clone `main` after the backend changes land. Use Python 3.11 or newer.

```bash
git clone --branch main https://github.com/rkk123/VirtualHuman.git
cd VirtualHuman
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pytest tests -q -rs
```

Run Maria (`patient_003`), Denise (`patient_001`), and Walter (`patient_002`) in credential-free template mode.

```bash
PATIENT_SIM_MODE=mock python run_simulation.py --patient-id patient_003 --scenario-id study_recruitment --agent responsive --seed 42 --max-turns 12
PATIENT_SIM_MODE=mock python run_simulation.py --patient-id patient_001 --scenario-id study_recruitment --agent responsive --seed 42 --max-turns 12
PATIENT_SIM_MODE=mock python run_simulation.py --patient-id patient_002 --scenario-id study_recruitment --agent responsive --seed 42 --max-turns 12
```

Add `--voice` for macOS playback. Each run prints its JSON path under `results/`. The JSON includes the timestamped transcript, evaluated transcript evidence, and the study fact sheet version. Patient debug lives in a separate `private` field. Share only the `transcript` field when sharing conversation text.

The responsive agent is a rule-based test harness. The study evaluator checks a limited set of claims against the fictional study fact sheet, uses patient events to locate evidence, and marks unsupported judgments as `unknown`. Coordinator follow-up and enrollment are evaluated separately. Synthetic evaluations do not establish clinical efficacy.

## Original scripted demos

The deterministic mock uses Python 3.9 or newer and the standard library.

```bash
python run_simulation.py --mock --agent basic
python run_simulation.py --mock --agent improved
```

The original scripts can also run against the integrated Maria adapter using its legacy scenario ID. The merged patient simulator applies its recruitment behavior to that ID as well.

```bash
python run_simulation.py --patient-id patient_003 --scenario-id trial_transportation_barrier --agent basic --seed 42
python run_simulation.py --patient-id patient_003 --scenario-id trial_transportation_barrier --agent improved --seed 42
```

For optional LLM wording, install `anthropic`, configure credentials for its SDK, and set `PATIENT_SIM_MODE=llm` in the process environment. [Patient simulator guide](patient_simulator/README.md) · [Study recruitment handoff](patient_simulator/STUDY_HANDOFF.md)

`population/` generates profiles and maintains the stochastic behavior policy. Raw survey data and generated profiles are excluded from version control. The bundled fixtures let you run the demo without either. [Population guide](population/README.md)

## macOS audio playback

Voice mode runs the text-based simulation with synchronous audio playback through macOS `say`. The patient and agent still exchange text. Full voice-to-voice testing would require an audio input and response path. Transcript timestamps record when messages are captured. With playback enabled, intervals between timestamps include audio and pauses, so they cannot be used as agent inference latency.

```bash
python run_simulation.py --list-voices
PATIENT_SIM_MODE=mock python run_simulation.py --patient-id patient_003 --scenario-id study_recruitment --agent responsive --seed 42 --max-turns 12 --voice
```

| Option | Behavior |
| --- | --- |
| `--voice` | Print and speak each utterance as the conversation runs. |
| `--patient-voice NAME` | Select a patient voice. The default is the macOS system voice. |
| `--agent-voice NAME` | Select an agent voice. The default is Alex when available. |
| `--patient-rate WPM` | Set the patient speaking rate. Defaults to 155 words per minute. |
| `--agent-rate WPM` | Set the agent speaking rate. Defaults to 175 words per minute. |
| `--turn-pause SECONDS` | Pause after each spoken message. Defaults to 0.5 seconds. Use 0 to skip the pause. |
| `--list-voices` | List installed voices and exit without running a simulation. |

Use `default` for either speaker to explicitly select the macOS system voice. Quote voice names with spaces or parentheses.

```bash
python run_simulation.py --mock --agent improved --voice \
  --patient-voice default --agent-voice Alex \
  --patient-rate 155 --agent-rate 175 --turn-pause 0.5

python run_simulation.py --mock --agent improved --voice \
  --patient-voice "Zoe (Premium)" --agent-voice "Ava (Premium)"
```

Unavailable named voices warn and fall back to the system voice. If macOS speech synthesis is unavailable or playback fails, the run continues in text mode. Voice installation is managed manually in macOS.

## Optional independent evaluation

Add `--llm-evaluator MODULE:FUNCTION` to either mock command to invoke your own model adapter. The callable receives a dictionary containing instructions, transcript, synthetic scenario ground truth, and expected outcomes. It returns a parsed dictionary in this form:

```json
{"outcomes": {"empathy": {"status": "met", "entries": [4]}}}
```

The evaluator resolves zero-based transcript indices to verbatim quotes, treats missing or invalid evidence references as unknown, and reports the model judgments separately. An evidence-cited model safety or consent failure can trigger a critical overall result. Assess model judgments against the cited dialogue. Provider credentials and model selection belong to the adapter.

## Integration

The simulation runner accepts either patient module through the same `start_patient_session`, `patient_reply`, and `end_patient_session` interface. Elsa's connector will need `start()` to return the initial outreach, `send_message(message)` to return the next agent utterance, and `close()` to release resources. Live integration depends on confirming the ElevenLabs session and message interface and agreeing on the Studio integration.

## Studio

`studio/` is a local web console for running agents against the virtual patients. It calls the same simulation loop and evaluators as `run_simulation.py` and saves runs to `results/` in the same JSON shape.

```bash
python -m studio.serve --port 8787   # then open http://localhost:8787
```

Agent pages have a "Run against virtual patients" panel: the mock agents (`basic`, `improved`, `responsive`) need no credentials. The ElevenLabs agent (`studio/elevenlabs_connector.py`, text-only chat) needs `pip install websockets` and `ELEVENLABS_API_KEY` in `.env`, and uses ElevenLabs credits. See `studio/README.md`.

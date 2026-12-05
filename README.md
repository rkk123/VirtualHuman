# VirtualHuman-as-a-Service

Give every AI agent a world of virtual users to practice with.

The demo compares two scripted diabetes clinical trial outreach agents using Maria, a fictional patient with transportation and cost concerns.

## Run locally

The original deterministic mock uses Python 3.9 or newer and the standard library. If your system uses `python3`, substitute it for `python` below.

```bash
python run_simulation.py --mock --agent basic
python run_simulation.py --mock --agent improved
python -m unittest discover -s tests -v
```

Each command prints the mock conversation and evidence-based evaluation, then writes a uniquely named JSON artifact under `results/`. Each exchange contains an agent message and a patient reply, with UTC timestamps. The loop records the terminal patient reply and stops without requesting another agent message. Artifacts contain private patient debug in a separate `private` field. Use only the `transcript` field when sharing conversation text.

The evaluator reports `met`, `not_met`, or `unknown` with transcript quotes where supported. A detected critical safety or consent failure takes precedence over the overall result. The dialogue checks are heuristics for this clinical trial demo. Synthetic evaluations demonstrate prototype behavior and do not establish clinical efficacy.

## Run with the integrated virtual patient

Use Python 3.11 or newer for the combined test suite.

```bash
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pytest tests -q
```

```bash
python run_simulation.py --patient-id patient_003 --scenario-id trial_transportation_barrier --agent basic --seed 42
python run_simulation.py --patient-id patient_003 --scenario-id trial_transportation_barrier --agent improved --seed 42
python run_simulation.py --patient-id patient_003 --scenario-id trial_transportation_barrier --agent improved --seed 42 --voice
```

The integrated patient uses seeded behavior and credential-free templates by default. Both outreach agents are still scripted. The runner stops at six exchanges if the patient session remains open. Run metadata identifies the patient simulator and requested generation mode. The private per-turn debug records the actual generation mode, including any LLM fallback.

The evaluator uses the scenario rubric for known barriers and private simulator disclosure labels to identify which patient replies revealed them. It looks for a subsequent acknowledgment or follow-up question to credit recognition, and a barrier-specific coordinator offer to credit assistance. An accepted referral can establish a next step for a disclosed barrier. It does not establish that the barrier was resolved.

For optional LLM wording, install `anthropic`, configure credentials for its SDK, and set `PATIENT_SIM_MODE=llm` in the process environment. See the patient simulator configuration for model and fallback details. [Patient simulator handoff](patient_simulator/README.md)

`population/` generates profiles and maintains the stochastic behavior policy. Raw survey data and generated profiles are excluded from version control. The bundled fixtures let you run the demo without either. [Population guide](population/README.md)

## macOS audio playback

Voice mode runs the text-based simulation with synchronous audio playback through macOS `say`. The patient and agent still exchange text. Full voice-to-voice testing would require an audio input and response path. Transcript timestamps record when messages are captured. With playback enabled, intervals between timestamps include audio and pauses, so they cannot be used as agent inference latency.

```bash
python run_simulation.py --list-voices
python run_simulation.py --mock --agent basic --voice
python run_simulation.py --mock --agent improved --voice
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

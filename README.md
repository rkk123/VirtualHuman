# VirtualHuman-as-a-Service

Give every AI agent a world of virtual users to practice with.

The demo compares two scripted diabetes clinical trial outreach agents using Maria, a fictional patient with transportation and cost concerns.

## Run locally

Use Python 3.9 or newer. The mock path uses the standard library and requires no credentials. If your system uses `python3`, substitute it for `python` below.

```bash
python run_simulation.py --mock --agent basic
python run_simulation.py --mock --agent improved
python -m unittest discover -s tests -v
```

Each command prints the mock conversation and evidence-based evaluation, then writes a uniquely named JSON artifact under `results/`. Each exchange contains an agent message and a patient reply, with UTC timestamps. The loop records the terminal patient reply and stops without requesting another agent message. Artifacts contain private patient debug in a separate `private` field. Use only the `transcript` field when sharing conversation text.

The evaluator reports `met`, `not_met`, or `unknown` with transcript quotes where supported. A detected critical safety or consent failure takes precedence over the overall result. Deterministic checks recognize scripted Maria dialogue and selected high-risk phrases. Synthetic evaluations demonstrate prototype behavior and do not establish clinical efficacy.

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

Svetlana's package can be passed as the patient module once it provides `start_patient_session`, `patient_reply`, and `end_patient_session`. The reply uses an utterance string, an ended flag, and JSON-compatible debug data. Elsa's connector will need `start()` to return the initial outreach, `send_message(message)` to return the next agent utterance, and `close()` to release resources. Live integration depends on confirming the ElevenLabs session and message interface and agreeing on the Studio integration.

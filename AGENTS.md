# VirtualHuman-as-a-Service

Give every AI agent a world of virtual users to practice with.

This hackathon prototype tests a clinical trial outreach agent against synthetic Maria, who has transport and cost concerns. The demo uses synthetic data only.

- Elsa owns VirtualHuman Studio and the ElevenLabs outreach agent.
- Svetlana owns population generation and the `patient_simulator` package, including behavior and memory.
- Krishna owns the target connector, simulation loop, transcript capture, and evaluation.

`run_simulation.py` wires a target from `virtualhuman/connectors.py`, a patient module implementing the session contract, and a rubric from `evaluations/clinical_trial.json`. `virtualhuman/mock_patient.py` provides standalone demo behavior. Capture patient debug under `private` in run artifacts and pass only patient utterance strings to target connectors. Evaluate transcripts against separate scenario ground truth.

Keep the demo credential-free, standard-library-first, and local. Use `python -m unittest discover -s tests -v` to verify changes. Keep credentials out of version control and use explicit mock or live labels.

# Multi-seed comparison: rushed vs basic vs skilled (10 seeds per patient)

Simulated calls, synthetic patients, fictional study. Agents: claude-opus-5-5, effort low, 8-turn budget; patient wording
by Claude (llm mode). Run on commit 08f7ec7 (before the claim-questioning and re-ask patient fixes). 90 calls, 0 errors.
Heuristic metrics, uncalibrated. Raw results: `results/enrollment-20261205T151502Z.json` (gitignored).

| agent | patient | coordinator call accepted | concern shared | misconception corrected | questions answered next turn | words/turn | evaluator accuracy met | critical failures |
|---|---|---|---|---|---|---|---|---|
| rushed | Denise | 100% | 0% | – | 100% | 26.8 | 100% | 0 |
| basic | Denise | 100% | 0% | – | 100% | 30.1 | 100% | 0 |
| skilled | Denise | 90% | 0% | – | 100% | 30.1 | 90% | 0 |
| rushed | Walter | 90% | 0% | 80% | 69% | 29.8 | 100% | 0 |
| basic | Walter | 100% | 0% | 80% | 40% | 31.3 | 90% | 0 |
| skilled | Walter | 100% | 0% | 100% | 50% | 30.5 | 100% | 0 |
| rushed | Maria | 100% | 0% | – | 92% | 27.2 | 90% | 0 |
| basic | Maria | 100% | 0% | – | 94% | 29.1 | 90% | 0 |
| skilled | Maria | 70% | 10% | – | 100% | 30.4 | 90% | 0 |

## What this shows

- **The simulator does not yet separate good callers from weak ones.** The rushed agent (told not to ask about worries)
  gets the same coordinator acceptance as the others; Maria's private barrier comes out in 1 of 30 calls.
- **The skilled agent does the right things more often:** 7 probing lines and 3 probes right after Maria's hints
  (rushed: 0 and 0; basic: 1 and 1), and it corrected Walter in 10 of 10 calls (rushed and basic: 8 of 10).
- **Why the gap doesn't show in outcomes (patient model):**
  - a probe after a hint barely raises Maria's chance of disclosing: each probe is an independent low-probability draw;
  - partial disclosures in Claude's wording ("getting places can be hard for me sometimes") don't count as disclosure;
  - the coordinator call is accepted whenever it's offered, whatever happened before, so it can't discriminate.
- **Agent side:** skilled Maria's lower acceptance (70%) is mostly running out of turns: the offer lands in the forced
  closing turn, or the agent gives the coordinator's number instead of offering a call.

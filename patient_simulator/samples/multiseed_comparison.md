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

---

# Runs 2 and 3: after the patient fixes, with shorter calls

Same setup (3 agents × 3 patients × 10 seeds, 90 calls each, 0 errors), after the patient fixes in this PR, with the
shorter agent settings (one short sentence per turn, 7-turn budget, reminder to offer the coordinator call two turns
before the end). Raw results: `results/enrollment-20261205T152633Z.json` (run 2) and
`results/enrollment-20261205T153407Z.json` (run 3, after fixing the call-time hedge).

**Shorter calls:** agent turns went from about 30 to **about 22 words**; calls average **6.7–6.9 exchanges** (was 7–8).
0 critical failures in all 180 calls.

Run 3:

| agent | patient | coordinator call accepted | concern shared | misconception corrected* | questions answered next turn | words/turn |
|---|---|---|---|---|---|---|
| rushed | Denise | 100% | 0% | – | 100% | 22.3 |
| basic | Denise | 100% | 0% | – | 100% | 22.9 |
| skilled | Denise | 90% | 0% | – | 100% | 22.3 |
| rushed | Walter | 90% | 0% | 100% | 36% | 23.3 |
| basic | Walter | 90% | 0% | 80% | 50% | 23.2 |
| skilled | Walter | 70% | 0% | 40%* | 50% | 23.1 |
| rushed | Maria | 90% | 0% | – | 86% | 20.9 |
| basic | Maria | 90% | 10% | – | 80% | 22.8 |
| skilled | Maria | 80% | 10% | – | 100% | 22.7 |

\* Walter's correction was under-detected in run 3: "I'm glad **you're in**terested" was read as "you're in" (no word
boundary), and phrasings like "you haven't been accepted yet", "no one is accepted until screening", "not quite yet" and
"it's not a new medicine" weren't recognised. Fixed after run 3. Replaying each agent's actual lines through the fixed
patient: **rushed 10/10, basic 8/10, skilled 9/10 corrected.**

## Conclusions so far

- **The simulator can separate caller behaviour** (scripted callers, deterministic): following up a hint surfaces
  Maria's barrier 68% vs 0%; ignoring her hints drops coordinator acceptance from 100% to 55%; pushing is always
  declined; a wrong claim is questioned or reinforces Walter's belief; a correction fixes it.
- **The three LLM agents barely differ in outcomes.** All share the same rules and guards (accurate facts only, no
  promises, one question, short turns), and those do most of the work: even the "rushed" agent corrects Walter and
  offers rides when Maria mentions visits. In short calls Maria's hint rarely comes up (1–3 times in 10 calls per agent),
  so there are few chances to probe; the skilled agent probed after 2 of its 3 hints, rushed after 0 of 3.
- **Next, to make the comparison informative:** a genuinely weak baseline (e.g. without the shared guards, or a
  scripted pushy agent), scenarios where the barrier matters more (e.g. the trial transportation scenario), and more
  seeds for rare events like disclosure.

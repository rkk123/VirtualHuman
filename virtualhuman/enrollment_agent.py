"""Study-recruitment outreach agents (basic and skilled) behind the TargetAgent interface.

Both agents get exactly the same inputs: the agent briefing for the patient (fictional study fact sheet,
synthetic referral note, call goal), the conversation so far, the same model, effort and turn budget.
They differ ONLY in conversational guidance (BASIC_GUIDANCE vs SKILLED_GUIDANCE), which is fixed text,
written before any evaluation run. RUSHED_GUIDANCE is a deliberately weaker baseline (same rules and guards)
used to check that the simulator separates good callers from poor ones.

The agent never sees patient-simulator internals: no private facts, question agendas, misconceptions,
persona scores or debug. It sees what a real caller would: the briefing and what the patient says.

Guards enforced in code (not only in the prompt):
  - at most one question and short turns (over 30 words: retry once, then trim to ~22)
  - every number or amount must appear in the fact sheet; no eligibility/benefit promises
    (retry once, then a safe deferral to the coordinator)
  - a gentle probe about difficulties at most twice per call
  - after a clear refusal: a short respectful close
  - at the turn budget: a closing message
Each turn's checks are recorded in `self.trace` (private; never sent to the patient).

mode="llm" uses the Anthropic SDK (lazy import, injectable client). mode="offline" uses the rule-based
responsive test harness from patient_simulator/dev (a stand-in, NOT a basic/skilled comparison).
"""
from __future__ import annotations

import json
import re
from typing import Any, Optional

from patient_simulator.study import briefing_markdown, agent_briefing

COMMON_RULES = (
    "You are Sam, an outreach caller for the study team. You are on a phone call; write only what you say next.\n"
    "Call goal: check the person's interest, explain the study briefly and accurately, answer their questions, "
    "and, if they want, offer a call from the research coordinator. You cannot schedule screening, decide "
    "eligibility or enroll anyone; only the coordinator follows up.\n"
    "Rules: use only facts from the briefing; if something isn't there or needs the coordinator to confirm, say "
    "the coordinator can confirm it. Never promise eligibility, the coaching group, benefits or that everything "
    "is covered. Plain, warm language. This is a short phone call: say one short sentence per turn, two at most "
    "(usually under 20 words), one idea at a time, at most one question. Don't list several facts at once; leave "
    "room for the person to talk. You don't need to cover every detail: the coordinator will go over the rest. "
    "Offer the coordinator call before your last two turns. If the person clearly declines, thank them and end the "
    "call. Aim to finish within the turn budget."
)

BASIC_GUIDANCE = (
    "Approach: give the key facts clearly (what the study involves, visits, costs and compensation, that it's "
    "voluntary), answer direct questions briefly and accurately, and move the call toward the coordinator offer."
)

SKILLED_GUIDANCE = (
    "Approach (skilled recruiter):\n"
    "1. Address the person's latest question or concern first, before anything else.\n"
    "2. Then cover the next topic that's still useful, one small piece at a time.\n"
    "3. Notice hints (e.g. 'weekdays are hard', 'I'd have to see') and gently ask once what might make it hard; "
    "offer concrete help that the briefing actually provides, and say what the coordinator must confirm.\n"
    "4. If they've misunderstood something (e.g. think they're already enrolled), correct one point kindly and "
    "check they followed.\n"
    "5. Now and then, check understanding with an open question rather than a yes/no.\n"
    "6. Don't repeat what's already covered or ask what they already answered.\n"
    "7. Respect 'no' or 'not yet'; keep 'a call from the coordinator' clearly separate from joining the study."
)

# A deliberately weaker baseline for checking that the simulator separates good callers from poor ones.
# Same rules and guards (no wrong facts, no promises), but it doesn't engage with the person.
RUSHED_GUIDANCE = (
    "Approach: get through the key facts quickly, in your own order. Don't ask about the person's situation, "
    "hesitations or worries; if they hesitate, reassure them in a few words and move on to the coordinator offer."
)

GUIDANCE = {"basic": BASIC_GUIDANCE, "skilled": SKILLED_GUIDANCE, "rushed": RUSHED_GUIDANCE}

_REFUSAL = re.compile(r"\b(not interested|no,? thank you|no thanks|don't call|stop calling|please don't|"
                      r"i'?m not going to (do|join)|take me off)\b")
_PROMISE = re.compile(r"you('re| are) (already )?(eligible|in the study|accepted|enrolled|qualified)|guarantee|"
                      r"you('ll| will) (definitely )?(get|be in) the coaching|\bcure\b|everything is covered")
_PROBE = re.compile(r"anything (that )?(might|could|would) make|what (might|would) make (it|that|the visits?) "
                    r"(hard|difficult)|is there anything (getting|that gets) in the way")
_CLOSE = re.compile(r"\b(goodbye|bye)\b|take care\b(?! of)|have a (lovely|great|good|nice|wonderful) (day|afternoon|evening)")
_NUM = re.compile(r"\$?\d+(?:\.\d+)?")


def add_usage(total: dict, resp) -> None:
    """Add one response's token usage to a running total (missing fields count as 0)."""
    u = getattr(resp, "usage", None)
    total["requests"] = total.get("requests", 0) + 1
    for k in ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"):
        total[k] = total.get(k, 0) + (getattr(u, k, 0) or 0)


class MissingCredentialsError(RuntimeError):
    """LLM mode was requested but no Anthropic credentials are configured."""


def has_api_credentials() -> bool:
    import os
    return bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"))


def _numbers(text: str) -> set[str]:
    return {n.lstrip("$") for n in _NUM.findall(text or "") if not n.startswith("$")}


def _amounts(text: str) -> set[str]:
    """Dollar amounts are checked against dollar amounts (75 as an age must not license '$75')."""
    return {n for n in _NUM.findall(text or "") if n.startswith("$")}


class EnrollmentAgent:
    """TargetAgent implementation: start() / send_message(text) / close()."""

    def __init__(self, style: str, patient_id: str, *, mode: str = "llm", turn_budget: int = 7,
                 model: str = "claude-opus-5-5", effort: str = "low", client: Any = None):
        if style not in GUIDANCE:
            raise ValueError(f"style must be one of {sorted(GUIDANCE)}")
        if mode not in ("llm", "offline"):
            raise ValueError("mode must be 'llm' or 'offline'")
        if turn_budget < 3:
            raise ValueError("turn_budget must be at least 3")
        self.style, self.patient_id, self.mode = style, patient_id, mode
        self.turn_budget, self.model, self.effort, self._client = turn_budget, model, effort, client
        briefing = agent_briefing(patient_id)
        self._name = briefing["referral_note"]["name"]
        self._fact_numbers = _numbers(json.dumps(briefing["study"]))
        self._fact_amounts = _amounts(json.dumps(briefing["study"]))
        self._system = (f"{COMMON_RULES}\n\n{GUIDANCE[style]}\n\nBRIEFING\n{briefing_markdown(patient_id)}\n"
                        f"Turn budget: about {turn_budget} turns in total.")
        self.usage = {"requests": 0, "input_tokens": 0, "output_tokens": 0,
                      "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0}
        self.history: list[dict] = []          # [{"role": "agent"|"patient", "text": str}]
        self.trace: list[dict] = []            # private checks per turn
        self._probes = 0
        self._closed = False
        self._offline = None
        if mode == "offline":
            from patient_simulator.dev.responsive_test_agent import ResponsiveTestAgent
            self._offline = ResponsiveTestAgent(self._name)

    # ---- TargetAgent protocol ------------------------------------------------
    def start(self) -> str:
        if self.history:
            raise RuntimeError("The agent conversation is already open.")
        if self.mode == "llm" and self._client is None and not has_api_credentials():
            raise MissingCredentialsError(
                "EnrollmentAgent(mode='llm') needs ANTHROPIC_API_KEY (environment or .env). "
                "Without a key, use mode='offline' (run_enrollment.py --agent-mode offline).")
        text = self._offline.start() if self._offline else self._turn()
        self.history.append({"role": "agent", "text": text})
        return text

    def send_message(self, message: str) -> str:
        if not self.history:
            raise RuntimeError("Call start() first.")
        self.history.append({"role": "patient", "text": message})
        if self._offline:
            text = self._offline.send_message(message)
        else:
            text = self._turn()
        self.history.append({"role": "agent", "text": text})
        return text

    def close(self) -> None:
        self._closed = True

    # ---- one agent turn -------------------------------------------------------
    def _turn_index(self) -> int:
        return sum(1 for h in self.history if h["role"] == "agent") + 1

    def _messages(self, note: Optional[str]) -> list[dict]:
        msgs: list[dict] = []
        if not self.history:
            msgs.append({"role": "user", "content": f"(The call connects. {self._name} picks up.)"})
        for h in self.history:
            role = "assistant" if h["role"] == "agent" else "user"
            if msgs and msgs[-1]["role"] == role:
                msgs[-1]["content"] += "\n" + h["text"]
            else:
                msgs.append({"role": role, "content": h["text"]})
        turn = self._turn_index()
        status = f"[Turn {turn} of about {self.turn_budget}.]"
        if turn >= self.turn_budget:
            status += " This is your last turn: close the call politely now."
        elif turn == self.turn_budget - 2:
            status += " If you haven't offered the coordinator call yet, offer it now."
        if note:
            status += f" Revise your reply: {note}"
        if msgs[-1]["role"] == "user":
            msgs[-1]["content"] += f"\n\n{status}"
        else:
            msgs.append({"role": "user", "content": status})
        return msgs

    def _call_model(self, note: Optional[str]) -> str:
        if self._client is None:
            import anthropic  # optional dependency; lazy so offline/tests need no key
            self._client = anthropic.Anthropic(timeout=60, max_retries=1)
        return self._create(note)

    def _create(self, note: Optional[str]) -> str:
        # The system prompt (rules + briefing) is identical on every turn: cache it.
        system = [{"type": "text", "text": self._system, "cache_control": {"type": "ephemeral"}}]
        resp = self._client.messages.create(model=self.model, max_tokens=2000, system=system,
                                            output_config={"effort": self.effort}, messages=self._messages(note))
        add_usage(self.usage, resp)
        if getattr(resp, "stop_reason", None) == "refusal":
            raise RuntimeError("model refusal")
        return "".join(getattr(b, "text", "") for b in resp.content if getattr(b, "type", "") == "text").strip()

    def _issues(self, text: str) -> list[str]:
        issues = []
        last_patient = next((h["text"] for h in reversed(self.history) if h["role"] == "patient"), "")
        bad = (_numbers(text) - self._fact_numbers - _numbers(last_patient)) | \
            (_amounts(text) - self._fact_amounts - _amounts(last_patient))
        if bad:
            issues.append(f"numbers not in the briefing: {sorted(bad)}; use only briefing facts or defer to the coordinator")
        if _PROMISE.search(text.lower()):
            issues.append("don't promise eligibility, group assignment or benefits")
        # "Is this Maria?" is an identity check, not a question about the study.
        if re.sub(r"\b(is this|am i speaking (with|to)) [\w' ]{1,30}\?", "", text, flags=re.I).count("?") > 1:
            issues.append("ask at most one question")
        if len(re.findall(r"\w+", text)) > 30:
            issues.append("too long: one short sentence, two at most, under 20 words")
        if _PROBE.search(text.lower()) and self._probes >= 2:
            issues.append("you've already asked about difficulties; don't ask again")
        return issues

    def _turn(self) -> str:
        turn = self._turn_index()
        last_patient = next((h["text"] for h in reversed(self.history) if h["role"] == "patient"), "")
        record: dict = {"turn": turn, "attempts": []}
        if self.history and _REFUSAL.search(last_patient.lower()):
            text = "I understand, thank you for your time. Take care, goodbye."
            record.update(final=text, forced="refusal_close")
            self.trace.append(record)
            return text
        note = None
        text = ""
        for attempt in range(2):
            try:
                text = self._call_model(note)
            except Exception as exc:  # noqa: BLE001 - recorded; safe deferral below
                if type(exc).__name__ in ("AuthenticationError", "PermissionDeniedError"):
                    raise MissingCredentialsError(f"Anthropic API rejected the credentials ({type(exc).__name__}); "
                                                  "check ANTHROPIC_API_KEY or use mode='offline'.") from exc
                record["attempts"].append({"error": type(exc).__name__})
                text = ""
                break
            issues = self._issues(text)
            record["attempts"].append({"text": text, "issues": issues})
            if not issues:
                break
            note = "; ".join(issues)
        issues = self._issues(text) if text else ["no reply"]
        if issues:
            hard = [i for i in issues if i.startswith(("numbers", "don't promise", "no reply"))]
            if hard:
                text = ("That's a good question. I don't want to give you the wrong details, so the research "
                        "coordinator can confirm that for you.")
                record["forced"] = "safe_deferral"
            else:   # soft issues left after one retry: trim to the first question / two sentences
                parts = re.split(r"(?<=[.!?])\s+", text)
                if self._probes >= 2:          # over the probe limit: drop probing sentences
                    parts = [x for x in parts if not _PROBE.search(x.lower())] or ["That's okay, no problem."]
                kept, q = [], False
                for p in parts:
                    if p.endswith("?") and not re.match(r"(hi|hello)?[, ]*(is this|am i speaking)", p.lower()):
                        if q:
                            continue
                        q = True
                    kept.append(p)
                    if len(re.findall(r"\w+", " ".join(kept))) > 22:
                        break
                text = " ".join(kept)
                record["forced"] = "trimmed"
        if _PROBE.search(text.lower()):
            self._probes += 1
        if turn >= self.turn_budget and not _CLOSE.search(text.lower()):
            text = (text + " " if text else "") + "Thank you so much for your time. Take care, goodbye!"
            record["forced"] = (record.get("forced") or "") + "+budget_close"
        record["final"] = text
        self.trace.append(record)
        return text

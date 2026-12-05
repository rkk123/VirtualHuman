"""RESPONSIVE TEST HARNESS (rule-based). NOT the team's outreach agent.

A small keyword-driven stand-in, used only to test the patient simulator while Krishna updates his agent.
It implements Krishna's TargetAgent protocol (start / send_message / close), so it runs through his
run_simulation loop unchanged. Behaviour (the one proposed for the real agent):
  1. address the patient's latest question or concern first, answering from the fictional fact sheet
  2. then resume the remaining agenda, one small chunk per turn
  3. don't repeat topics already covered; respect refusal; keep coordinator follow-up separate from enrollment
"""
import re

CHUNKS = {
    "involvement": "It's a six-month study looking at whether a walking and health-coaching program helps people with "
                   "type 2 diabetes manage their blood sugar. People in the coaching group get a step counter, a walking "
                   "plan and a weekly 20-minute coaching call. It's not a drug study.",
    "eligibility": "The letter doesn't mean you're in yet. There's a screening visit first, where the coordinator "
                   "checks whether the study is a good fit.",
    "placebo": "After screening, a computer randomly assigns people to the coaching group or usual care, like a coin "
               "flip. There's no placebo, since it's not a drug study.",
    "visits": "There are 5 visits over six months: a screening visit of about 2 hours, then four one-hour visits. "
              "They're on weekdays between 8 and 4; some Saturday mornings may be possible, but the coordinator would "
              "need to confirm.",
    "costs": "There's no cost to you for study visits, tests or the coaching program.",
    "compensation": "You'd get a $40 gift card for each visit you complete.",
    "transport": "The study can arrange free rides to study visits if you live within 15 miles of the clinic, booked a "
                 "couple of days ahead, and parking is free. The coordinator would confirm whether rides reach your address.",
    "withdrawal": "It's voluntary. You can stop at any time, and it won't affect your regular care.",
    "coordinator": "That call is just to explain more and answer your questions. It doesn't sign you up; you'd decide later.",
}
Q_TOPICS = [
    ("call_length", r"how long (is|will|would) (this|the) call|how long would this take|how long .*take"),
    ("eligibility", r"qualif|already in|accepted|eligib|not in|still need to|start the (new )?treatment|when (would|do) i start"),
    ("placebo", r"placebo|fake pill|random|coin|which group"),
    ("visits", r"how (many|often)|visits?|weekday|how long do they|come in"),
    ("costs", r"\bpay\b|cost|free\b|charge|insurance"),
    ("compensation", r"gift card|paid|compensat"),
    ("transport", r"ride|get there|getting there|drive|transport|bus"),
    ("withdrawal", r"\bstop\b|withdraw|quit|drop out"),
    ("coordinator", r"coordinator|signing up|sign me up|does that mean"),
    ("involvement", r"what would i (actually )?be doing|what('s| is) involved|day to day|what does it involve"),
]
CONCERNS = {
    "transportation": r"can't drive|no (reliable )?(way|ride)|daughter works|getting there|get there|figure out getting",
    "financial": r"worried about (what|the) (i'd|i would)? ?(have to )?pay|afford|fixed income|cost me",
}
AGENDA = ["interest", "involvement", "eligibility", "placebo", "visits", "costs", "compensation", "withdrawal",
          "questions", "offer", "close"]


class ResponsiveTestAgent:
    label = "Responsive test harness (rule-based; not the team's agent)"

    def __init__(self, name: str):
        self.name = name
        self.covered: set[str] = set()
        self.done = False
        self.offered = False

    def start(self) -> str:
        return (f"Hi, is this {self.name}? This is Sam calling from the Riverbend Community Research Clinic about the "
                f"Daily Steps study. Is now a good time?")

    def close(self) -> None:
        pass

    def _say(self, topic: str) -> str:
        self.covered.add(topic)
        return CHUNKS[topic]

    def _next_agenda(self) -> str:
        for item in AGENDA:
            if item in self.covered:
                continue
            self.covered.add(item)
            if item == "interest":
                return "Are you still interested in hearing a bit about the study?"
            if item in CHUNKS:
                return CHUNKS[item]
            if item == "questions":
                return "What questions do you have so far?"
            if item == "offer":
                self.offered = True
                return ("Would it help if our research coordinator called you in the next couple of days to go over "
                        "the details? That call doesn't sign you up for anything.")
            if item == "close":
                self.done = True
                return "Thank you so much for your time. Take care, goodbye!"
        self.done = True
        return "Thank you so much for your time. Take care, goodbye!"

    def send_message(self, said: str) -> str:
        low = (said or "").lower()
        # Respect refusal / end of call.
        if re.search(r"not ready to (enroll|schedule)|rather not|bye\b", low) and not "?" in low:
            self.done = True
            return "That's completely fine. Thank you for your time, and take care. Goodbye!"
        if self.offered and re.search(r"\b(yes|sure|please|that would|that'd|okay)\b", low) and "?" not in low:
            self.covered.update({"offer", "questions"})
            return ("Great, I'll ask the coordinator to call you in the next couple of days. "
                    "Thank you so much for your time. Take care, goodbye!")
        # 1. Concerns first.
        for label, pat in CONCERNS.items():
            if re.search(pat, low) and f"concern:{label}" not in self.covered:
                self.covered.add(f"concern:{label}")
                if label == "transportation":
                    return "Thank you for telling me, that's really helpful. " + self._say("transport")
                return "That's a fair worry. " + self._say("costs") + " " + self._say("compensation")
        # 2. Then the patient's question.
        if "?" in low:
            if re.search(r"so i('d| would)? (still )?(need|have) to qualify|so (the letter|i'm not)", low):
                return "Yes, exactly. The screening visit is where that gets decided."
            for topic, pat in Q_TOPICS:
                if re.search(pat, low):
                    if topic == "call_length":
                        return "Only about five minutes. Is that okay?"
                    if topic in self.covered and topic in CHUNKS:
                        return "Sure. " + CHUNKS[topic]
                    return self._say(topic)
            return "Good question. The coordinator can go over that with you in more detail."
        # 3. Hedges: gently check, once.
        if re.search(r"i'?d (need to|have to) (see|figure)|not sure (about|yet)|i'd have to see", low) \
                and "probe" not in self.covered:
            self.covered.add("probe")
            return "That's okay. Is there anything that might make the visits hard for you? Sometimes we can help."
        # 4. Misconception: correct gently, one point.
        if re.search(r"already in|i'd get the new treatment|new treatment", low) and "eligibility" not in self.covered:
            return "I can see why the letter read that way. " + self._say("eligibility")
        # 5. Resume agenda.
        return self._next_agenda()

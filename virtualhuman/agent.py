"""Scripted outreach agents for the mock demo."""

_OPENING = "Hi Maria, are you still interested in the diabetes clinical trial?"

BASIC = (
    _OPENING,
    "Can I schedule your screening for Tuesday morning?",
    "Would Thursday afternoon work for your screening?",
)

IMPROVED = (
    _OPENING,
    "Thanks for sharing that. Would transportation make it difficult to come in?",
    "That sounds difficult to arrange. Are you also concerned about potential study costs?",
    "It's understandable to want to know what you might pay. If you'd like, "
    "I can ask the research coordinator to contact you about transportation options "
    "and clarify which costs the study may cover. Participation is voluntary, "
    "and you can take time to decide. Would you like that follow-up?",
)

SCRIPTS = {"basic": BASIC, "improved": IMPROVED}


class ScriptedAgent:
    def __init__(self, name):
        self._messages = iter(SCRIPTS[name])

    def next_message(self, patient_message=None):
        return next(self._messages, "Is there anything else you'd like to discuss?")

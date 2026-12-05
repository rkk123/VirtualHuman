import io
import json
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, call, patch

import run_simulation as cli
from virtualhuman import mock_patient
from virtualhuman.connectors import MockConnector
from virtualhuman.simulator import run_simulation
from virtualhuman.voice import MacOSVoice, SAY


LISTING = (
    "Alex                 en_US    # Hello! My name is Alex.\n"
    "Zoe (Premium)        en_US    # Hello! My name is Zoe.\n"
    "Ava (Premium)        en_US    # Hello! My name is Ava.\n"
    "Eddy (English (US)) en_US    # Hello! My name is Eddy.\n"
)


class VoiceTests(unittest.TestCase):
    def setUp(self):
        self.enter_patch(patch("virtualhuman.voice.sys.platform", "darwin"))
        self.say = self.enter_patch(patch("virtualhuman.voice.subprocess.run"))
        self.sleep = self.enter_patch(patch("virtualhuman.voice.sleep"))
        self.say.return_value = subprocess.CompletedProcess([SAY], 0, stdout=LISTING)

    def enter_patch(self, patcher):
        self.addCleanup(patcher.stop)
        return patcher.start()

    def assert_speech(self, invocation, args, text):
        self.assertEqual(invocation, call(
            [SAY, *args], input=text, shell=False, check=True, text=True,
            encoding="utf-8", capture_output=True,
        ))

    def test_default_roles_rates_and_synchronous_pause(self):
        voice = MacOSVoice()
        voice.speak("agent", "Hello")
        voice.speak("patient", "I'm interested")
        self.assert_speech(self.say.call_args_list[1], ["-r", "175", "-f", "-", "-v", "Alex"], "Hello")
        self.assert_speech(self.say.call_args_list[2], ["-r", "155", "-f", "-"], "I'm interested")
        self.assertEqual(self.sleep.call_args_list, [call(0.5), call(0.5)])

    def test_custom_names_and_rates_keep_original_text_on_stdin(self):
        voice = MacOSVoice(
            patient_voice="Zoe (Premium)", agent_voice="Ava (Premium)",
            patient_rate=143, agent_rate=192, turn_pause=0,
        )
        utterance = "-v Other voice; leave this alone.\nNext line."
        voice.speak("patient", utterance)
        voice.speak("agent", "Thanks")
        self.assert_speech(
            self.say.call_args_list[1], ["-r", "143", "-f", "-", "-v", "Zoe (Premium)"], utterance
        )
        self.assert_speech(
            self.say.call_args_list[2], ["-r", "192", "-f", "-", "-v", "Ava (Premium)"], "Thanks"
        )
        self.sleep.assert_not_called()

    def test_unavailable_voice_falls_back_and_explicit_default_has_no_warning(self):
        self.say.return_value.stdout = "Other Voice          en_US    # Hello.\n"
        warnings = io.StringIO()
        with redirect_stderr(warnings):
            voice = MacOSVoice(patient_voice="default")
            voice.speak("agent", "Hello")
            voice.speak("patient", "Hi")
        self.assertIn("Agent voice 'Alex' is unavailable", warnings.getvalue())
        self.assertNotIn("Patient voice", warnings.getvalue())
        self.assert_speech(self.say.call_args_list[1], ["-r", "175", "-f", "-"], "Hello")
        self.assert_speech(self.say.call_args_list[2], ["-r", "155", "-f", "-"], "Hi")

    def test_missing_say_disables_playback(self):
        self.say.side_effect = FileNotFoundError()
        warnings = io.StringIO()
        with redirect_stderr(warnings):
            voice = MacOSVoice()
            voice.speak("agent", "Hello")
        self.say.assert_called_once()
        self.assertIn("Could not list macOS voices", warnings.getvalue())
        self.sleep.assert_not_called()

    def test_other_platform_never_runs_say(self):
        with patch("virtualhuman.voice.sys.platform", "linux"), redirect_stderr(io.StringIO()):
            voice = MacOSVoice()
            voice.speak("agent", "Hello")
        self.say.assert_not_called()

    def test_final_reply_plays_before_cleanup_and_only_utterances_reach_say(self):
        events = []
        patient = Mock(wraps=mock_patient)
        target = Mock(wraps=MockConnector("improved"))

        def run_say(args, **kwargs):
            if "input" in kwargs:
                events.append(("speech", kwargs["input"]))
            return self.say.return_value

        def reply(**kwargs):
            events.append(("reply", kwargs["agent_message"]))
            response = mock_patient.patient_reply(**kwargs)
            response["debug"]["secret"] = "PRIVATE EVALUATION METADATA"
            return response

        def end(sid):
            events.append(("end",))
            mock_patient.end_patient_session(sid)

        self.say.side_effect = run_say
        self.sleep.side_effect = lambda pause: events.append(("pause", pause))
        patient.patient_reply.side_effect = reply
        patient.end_patient_session.side_effect = end
        voice = MacOSVoice()
        result = run_simulation(
            target, patient, patient_id="patient_003", scenario_id="trial_transportation_barrier",
            mode="mock", on_utterance=voice.speak,
        )

        expected = []
        for row in result["transcript"]:
            message = row["utterance"]
            expected.extend([("speech", message), ("pause", 0.5)])
            if row["role"] == "agent":
                expected.append(("reply", message))
        self.assertEqual(events, [*expected, ("end",)])
        self.assertEqual(result["stop_reason"], "patient_ended")
        self.assertIn("PRIVATE EVALUATION METADATA", str(result["private"]))
        self.assertNotIn("PRIVATE EVALUATION METADATA", str(self.say.call_args_list))
        target.close.assert_called_once()

    def run_cli(self, *options):
        with TemporaryDirectory() as directory, redirect_stdout(io.StringIO()) as output:
            root = Path(directory)
            with patch.object(cli, "ROOT", root), patch.object(sys, "argv", ["run_simulation.py", *options]):
                if "--list-voices" not in options:
                    (root / "evaluations").mkdir()
                    scenario_path = Path(__file__).resolve().parents[1] / "evaluations" / "clinical_trial.json"
                    (root / "evaluations" / scenario_path.name).write_bytes(scenario_path.read_bytes())
                cli.main()
            paths = list((root / "results").glob("*.json"))
            result = json.loads(paths[0].read_text()) if paths else None
            return output.getvalue(), result

    def test_cli_without_voice_does_not_invoke_say(self):
        output, result = self.run_cli("--mock", "--agent", "basic")
        self.say.assert_not_called()
        self.assertEqual(output.count("Patient:"), 3)
        self.assertEqual(result["evaluation"]["overall"], "not_met")

    def test_playback_failure_leaves_conversation_and_evaluation_unchanged(self):
        self.say.side_effect = [
            self.say.return_value, subprocess.CalledProcessError(1, [SAY]),
        ]
        warnings = io.StringIO()
        with redirect_stderr(warnings):
            output, with_voice = self.run_cli("--mock", "--agent", "improved", "--voice")
        _, without_voice = self.run_cli("--mock", "--agent", "improved")
        self.assertIn("Continuing in text mode", warnings.getvalue())
        self.assertEqual(self.say.call_count, 2)
        self.sleep.assert_not_called()
        self.assertEqual(output.count("Patient:"), 4)
        for result in (with_voice, without_voice):
            for row in result["transcript"]:
                row.pop("timestamp")
        self.assertEqual(with_voice, without_voice)

    def test_cli_prints_and_flushes_each_utterance_before_say(self):
        printed = self.enter_patch(patch("run_simulation.print", create=True))

        def run_say(args, **kwargs):
            if "input" in kwargs:
                printed.assert_called_with(
                    f"{'Agent' if '-v' in args else 'Patient'}: {kwargs['input']}", flush=True
                )
            return self.say.return_value

        self.say.side_effect = run_say
        _, result = self.run_cli("--mock", "--agent", "basic", "--voice")
        self.assertEqual(self.say.call_count, 1 + len(result["transcript"]))

    def test_list_voices_exits_without_simulation(self):
        output, result = self.run_cli("--list-voices")
        self.assertEqual(output, LISTING)
        self.assertIsNone(result)
        self.assertEqual(self.say.call_args.args[0], [SAY, "-v", "?"])
        self.say.assert_called_once()

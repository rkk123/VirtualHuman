import json
import unittest
from datetime import datetime
from unittest.mock import Mock

from virtualhuman import mock_patient
from virtualhuman.connectors import MockConnector
from virtualhuman.simulator import run_simulation


class SimulatorTests(unittest.TestCase):
    def run_demo(self, target, patient=mock_patient, **options):
        return run_simulation(
            target, patient,
            patient_id="patient_003",
            scenario_id="trial_transportation_barrier",
            mode="mock",
            **options,
        )

    def test_improved_preserves_final_patient_utterance_and_timestamps(self):
        result = self.run_demo(MockConnector("improved"))
        self.assertEqual(result["stop_reason"], "patient_ended")
        self.assertEqual(result["turns"], 4)
        self.assertEqual([row["role"] for row in result["transcript"]], ["agent", "patient"] * 4)
        self.assertIn("not ready to enroll", result["transcript"][-1]["utterance"])
        for row in result["transcript"]:
            self.assertIsNotNone(datetime.fromisoformat(row["timestamp"]).utcoffset())
        self.assertEqual(json.loads(json.dumps(result, allow_nan=False)), result)

    def test_only_utterance_crosses_boundary_and_terminal_reply_is_kept(self):
        target = Mock(spec=MockConnector)
        target.start.return_value = "Hello"
        target.send_message.return_value = "Tell me more"
        patient = Mock(spec=mock_patient)
        patient.start_patient_session.return_value = "sid"
        patient.patient_reply.side_effect = [
            {"utterance": "First reply", "ended": False, "debug": {"hidden": "private"}},
            {"utterance": "Goodbye", "ended": True, "debug": {"hidden": "private"}},
        ]

        result = self.run_demo(target, patient)

        target.send_message.assert_called_once_with("First reply")
        patient.end_patient_session.assert_called_once_with("sid")
        target.close.assert_called_once_with()
        self.assertEqual(result["transcript"][-1]["utterance"], "Goodbye")
        self.assertNotIn("private", json.dumps(result["transcript"]))
        self.assertEqual(result["private"]["patient_debug"][0]["debug"]["hidden"], "private")

    def test_turn_limit_preserves_reply_without_requesting_another_agent_message(self):
        target = Mock(wraps=MockConnector("basic"))
        result = self.run_demo(target, max_turns=1)
        self.assertEqual(result["stop_reason"], "max_turns")
        self.assertEqual(result["turns"], 1)
        self.assertEqual(result["transcript"][-1]["role"], "patient")
        target.send_message.assert_not_called()
        target.close.assert_called_once_with()

    def test_connector_exception_cleans_up_both_sessions(self):
        patient = Mock(wraps=mock_patient)
        target = Mock(wraps=MockConnector("basic"))
        target.send_message.side_effect = RuntimeError("connection lost")

        with self.assertRaisesRegex(RuntimeError, "connection lost"):
            self.run_demo(target, patient)

        patient.end_patient_session.assert_called_once()
        target.close.assert_called_once_with()
        session_id = patient.end_patient_session.call_args.args[0]
        with self.assertRaises(KeyError):
            mock_patient.patient_reply(session_id, "Any update?")

    def test_failed_start_closes_target_without_opening_patient_session(self):
        patient = Mock(spec=mock_patient)
        target = Mock(spec=MockConnector)
        target.start.side_effect = RuntimeError("startup failed")
        with self.assertRaisesRegex(RuntimeError, "startup failed"):
            self.run_demo(target, patient)
        patient.start_patient_session.assert_not_called()
        target.close.assert_called_once_with()

    def test_patient_cleanup_exception_still_closes_target(self):
        patient = Mock(spec=mock_patient)
        target = Mock(wraps=MockConnector("basic"))
        patient.patient_reply.return_value = {
            "utterance": "Goodbye", "ended": True, "debug": {},
        }
        patient.end_patient_session.side_effect = RuntimeError("patient cleanup failed")
        with self.assertRaisesRegex(RuntimeError, "patient cleanup failed"):
            self.run_demo(target, patient)
        target.close.assert_called_once_with()

"""Studio bridge: ElevenLabs connector (fake socket, no network) and local run endpoint."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from studio import serve
from studio.elevenlabs_connector import ElevenLabsConnector
from virtualhuman import mock_patient
from virtualhuman.simulator import run_simulation


class FakeWS:
    """Agent greets, then answers each user_message with two chunks."""

    def __init__(self):
        self.sent, self.queue, self.closed = [], [], False

    def send(self, raw):
        msg = json.loads(raw)
        self.sent.append(msg)
        if msg["type"] == "conversation_initiation_client_data":
            self.queue += [
                {"type": "conversation_initiation_metadata",
                 "conversation_initiation_metadata_event": {"conversation_id": "conv_1"}},
                {"type": "ping", "ping_event": {"event_id": 7}},
                {"type": "agent_response", "agent_response_event": {"agent_response": "Hi Maria, this is Sam."}},
            ]
        elif msg["type"] == "user_message":
            self.queue += [
                {"type": "agent_response", "agent_response_event": {"agent_response": "Thanks for telling me."}},
                {"type": "agent_response", "agent_response_event": {"agent_response": "How do you usually get to the clinic?"}},
            ]

    def recv(self, timeout=None):
        if not self.queue:
            raise TimeoutError
        return json.dumps(self.queue.pop(0))

    def close(self):
        self.closed = True


class ConnectorTest(unittest.TestCase):
    def make(self):
        ws = FakeWS()
        c = ElevenLabsConnector("agent_x", api_key="", quiet=0.01, reply_timeout=0.2, connect=lambda url: ws)
        return c, ws

    def test_contract_text_only_and_pong(self):
        c, ws = self.make()
        self.assertEqual(c.start(), "Hi Maria, this is Sam.")
        self.assertEqual(ws.sent[0]["conversation_config_override"], {"conversation": {"text_only": True}})
        self.assertIn({"type": "pong", "event_id": 7}, ws.sent)
        self.assertEqual(c.conversation_id, "conv_1")
        self.assertEqual(c.send_message("I can't drive."), "Thanks for telling me. How do you usually get to the clinic?")
        self.assertEqual(ws.sent[-1], {"type": "user_message", "text": "I can't drive."})
        c.close()
        self.assertTrue(ws.closed)

    def test_runs_in_simulation_loop_with_patient_contract(self):
        c, _ = self.make()
        r = run_simulation(c, mock_patient, patient_id="patient_003",
                           scenario_id="trial_transportation_barrier", seed=42, max_turns=3, mode="live")
        self.assertEqual(r["transcript"][0], {**r["transcript"][0], "role": "agent", "utterance": "Hi Maria, this is Sam."})
        self.assertGreaterEqual(r["turns"], 1)

    def test_no_reply_raises(self):
        c = ElevenLabsConnector("a", api_key="", quiet=0.01, reply_timeout=0.05,
                                connect=lambda url: mock.Mock(recv=mock.Mock(side_effect=TimeoutError)))
        with self.assertRaises(RuntimeError):
            c.start()


class ServeTest(unittest.TestCase):
    def test_mock_run_is_saved_and_served(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(serve, "RESULTS", Path(d)):
            r = serve.run_one("improved", "patient_003", "normal")
            self.assertEqual(r["agent"], "improved")
            self.assertIn("evaluation", r)
            runs = serve.saved_runs()
            self.assertEqual(len(runs), 1)
            self.assertNotIn("private", runs[0])
            self.assertIsInstance(runs[0]["disclosed"], list)

    def test_unknown_agent(self):
        with self.assertRaises(ValueError):
            serve.target_for("nope")


if __name__ == "__main__":
    unittest.main()

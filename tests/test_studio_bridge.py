"""Studio bridge: ElevenLabs connector (fake socket, no network) and local run endpoint."""

import json
from io import BytesIO
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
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
    def run_saved(self, *args):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(serve, "RESULTS", Path(d)):
            r = serve.run_one(*args)
            files = list(Path(d).glob("*.json"))
            runs = serve.saved_runs()
        self.assertEqual(len(files), 1)
        self.assertEqual(len(runs), 1)
        self.assertNotIn("private", runs[0])
        self.assertIsInstance(runs[0]["disclosed"], list)
        return r, files[0].name

    def test_scripted_run_matches_run_simulation_shape(self):
        r, name = self.run_saved("improved", "patient_003", "trial_transportation_barrier")
        self.assertEqual(r["agent"], "improved")
        self.assertEqual((r["patient_id"], r["scenario_id"]), ("patient_003", "trial_transportation_barrier"))
        self.assertIn("patient_debug", r["private"])
        self.assertIn("overall", r["evaluation"])
        self.assertIn("patient_generation_mode", r)
        self.assertTrue(name.endswith(".json") and "-improved-" in name)

    def test_responsive_recruitment_run(self):
        r, _ = self.run_saved("responsive", "patient_003", "study_recruitment")
        self.assertEqual(r["scenario_id"], "study_recruitment")
        self.assertEqual(r["mode"], "mock")
        self.assertIn("study_id", r["study"])
        self.assertEqual(r["max_turns"], 12)
        self.assertGreater(len(r["transcript"]), 2)
        self.assertIn("evaluation", r)

    def post_run(self, **payload):
        request = object.__new__(serve.Handler)
        body = json.dumps(payload).encode()
        request.path = "/api/run"
        request.headers = {"Content-Length": str(len(body))}
        request.rfile = BytesIO(body)
        request._json = mock.Mock()
        request.do_POST()
        return request._json.call_args

    def test_voice_request_speaks_only_transcript_in_order_and_saves_evaluation(self):
        listing = SimpleNamespace(stdout="Daniel en_GB # Hello\nZoe (Premium) en_US # Hello\n")
        with tempfile.TemporaryDirectory() as directory, \
                mock.patch.object(serve, "RESULTS", Path(directory)), \
                mock.patch("virtualhuman.voice.sys.platform", "darwin"), \
                mock.patch("virtualhuman.voice.subprocess.run", return_value=listing) as say, \
                mock.patch("studio.playback.TURN_PAUSE", 0), \
                mock.patch("studio.playback.subprocess.Popen") as player:
            spoken = []

            def play(command, *, stdin, **kwargs):
                spoken.append((command, stdin.read().decode()))
                return mock.Mock(**{"wait.return_value": 0, "poll.return_value": 0})

            player.side_effect = play
            response = self.post_run(agent="responsive", patient_id="patient_003",
                                     scenario_id="study_recruitment", max_turns=3, voice=True)
            run, = response.args
            self.assertNotIn("private", run)
            self.assertIn("accuracy", run["evaluation"])
            saved = json.loads((Path(directory) / (run["run_id"] + ".json")).read_text())
            self.assertIn("patient_debug", saved["private"])
            self.assertEqual(saved["evaluation"], run["evaluation"])

        self.assertEqual(say.call_args.args[0], ["/usr/bin/say", "-v", "?"])
        self.assertEqual(len(spoken), len(run["transcript"]))
        for (command, text), turn in zip(spoken, run["transcript"]):
            rate, name = ("155", "Zoe (Premium)") if turn["role"] == "patient" else ("175", "Daniel")
            self.assertEqual(command, ["/usr/bin/say", "-r", rate, "-f", "-", "-v", name])
            self.assertEqual(text, turn["utterance"])
        self.assertEqual(run["transcript"][-1]["role"], "patient")

    def test_default_and_explicit_silent_runs_do_not_initialize_speech(self):
        with tempfile.TemporaryDirectory() as directory, \
                mock.patch.object(serve, "RESULTS", Path(directory)), \
                mock.patch.object(serve, "voice_run") as playback:
            for flags in ({}, {"voice": False}):
                with self.subTest(**flags):
                    response = self.post_run(agent="basic", max_turns=1, **flags)
                    self.assertIn("run_id", response.args[0])
            playback.assert_not_called()

    def test_voice_flag_rejects_string_values(self):
        with mock.patch.object(serve, "voice_run") as playback:
            response = self.post_run(agent="basic", voice="false")
        self.assertEqual(response.args, ({"error": "voice must be a JSON boolean"}, 400))
        playback.assert_not_called()

    def test_unsupported_case_falls_back_to_a_supported_one(self):
        r, _ = self.run_saved("basic", "patient_001", "normal")
        self.assertEqual((r["patient_id"], r["scenario_id"]), ("patient_003", "trial_transportation_barrier"))

    def test_catalog_lists_agents_and_cases(self):
        c = serve.catalog()
        agents = {a["agent"]: a for a in c["agents"]}
        self.assertEqual(set(agents), {"basic", "improved", "responsive", "elevenlabs",
                                       "enrollment_rushed", "enrollment_basic", "enrollment_skilled"})
        self.assertEqual(agents["elevenlabs"]["mode"], "live")
        self.assertIn("patient_003", agents["responsive"]["cases"])
        self.assertEqual(set(sum(agents["responsive"]["cases"].values(), [])), {"study_recruitment"})
        ids = {s["scenario_id"] for s in c["scenarios"]}
        self.assertIn("study_recruitment", ids)
        for agent in serve.ENROLLMENT:
            self.assertEqual(agents[agent]["cases"], agents["responsive"]["cases"])
            self.assertEqual(agents[agent]["default_max_turns"], 7)
            self.assertEqual(agents[agent]["agent_modes"], ["offline", "llm"])

    def test_offline_enrollment_records_modes_and_redacts_public_result(self):
        with mock.patch.dict("os.environ", {"PATIENT_SIM_MODE": "llm"}):
            result, _ = self.run_saved("enrollment_skilled", "patient_002", "study_recruitment")
        self.assertEqual(result["max_turns"], 7)
        self.assertEqual(result["agent_mode"], "offline")
        self.assertEqual(result["patient_generation_modes"], ["mock"])
        self.assertIsNone(result["model"])
        self.assertEqual(result["study"]["version"], "study-fixture-v1")
        self.assertIn("overall", result["evaluation"])
        self.assertIn("patient_debug", result["private"])
        public = serve.public_run(result)
        self.assertNotIn("private", public)
        self.assertTrue(public["patient_insights"]["misconception_entries"])
        self.assertEqual(public["patient_insights"]["misconception_status"], "corrected")

    def test_llm_without_credentials_does_not_start_either_side(self):
        with mock.patch.dict("os.environ", {"ANTHROPIC_API_KEY": "", "ANTHROPIC_AUTH_TOKEN": ""}), \
                mock.patch.object(serve, "run_simulation") as run:
            for mode in ({"agent_mode": "llm"}, {"patient_mode": "llm"}):
                with self.subTest(mode=mode), self.assertRaisesRegex(ValueError, "ANTHROPIC_API_KEY"):
                    serve.run_one("enrollment_basic", **mode)
            run.assert_not_called()

    def test_old_recruitment_artifact_gets_overall_without_publishing_raw_debug(self):
        raw = {
            "agent": "claude-skilled",
            "claude": {"model": "saved-model", "effort": "low", "turn_budget": 7,
                       "usage": {"cache_read_input_tokens": 10}},
            "transcript": [{"role": "patient", "utterance": "I am going to need a ride."}],
            "private": {"patient_debug": [{"debug": {
                "new_barrier_labels": ["transportation"], "state_after": {"secret": "PRIVATE"}
            }}]},
            "evaluation": {"method": "study_recruitment_heuristic", "accuracy": {"status": "not_met"}},
        }
        result = serve.public_run(raw)
        self.assertEqual(result["agent"], "enrollment_skilled")
        self.assertEqual(result["original_agent"], "claude-skilled")
        self.assertEqual(result["agent_mode"], "llm")
        self.assertEqual(result["model"], "saved-model")
        self.assertEqual(result["max_turns"], 7)
        self.assertEqual(result["claude"], raw["claude"])
        self.assertEqual(result["evaluation"]["overall"], "not_met")
        self.assertEqual(result["disclosed"], ["transportation"])
        self.assertNotIn("PRIVATE", json.dumps(result))
        self.assertNotIn("overall", raw["evaluation"])

    def test_studio_preserves_configured_patient_tuning(self):
        import patient_simulator as ps
        prior = ps.get_config()
        try:
            ps.configure(tuning={"max_hedges": 1})
            with mock.patch.object(ps, "start_patient_session", side_effect=lambda **kw: ps.get_config()):
                config = serve._patient_adapter(ps, generation_mode="mock").start_patient_session()
            self.assertEqual(config.tuning, {"max_hedges": 1})
            self.assertEqual(ps.get_config().tuning, {"max_hedges": 1})
        finally:
            ps.configure(**vars(prior))

    def test_unknown_agent(self):
        with self.assertRaises(ValueError):
            serve.target_for("nope")
        with self.assertRaises(ValueError):
            serve.run_one("nope")

    def test_elevenlabs_connector_meets_target_contract(self):
        from virtualhuman.connectors import TargetAgent
        for name in ("start", "send_message", "close"):
            self.assertTrue(callable(getattr(ElevenLabsConnector, name)))
            self.assertIn(name, TargetAgent.__dict__)


if __name__ == "__main__":
    unittest.main()

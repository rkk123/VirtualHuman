"""Studio controls use fake audio subprocesses and fake ElevenLabs responses."""

from io import BytesIO
import json
from pathlib import Path
from threading import Event, Thread
from unittest.mock import Mock

import pytest

from studio import playback, serve


@pytest.fixture(autouse=True)
def fake_mac(monkeypatch):
    monkeypatch.setattr(playback.sys, "platform", "darwin")
    access = playback.os.access
    monkeypatch.setattr(playback.os, "access", lambda path, mode: path == playback.AUDIO_PLAYER or access(path, mode))
    monkeypatch.setattr(playback, "TURN_PAUSE", 0)
    monkeypatch.setattr(playback, "_AUDIO_CACHE", playback.OrderedDict())
    monkeypatch.setenv("ELEVENLABS_API_KEY", "fake-key")
    monkeypatch.setenv("ELEVENLABS_AGENT_VOICE_ID", "agent-voice")
    monkeypatch.setenv("ELEVENLABS_PATIENT_VOICE_ID", "patient-voice")
    monkeypatch.setattr(playback.subprocess, "run", Mock(
        return_value=Mock(stdout="Daniel en_GB # Hello\nZoe (Premium) en_US # Hello\n")
    ))
    player = Mock(return_value=Mock(**{"wait.return_value": 0, "poll.return_value": 0}))
    monkeypatch.setattr(playback.subprocess, "Popen", player)
    request = Mock(side_effect=AssertionError("Unexpected live TTS request"))
    monkeypatch.setattr(playback, "urlopen", request)
    return player, request


def controls(action, run_id, **options):
    request = object.__new__(serve.Handler)
    body = json.dumps({"action": action, **options}).encode()
    request.path = f"/api/voice/{run_id}"
    request.headers = {"Content-Length": str(len(body))}
    request.rfile = BytesIO(body)
    request._json = Mock()
    request.do_POST()
    return request._json.call_args.args


@pytest.mark.parametrize("action", ["skip_turn", "skip_remaining"])
def test_pause_resume_and_skipping_kill_and_reap_the_process(fake_mac, action):
    player, _ = fake_mac
    waiting, ended, reaped = Event(), Event(), Event()
    process = Mock()
    process.kill.side_effect = ended.set
    process.poll.side_effect = lambda: -9 if ended.is_set() else None

    def wait(timeout=None):
        waiting.set()
        assert ended.wait(2)
        reaped.set()
        return -9

    process.wait.side_effect = wait
    player.side_effect = [process, player.return_value]

    with playback.voice_run("pause-demo", "macos", 1) as speech:
        assert controls("pause", "pause-demo")[0]["paused"]
        worker = Thread(target=speech.speak, args=("agent", "hello"))
        worker.start()
        try:
            assert not waiting.wait(0.05)
            player.assert_not_called()
            assert not controls("resume", "pause-demo")[0]["paused"]
            assert waiting.wait(2)
            assert controls(action, "pause-demo")[0]["disabled"] == (action == "skip_remaining")
            worker.join(2)
            assert not worker.is_alive()
            process.kill.assert_called_once()
            assert reaped.is_set()
            controls("speed", "pause-demo", speed=1.5)
            speech.speak("patient", "next turn")
            if action == "skip_turn":
                assert player.call_count == 2
                assert player.call_args.args[0][:3] == ["/usr/bin/say", "-r", "232"]
            else:
                assert player.call_count == 1
        finally:
            speech.control("skip_remaining")
            worker.join(2)
    assert controls("skip_remaining", "pause-demo")[1] == 404


def test_elevenlabs_uses_distinct_voices_cache_and_sequential_playback(fake_mac):
    player, request = fake_mac
    request.side_effect = [BytesIO(b"agent audio"), BytesIO(b"patient audio")]
    clips = []
    payloads = []

    def play(command, **kwargs):
        assert command[:3] == ["/usr/bin/afplay", "-r", "1.25"]
        path = Path(command[3])
        clips.append(path)
        assert len(clips) == 1 or not clips[-2].exists()
        payloads.append(path.read_bytes())
        return player.return_value

    player.side_effect = play
    with playback.voice_run("tts-demo", "elevenlabs", 1.25) as speech:
        speech.speak("agent", "hello")
        speech.speak("patient", "hello")
        speech.speak("agent", "hello")
    assert request.call_count == 2
    assert payloads == [b"agent audio", b"patient audio", b"agent audio"]
    assert all(not path.exists() for path in clips)
    for call, role in zip(request.call_args_list, ("agent", "patient")):
        req = call.args[0]
        assert f"/{role}-voice?" in req.full_url
        assert json.loads(req.data) == {"model_id": "eleven_flash_v2_5", "text": "hello"}
        assert call.kwargs["timeout"] == playback.TTS_TIMEOUT


@pytest.mark.parametrize("missing_key", [False, True])
def test_elevenlabs_failure_switches_to_macos(fake_mac, monkeypatch, missing_key):
    player, request = fake_mac
    if missing_key:
        monkeypatch.delenv("ELEVENLABS_API_KEY")
    request.side_effect = TimeoutError()
    with playback.voice_run(None, "elevenlabs", 1) as speech:
        speech.speak("agent", "hello")
        speech.speak("patient", "still here")
        assert speech.status()["provider"] == "macos"
        assert "Falling back" in speech.status()["notice"]
    assert request.call_count == int(not missing_key)
    assert [call.args[0][0] for call in player.call_args_list] == ["/usr/bin/say", "/usr/bin/say"]


def test_skip_remaining_during_download_finishes_full_saved_simulation(fake_mac, tmp_path, monkeypatch):
    player, request = fake_mac
    started, release, finished = Event(), Event(), Event()
    request_body = []

    def delayed(request, **kwargs):
        request_body.append(json.loads(request.data))
        started.set()
        assert release.wait(4)
        finished.set()
        return BytesIO(b"ignored audio")

    request.side_effect = delayed
    monkeypatch.setattr(serve, "RESULTS", tmp_path)
    results = []
    kwargs = dict(agent="responsive", patient_id="patient_003", scenario_id="study_recruitment",
                  max_turns=4, seed=42)
    worker = Thread(target=lambda: results.append(serve.run_one(
        **kwargs, voice=True, voice_provider="elevenlabs", voice_run_id="skip-demo")))
    worker.start()
    try:
        assert started.wait(2)
        state, = controls("skip_remaining", "skip-demo")
        assert state["disabled"]
        worker.join(2)
        assert not worker.is_alive(), "Simulation must finish before the download returns"
        assert not finished.is_set()
        voiced, = results
        silent = serve.run_one(**kwargs)
        assert [(x["role"], x["utterance"]) for x in voiced["transcript"]] == [
            (x["role"], x["utterance"]) for x in silent["transcript"]
        ]
        assert voiced["evaluation"] == silent["evaluation"]
        saved = json.loads((tmp_path / f'{voiced["run_id"]}.json').read_text())
        assert voiced["transcript"] == saved["transcript"]
        assert request_body == [{"model_id": playback.TTS_MODEL, "text": voiced["transcript"][0]["utterance"]}]
        request.assert_called_once()
        player.assert_not_called()
        assert controls("skip_remaining", "skip-demo")[1] == 404
    finally:
        release.set()
        worker.join(4)

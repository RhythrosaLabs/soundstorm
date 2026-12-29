"""Offline regression tests: no GUI display, provider account or paid requests."""
import io
import json
import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from pydub import AudioSegment

import soundstorm
import soundstorm_providers as providers


def wav_bytes():
    buf = io.BytesIO()
    AudioSegment.silent(duration=100, frame_rate=16000).export(buf, format="wav")
    return buf.getvalue()


def test_import_does_not_create_tk_window():
    env = dict(os.environ)
    env.pop("DISPLAY", None)
    code = "import tkinter; import soundstorm; assert tkinter._default_root is None"
    subprocess.run([sys.executable, "-c", code], env=env, check=True, timeout=15)


def test_keys_can_be_missing_or_invalid(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    for env in soundstorm._key_names.values():
        monkeypatch.delenv(env, raising=False)
    monkeypatch.setattr(soundstorm, "_session_keys", {})
    assert soundstorm.load_api_keys() == {
        "replicate_api_key": "", "openai_api_key": "", "fal_api_key": ""
    }
    Path("api_keys.json").write_text("{invalid json")
    assert soundstorm.load_api_keys()["openai_api_key"] == ""
    Path("api_keys.json").write_text(json.dumps({"openai_api_key": "legacy-test"}))
    assert soundstorm.load_api_keys()["openai_api_key"] == "legacy-test"
    monkeypatch.setenv("OPENAI_API_KEY", "environment-test")
    assert soundstorm.load_api_keys()["openai_api_key"] == "environment-test"


def test_openai_current_responses_api(monkeypatch):
    monkeypatch.delenv("SOUNDSTORM_OPENAI_MODEL", raising=False)
    with patch.object(providers.openai, "OpenAI") as factory:
        client = factory.return_value.__enter__.return_value
        client.responses.create.return_value.output_text = " Test response "
        assert providers.ask_openai("fake", "hello", "be helpful") == "Test response"
        args = client.responses.create.call_args.kwargs
        assert args["model"] == "gpt-6-luna"
        assert args["store"] is False
        assert args["reasoning"] == {"effort": "none"}
        assert args["input"] == "hello"


def test_replicate_fileoutput_and_explicit_wav():
    output = MagicMock()
    output.read.return_value = wav_bytes()
    with patch.object(providers.replicate, "Client") as client:
        client.return_value.run.return_value = output
        result = providers.replicate_audio("fake", "meta/musicgen", "original sound", 10)
        assert len(result) == 100
        assert client.call_args.kwargs["api_token"] == "fake"
        assert client.return_value.run.call_args.kwargs["input"]["output_format"] == "wav"
        assert client.return_value.run.call_args.kwargs["input"]["duration"] == 10


def test_looptest_uses_its_own_schema():
    with patch.object(providers.replicate, "Client") as client, \
         patch.object(providers, "download_audio", return_value=wav_bytes()):
        client.return_value.run.return_value = "https://example.invalid/test.wav"
        assert len(providers.replicate_audio("fake", "allenhung1025/looptest", "", 20)) == 100
        assert client.return_value.run.call_args.kwargs["input"] == {"seed": -1}


def test_mirelo_text_dispatch():
    with patch.object(providers.fal_client, "SyncClient") as client, \
         patch.object(providers, "download_audio", return_value=wav_bytes()):
        client.return_value.subscribe.return_value = {
            "audio": [{"url": "https://example.invalid/test.wav"}]
        }
        assert len(providers.mirelo_audio("fake", "rain on a roof", 10)) == 100
        args, kwargs = client.return_value.subscribe.call_args
        assert args[0] == providers.MIRELO_TEXT
        assert kwargs["arguments"] == {
            "duration": 10, "num_samples": 1, "upload_audio_format": "wav",
            "prompt": "rain on a roof"
        }


def test_mirelo_video_dispatch(tmp_path):
    video = tmp_path / "test.mp4"
    video.write_bytes(b"mocked media")
    with patch.object(providers.fal_client, "SyncClient") as client, \
         patch.object(providers, "download_audio", return_value=wav_bytes()):
        client.return_value.upload_file.return_value = "https://example.invalid/test.mp4"
        client.return_value.subscribe.return_value = {
            "audio": [{"url": "https://example.invalid/test.wav"}]
        }
        assert len(providers.mirelo_audio("fake", "footsteps", 20, video_path=str(video))) == 100
        args, kwargs = client.return_value.subscribe.call_args
        assert args[0] == providers.MIRELO_VIDEO
        assert kwargs["arguments"]["preserve_speech"] is False
        assert kwargs["arguments"]["num_samples"] == 1
        assert kwargs["arguments"]["text_prompt"] == "footsteps"
        client.return_value.upload_file.assert_called_once_with(video)


@pytest.mark.parametrize("duration", [0, 61])
def test_mirelo_invalid_duration(duration):
    with patch.object(providers.fal_client, "SyncClient") as client:
        with pytest.raises(ValueError):
            providers.mirelo_audio("fake", "test", duration)
        client.assert_not_called()


def test_missing_provider_key():
    with pytest.raises(ValueError, match="API key"):
        providers.mirelo_audio("", "rain", 10)


def test_wrong_url_is_rejected():
    with pytest.raises(ValueError, match="HTTPS"):
        providers.download_audio("http://example.invalid/test.wav")


def test_reject_invalid_audio():
    with pytest.raises(ValueError):
        providers.decode_audio(b"")


def test_general_audio_save_is_not_shadowed(monkeypatch, tmp_path):
    original = tmp_path / "source.wav"
    monkeypatch.setattr(soundstorm, "audio", AudioSegment.silent(duration=100))
    monkeypatch.setattr(soundstorm, "file_path", str(original))
    soundstorm.save_general_audio("normalized")
    assert (tmp_path / "source_normalized.wav").read_bytes().startswith(b"RIFF")


@pytest.mark.skipif(sys.platform.startswith("linux") and not os.getenv("DISPLAY"),
                    reason="GUI smoke test requires a display (Xvfb in CI)")
def test_gui_smoke():
    root = soundstorm.start_gui(run_mainloop=False)
    try:
        root.update_idletasks()
        assert root.title() == "Soundstorm"
        assert "Mirelo SFX 2.1 (fal)" in soundstorm.model_dropdown["values"]
        assert soundstorm.foley_button.winfo_exists()
    finally:
        root.destroy()

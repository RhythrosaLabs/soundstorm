"""Offline regression tests: no GUI display, provider account or paid requests."""
import base64
import io
import json
import os
import random
import subprocess
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from pydub import AudioSegment
from replicate.helpers import FileOutput
import httpx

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
    sdk_client = MagicMock()
    output = FileOutput("https://example.invalid/test.wav", sdk_client)
    with patch.object(providers.replicate, "Client") as client, \
         patch.object(providers, "download_audio", return_value=wav_bytes()) as download:
        client.return_value.run.return_value = output
        result = providers.replicate_audio("fake", "meta/musicgen", "original sound", 10)
        assert len(result) == 100
        assert client.call_args.kwargs["api_token"] == "fake"
        assert client.return_value.run.call_args.kwargs["input"]["output_format"] == "wav"
        assert client.return_value.run.call_args.kwargs["input"]["duration"] == 10
        download.assert_called_once_with(output.url)
        # The SDK's authenticated FileOutput HTTP path must never be used.
        assert sdk_client.mock_calls == []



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


class UnreadableRedirectBody(httpx.SyncByteStream):
    def __iter__(self):
        raise AssertionError("Redirect body must not be consumed")


def use_offline_http_client(handler):
    real_client = httpx.Client(auth=None, follow_redirects=False,
                              transport=httpx.MockTransport(handler))
    return patch.object(providers.httpx, "Client", return_value=real_client)


def test_download_redirects_remain_https_and_omit_auth():
    seen = []
    def handler(request):
        seen.append(str(request.url))
        assert "Authorization" not in request.headers
        if request.url.path == "/start.wav":
            return httpx.Response(302, headers={"Location": "/final.wav"}, stream=UnreadableRedirectBody())
        return httpx.Response(200, content=b"RIFFTEST")
    with use_offline_http_client(handler) as factory:
        assert providers.download_audio("https://example.invalid/start.wav") == b"RIFFTEST"
        assert seen == ["https://example.invalid/start.wav", "https://example.invalid/final.wav"]
        assert factory.call_args.kwargs["auth"] is None
        assert factory.call_args.kwargs["follow_redirects"] is False
        assert factory.call_args.kwargs["headers"] == {"Accept-Encoding": "identity"}


@pytest.mark.parametrize("target", ["http://example.invalid/file.wav", "https://127.0.0.1/file.wav",
                                    "https://user:secret@example.invalid/file.wav", "https://localhost./file.wav"])
def test_dangerous_redirect_is_rejected_before_network(target):
    seen = []
    def handler(request):
        seen.append(str(request.url))
        return httpx.Response(302, headers={"Location": target}, stream=UnreadableRedirectBody())
    with use_offline_http_client(handler):
        with pytest.raises(providers.ProviderError):
            providers.download_audio("https://example.invalid/start.wav")
    assert seen == ["https://example.invalid/start.wav"]


def test_download_redirect_limit():
    seen = []
    def handler(request):
        seen.append(str(request.url))
        return httpx.Response(302, headers={"Location": "/next.wav"}, stream=UnreadableRedirectBody())
    with use_offline_http_client(handler):
        with pytest.raises(providers.ProviderError, match="redirect limit"):
            providers.download_audio("https://example.invalid/start.wav")
    assert len(seen) == providers.MAX_DOWNLOAD_REDIRECTS + 1


def test_streamed_download_is_bounded(monkeypatch):
    monkeypatch.setattr(providers, "MAX_AUDIO_BYTES", 5)
    with use_offline_http_client(lambda request: httpx.Response(200, content=b"123456")):
        with pytest.raises(providers.ProviderError, match="download limit"):
            providers.download_audio("https://example.invalid/file.wav")


def test_inline_replicate_fileoutput_works_without_reading_sdk():
    sdk = MagicMock()
    url = "data:audio/wav;base64," + base64.b64encode(wav_bytes()).decode("ascii")
    with patch.object(providers.replicate, "Client") as client, \
         patch.object(providers, "download_audio") as download:
        client.return_value.run.return_value = FileOutput(url, sdk)
        assert len(providers.replicate_audio("fake", "meta/musicgen", "sound", 10)) == 100
        download.assert_not_called()
        assert sdk.mock_calls == []


def test_inline_size_and_encoding_are_checked(monkeypatch):
    monkeypatch.setattr(providers, "MAX_AUDIO_BYTES", 4)
    for data in ["data:audio/wav;base64,!", "data:audio/wav;base64," + base64.b64encode(b"1234567890").decode()]:
        with pytest.raises(providers.ProviderError):
            providers._inline_audio(data)


def test_malformed_mirelo_response_fails_closed():
    with patch.object(providers.fal_client, "SyncClient") as client, \
         patch.object(providers, "download_audio") as download:
        client.return_value.subscribe.return_value = {"audio": [None]}
        with pytest.raises(providers.ProviderError, match="unexpected"):
            providers.mirelo_audio("fake", "sound", 2)
        download.assert_not_called()


def test_invalid_legacy_keys_and_whitespace_do_not_mask_session(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    for env in soundstorm._key_names.values():
        monkeypatch.delenv(env, raising=False)
    monkeypatch.setattr(soundstorm, "_session_keys", {"openai_api_key": " session-test "})
    Path("api_keys.json").write_text(json.dumps({"replicate_api_key": {}, "openai_api_key": [], "fal_api_key": 55}))
    monkeypatch.setenv("OPENAI_API_KEY", "   ")
    assert soundstorm.load_api_keys() == {"replicate_api_key": "", "openai_api_key": "session-test", "fal_api_key": ""}


def test_background_sdk_valueerror_is_redacted(monkeypatch):
    widget, success, error = MagicMock(), MagicMock(), MagicMock()
    widget.after.side_effect = lambda ms, callback: callback()
    class ImmediateThread:
        def __init__(self, target, **kwargs):
            self.target = target
        def start(self):
            self.target()
    monkeypatch.setattr(soundstorm.threading, "Thread", ImmediateThread)
    work = MagicMock(side_effect=ValueError("sensitive dummy detail"))
    soundstorm.run_background(widget, work, success, error)
    assert "sensitive dummy detail" not in error.call_args.args[0]
    assert "Request failed (ValueError)" in error.call_args.args[0]
    error.reset_mock()
    work.side_effect = providers.ProviderError("known safe validation message")
    soundstorm.run_background(widget, work, success, error)
    error.assert_called_once_with("known safe validation message")


@pytest.mark.parametrize("prefix", ["../escaped", "/tmp/escaped", "C:\\escaped", "..", "CON", "test*.wav"])
def test_sample_pack_filename_is_not_a_path(prefix, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    with patch.object(soundstorm, "generate_random_sound") as generate:
        with pytest.raises(ValueError, match="file name"):
            soundstorm.main(1, prefix)
        generate.assert_not_called()
    assert not (tmp_path / soundstorm.OUTPUT_DIR).exists()


def test_sample_packs_use_the_requested_duration_and_separate_folders(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    with patch.object(soundstorm, "generate_random_sound") as generate:
        soundstorm.main(2, "my original pack", 0.2, 400)
        soundstorm.main(1, "my original pack", 0.2, 400)
        assert generate.call_count == 3
        paths = [call.args[0] for call in generate.call_args_list]
        assert all(call.args[2] == 400 for call in generate.call_args_list)
        assert all(path.name.startswith("my original pack_") for path in paths)
        assert len({p.parent for p in paths}) == 2
        assert all(p.parent.parent == Path(soundstorm.OUTPUT_DIR) for p in paths)


def test_midi_path_is_rejected_before_creating_folder(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    gui = soundstorm.SongGeneratorGUI.__new__(soundstorm.SongGeneratorGUI)
    gui.song_name_entry = MagicMock()
    gui.song_name_entry.get.return_value = "../escape"
    with patch.object(soundstorm.messagebox, "showerror") as error:
        gui.generate_song()
        error.assert_called_once()
    assert not list(tmp_path.iterdir())


def test_http_content_encoding_is_rejected_before_decode():
    def handler(request):
        return httpx.Response(200, headers={"Content-Encoding": "gzip"}, stream=UnreadableRedirectBody())
    with use_offline_http_client(handler):
        with pytest.raises(providers.ProviderError, match="encoding"):
            providers.download_audio("https://example.invalid/file.wav")


def test_short_stutter_and_delay_preserve_frames(monkeypatch):
    from pydub.generators import Sine
    source = Sine(220).to_audio_segment(duration=40)
    random.seed(123)
    delayed = soundstorm.add_delay(source)
    assert len(delayed) > len(source) and delayed.rms > 0
    assert delayed.raw_data[:len(source.raw_data)] == source.raw_data
    assert soundstorm.apply_stutter(source).rms > 0


@pytest.mark.parametrize("seed", [0, 7, 8])
def test_sample_generator_does_not_erase_or_crash_on_known_seeds(seed, tmp_path):
    state = random.getstate()
    try:
        random.seed(seed)
        path = tmp_path / "synthesis-test.wav"
        soundstorm.generate_random_sound(path, 0.5, 400)
        sample = AudioSegment.from_file(path, format="wav")
        assert 0 < len(sample) <= 400
        assert sample.rms > 0
    finally:
        random.setstate(state)

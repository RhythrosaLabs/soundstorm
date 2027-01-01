"""Provider adapters shared by desktop and future web clients.

No API keys are stored or set in the process environment by these functions.
Paid generation is only requested by callers in response to an explicit action.
"""
from __future__ import annotations

import base64
import binascii
import io
import ipaddress
import os
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import fal_client
import openai
import replicate
import httpx
from replicate.helpers import FileOutput
from pydub import AudioSegment

DEFAULT_OPENAI_MODEL = "gpt-6-luna"
MUSICGEN_MODEL = "meta/musicgen:671ac645ce5e552cc63a54a2bbff63fcf798043055d2dac5fc9e36a837eedcfb"
LOOPTEST_MODEL = "allenhung1025/looptest:0de4a5f14b9120ce02c590eb9cf6c94841569fafbc4be7ab37436ce738bcf49f"
MIRELO_TEXT = "mirelo-ai/sfx2.1/text-to-audio"
MIRELO_VIDEO = "mirelo-ai/sfx2.1/video-to-audio"
MAX_AUDIO_BYTES = 64 * 1024 * 1024
MAX_DOWNLOAD_REDIRECTS = 5


class ProviderError(ValueError):
    """Only app-owned, safe-to-display provider validation messages."""


def require_key(key: str, provider: str) -> str:
    if not isinstance(key, str) or not key.strip():
        raise ProviderError(f"Set your {provider} API key in Settings or your environment.")
    return key.strip()


def ask_openai(api_key: str, prompt: str, instructions: str, *, model: str | None = None) -> str:
    key = require_key(api_key, "OpenAI")
    selected = model or os.getenv("SOUNDSTORM_OPENAI_MODEL", DEFAULT_OPENAI_MODEL)
    options = {"model": selected, "instructions": instructions, "input": prompt,
               "max_output_tokens": 1200, "store": False}
    if selected.startswith("gpt-6"):
        options["reasoning"] = {"effort": "none"}
    with openai.OpenAI(api_key=key, timeout=60.0, max_retries=1) as client:
        response = client.responses.create(**options)
    if not response.output_text or not response.output_text.strip():
        raise RuntimeError("OpenAI returned no text.")
    return response.output_text.strip()


def _validate_audio_url(url: str) -> None:
    try:
        if not isinstance(url, str):
            raise ProviderError("Invalid provider audio URL.")
        parts = urlsplit(url)
        host = parts.hostname
        if parts.scheme != "https" or not host or parts.username is not None or parts.password is not None:
            raise ProviderError("Provider audio URL must use HTTPS without embedded credentials.")
        normalized_host = host.rstrip(".").lower()
        if normalized_host == "localhost" or normalized_host.endswith(".localhost"):
            raise ProviderError("Provider audio URL must not point to a local address.")
        # Block direct private/loopback IP URLs. Hostname resolution is still handled
        # by the OS; this is not a complete DNS-rebinding/SSRF sandbox.
        try:
            address = ipaddress.ip_address(normalized_host)
        except ValueError:
            pass
        else:
            if not address.is_global:
                raise ProviderError("Provider audio URL must not point to a private address.")
        _ = parts.port  # Validate malformed ports without including the URL in errors.
    except ProviderError:
        raise
    except (TypeError, ValueError) as exc:
        raise ProviderError("Invalid provider audio URL.") from exc


def download_audio(url: str) -> bytes:
    # Use a fresh unauthenticated client, never the provider SDK's client.
    # HTTPX does not consume redirect bodies when redirects are disabled.
    current = url
    _validate_audio_url(current)
    with httpx.Client(auth=None, follow_redirects=False,
                      headers={"Accept-Encoding": "identity"}, timeout=httpx.Timeout(90.0, connect=10.0)) as downloader:
        for hop in range(MAX_DOWNLOAD_REDIRECTS + 1):
            _validate_audio_url(current)
            with downloader.stream("GET", current) as response:
                if 300 <= response.status_code < 400:
                    location = response.headers.get("Location")
                    if not location or hop == MAX_DOWNLOAD_REDIRECTS:
                        raise ProviderError("Provider audio exceeded the redirect limit or returned an invalid redirect.")
                    current = urljoin(current, location)
                    continue
                response.raise_for_status()
                if response.headers.get("Content-Encoding", "identity").strip().lower() != "identity":
                    raise ProviderError("Provider returned an unsupported HTTP content encoding.")
                declared = response.headers.get("Content-Length")
                if declared and declared.isdigit() and int(declared) > MAX_AUDIO_BYTES:
                    raise ProviderError("Provider audio exceeds the 64 MiB download limit.")
                data = bytearray()
                for chunk in response.iter_bytes(chunk_size=65536):
                    if len(data) + len(chunk) > MAX_AUDIO_BYTES:
                        raise ProviderError("Provider audio exceeds the 64 MiB download limit.")
                    data.extend(chunk)
                return bytes(data)
    raise ProviderError("Provider audio exceeded the redirect limit.")


def _inline_audio(url: str) -> bytes:
    header, separator, encoded = url.partition(",")
    if not separator or not header.lower().endswith(";base64"):
        raise ProviderError("Invalid inline provider audio.")
    # Bound the base64 text before allocating the decoded bytes.
    if len(encoded) > 4 * ((MAX_AUDIO_BYTES + 2) // 3):
        raise ProviderError("Provider audio exceeds the 64 MiB download limit.")
    try:
        data = base64.b64decode(encoded, validate=True)
    except (ValueError, binascii.Error) as exc:
        raise ProviderError("Invalid inline provider audio.") from exc
    if len(data) > MAX_AUDIO_BYTES:
        raise ProviderError("Provider audio exceeds the 64 MiB download limit.")
    return data


def decode_audio(data: bytes) -> AudioSegment:
    if not isinstance(data, bytes) or not data or len(data) > MAX_AUDIO_BYTES:
        raise ProviderError("Missing or oversized audio output.")
    return AudioSegment.from_file(io.BytesIO(data))


def replicate_audio(api_key: str, model: str, prompt: str, duration: int) -> AudioSegment:
    key = require_key(api_key, "Replicate")
    if model == "meta/musicgen":
        if not prompt.strip() or not 1 <= duration <= 30:
            raise ProviderError("MusicGen requires a prompt and a duration from 1 to 30 seconds.")
        version = MUSICGEN_MODEL
        inputs = {"prompt": prompt, "duration": duration, "output_format": "wav"}
    elif model == "allenhung1025/looptest":
        version = LOOPTEST_MODEL
        inputs = {"seed": -1}
    else:
        raise ProviderError("Unsupported Replicate model.")
    client = replicate.Client(api_token=key)
    output = client.run(version, input=inputs)
    if isinstance(output, (list, tuple)):
        if len(output) != 1:
            raise ProviderError("Expected exactly one audio file.")
        output = output[0]
    if isinstance(output, FileOutput):
        # SDK FileOutput.read() may attach the API token to a cross-host request
        # and reads the full body; extract only the URL and apply our own limits.
        output = output.url
    if not isinstance(output, str):
        raise ProviderError("Unsupported Replicate audio response.")
    data = _inline_audio(output) if output.startswith("data:") else download_audio(output)
    return decode_audio(data)


def mirelo_audio(api_key: str, prompt: str, duration: int, *,
                 video_path: str | None = None, preserve_speech: bool = False) -> AudioSegment:
    """Generate a single stereo WAV; keep cost predictable (one sample per job)."""
    key = require_key(api_key, "fal")
    if not 1 <= duration <= 60:
        raise ProviderError("Soundstorm currently supports Mirelo jobs from 1 to 60 seconds.")
    if len(prompt) > 2000 or (not video_path and not prompt.strip()):
        raise ProviderError("Enter a sound prompt of 1–2,000 characters.")
    client = fal_client.SyncClient(key=key)
    args = {"duration": duration, "num_samples": 1, "upload_audio_format": "wav"}
    if video_path:
        source = Path(video_path)
        if not source.is_file():
            raise ProviderError("Choose an existing video file.")
        args.update(video_url=client.upload_file(source), preserve_speech=preserve_speech)
        if prompt.strip():
            args["text_prompt"] = prompt
        endpoint = MIRELO_VIDEO
    else:
        args["prompt"] = prompt
        endpoint = MIRELO_TEXT
    result = client.subscribe(endpoint, arguments=args, client_timeout=600)
    audio = result.get("audio") if isinstance(result, dict) else None
    if (not isinstance(audio, list) or len(audio) != 1 or not isinstance(audio[0], dict)
            or not isinstance(audio[0].get("url"), str) or not audio[0]["url"]):
        raise ProviderError("Mirelo returned an unexpected audio response.")
    return decode_audio(download_audio(audio[0]["url"]))

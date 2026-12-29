"""Provider adapters shared by desktop and future web clients.

No API keys are stored or set in the process environment by these functions.
Paid generation is only requested by callers in response to an explicit action.
"""
from __future__ import annotations

import io
import os
from pathlib import Path
from urllib.parse import urlsplit

import fal_client
import openai
import replicate
import requests
from pydub import AudioSegment

DEFAULT_OPENAI_MODEL = "gpt-6-luna"
MUSICGEN_MODEL = "meta/musicgen:671ac645ce5e552cc63a54a2bbff63fcf798043055d2dac5fc9e36a837eedcfb"
LOOPTEST_MODEL = "allenhung1025/looptest:0de4a5f14b9120ce02c590eb9cf6c94841569fafbc4be7ab37436ce738bcf49f"
MIRELO_TEXT = "mirelo-ai/sfx2.1/text-to-audio"
MIRELO_VIDEO = "mirelo-ai/sfx2.1/video-to-audio"
MAX_AUDIO_BYTES = 64 * 1024 * 1024


def require_key(key: str, provider: str) -> str:
    if not isinstance(key, str) or not key.strip():
        raise ValueError(f"Set your {provider} API key in Settings or your environment.")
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


def download_audio(url: str) -> bytes:
    if urlsplit(url).scheme != "https":
        raise ValueError("Provider audio URL must use HTTPS.")
    chunks = []
    size = 0
    with requests.get(url, stream=True, timeout=(10, 90)) as response:
        response.raise_for_status()
        for chunk in response.iter_content(chunk_size=65536):
            size += len(chunk)
            if size > MAX_AUDIO_BYTES:
                raise ValueError("Provider audio exceeds the 64 MiB download limit.")
            chunks.append(chunk)
    return b"".join(chunks)


def decode_audio(data: bytes) -> AudioSegment:
    if not data or len(data) > MAX_AUDIO_BYTES:
        raise ValueError("Missing or oversized audio output.")
    return AudioSegment.from_file(io.BytesIO(data))


def replicate_audio(api_key: str, model: str, prompt: str, duration: int) -> AudioSegment:
    client = replicate.Client(api_token=require_key(api_key, "Replicate"))
    if model == "meta/musicgen":
        if not prompt.strip() or not 1 <= duration <= 30:
            raise ValueError("MusicGen requires a prompt and a duration from 1 to 30 seconds.")
        version = MUSICGEN_MODEL
        inputs = {"prompt": prompt, "duration": duration, "output_format": "wav"}
    elif model == "allenhung1025/looptest":
        version = LOOPTEST_MODEL
        inputs = {"seed": -1}
    else:
        raise ValueError("Unsupported Replicate model.")
    output = client.run(version, input=inputs)
    if isinstance(output, (list, tuple)):
        if len(output) != 1:
            raise ValueError("Expected exactly one audio file.")
        output = output[0]
    if isinstance(output, str):
        data = download_audio(output)
    elif hasattr(output, "read"):
        data = output.read()
    else:
        raise ValueError("Unsupported Replicate audio response.")
    return decode_audio(data)


def mirelo_audio(api_key: str, prompt: str, duration: int, *,
                 video_path: str | None = None, preserve_speech: bool = False) -> AudioSegment:
    """Generate a single stereo WAV; keep cost predictable (one sample per job)."""
    key = require_key(api_key, "fal")
    if not 1 <= duration <= 60:
        raise ValueError("Soundstorm currently supports Mirelo jobs from 1 to 60 seconds.")
    if len(prompt) > 2000 or (not video_path and not prompt.strip()):
        raise ValueError("Enter a sound prompt of 1–2,000 characters.")
    client = fal_client.SyncClient(key=key)
    args = {"duration": duration, "num_samples": 1, "upload_audio_format": "wav"}
    if video_path:
        source = Path(video_path)
        if not source.is_file():
            raise ValueError("Choose an existing video file.")
        args.update(video_url=client.upload_file(source), preserve_speech=preserve_speech)
        if prompt.strip():
            args["text_prompt"] = prompt
        endpoint = MIRELO_VIDEO
    else:
        args["prompt"] = prompt
        endpoint = MIRELO_TEXT
    result = client.subscribe(endpoint, arguments=args, client_timeout=600)
    audio = result.get("audio") if isinstance(result, dict) else None
    if not isinstance(audio, list) or len(audio) != 1 or not audio[0].get("url"):
        raise ValueError("Mirelo returned an unexpected audio response.")
    return decode_audio(download_audio(audio[0]["url"]))

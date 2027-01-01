<div align="center">

<img src="https://github.com/RhythrosaLabs/soundstorm/raw/main/assets/soundstorm-logo.png" width="160" alt="SoundStorm logo">

# 🌩️ SoundStorm

**The all-in-one AI audio studio — generate, sculpt, compose, and chat your music into existence**

![Python](https://img.shields.io/badge/Python-3776AB?style=flat&logo=python&logoColor=white)
![OpenAI](https://img.shields.io/badge/OpenAI-412991?style=flat&logo=openai&logoColor=white)
![Replicate](https://img.shields.io/badge/Replicate-000000?style=flat)
![License](https://img.shields.io/badge/License-MIT-green?style=flat)

</div>

---

SoundStorm is a powerful Python audio studio that puts AI at the center of your music workflow. Generate audio from text, apply pro-grade effects, build sample packs, compose algorithmic beats, randomize MIDI, and chat with an AI assistant — all from one unified interface.

## ✨ Features

- **Text-to-Audio generation** — describe a sound and let AI create it via Replicate
- **Mirelo SFX 2.1** — generate stereo sound effects from text or synchronized Foley from video
- **Sample pack creator** — batch-generate themed audio libraries
- **Audio effects rack** — EQ, reverb, delay, compression via Pedalboard
- **Algorithmic composition** — generate music procedurally
- **MIDI randomizer** — create unpredictable MIDI patterns
- **AI production assistant** — ask questions, get music theory help, brainstorm sounds
- **AI prompt randomizer** — let GPT drive the creative process

## 🚀 Quick Start

Use Python **3.12 or 3.13**. Install Tkinter through your Python distribution
(on Debian/Ubuntu: `sudo apt-get install python3-tk`) and install FFmpeg for
non-WAV media decoding. On Windows or macOS, use a Python installation with Tk
support and make sure FFmpeg is on your PATH.

```bash
git clone https://github.com/RhythrosaLabs/soundstorm.git
cd soundstorm
python -m venv .venv
# macOS/Linux:
source .venv/bin/activate
# Windows PowerShell instead: .venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python soundstorm.py
```

Algorithmic generation, MIDI, playback and local audio processing do not
require any provider API keys. For cloud features, set the appropriate
environment variable in your shell or click **API Settings** in the app:

| Feature | Credential |
|---|---|
| Replicate music / four-bar loops | `REPLICATE_API_TOKEN` |
| AI assistant / prompt generation | `OPENAI_API_KEY` |
| Mirelo stereo SFX / video Foley | `FAL_KEY` |

The default assistant is `gpt-6-luna`; set `SOUNDSTORM_OPENAI_MODEL` to change it.
New keys entered in the app are session-only. Legacy `api_keys.json` files are
still read if present; keep them private and never commit them. Shell
environment variables take precedence. The app does not automatically load
a .env file. Downloaded provider audio uses a separate unauthenticated HTTPS
client, with bounded redirects and a 64 MiB byte limit rather than sending
provider credentials to media hosts.

### Cloud generation and costs

- MusicGen accepts text and generates audio; LoopTest is a fixed four-bar loop
  model with a seed input, not a text-conditioned model.
- Choose **Mirelo SFX 2.1 (fal)** for text-to-SFX generation or **Video to Foley
  (Mirelo)** to upload a source video and create a separate effects-only track.
  Choose 1–60 seconds; the app requests exactly one sample and saves a WAV in
  `soundstorm_output/`. Published stereo pricing is $0.02 per generated
  second, per sample (subject to provider changes). The confirmation dialog
  estimates cost before requesting generation.
- Sound packs accept 1–500 files per batch and honor the selected 400–6000 ms
  maximum length. Filenames must be name components rather than paths.
- Cloud generations are billed by your provider. Video Foley uploads your
  selected media to fal; use media you have authorization to upload.
- Replicate MusicGen and LoopTest use their respective model licenses. Check
  current commercial-use and output terms before distributing generated audio.
  See [MusicGen](https://replicate.com/meta/musicgen), [LoopTest](https://replicate.com/allenhung1025/looptest),
  and [Mirelo](https://fal.ai/models/mirelo-ai/sfx2.1/text-to-audio).

### Development

```bash
python -m pip install flake8 pytest
python -m flake8 soundstorm.py soundstorm_providers.py tests --select=E9,F63,F7,F82
python -m pytest -q
```

Tests use offline mocks for cloud APIs and do not require API keys or
billable requests. CI also creates the GUI under Xvfb and audits installed
dependencies. Python 3.13 uses the `audioop-lts` compatibility package.

## 🛠️ Tech Stack

- **Python** — core language
- **OpenAI Responses API** — chat and randomization
- **Replicate and fal** — AI audio generation
- **Pedalboard** — audio effects (Spotify)
- **pydub** — audio manipulation
- **midiutil** — MIDI generation
- **pygame** — audio playback
- **soundfile** — file I/O

## 🤝 Contributing

PRs welcome. Open an issue first for major changes.

## 📄 License

MIT

## 💛 Support

If SoundStorm sparks your creativity, consider supporting development:

👉 [Donate via PayPal](https://paypal.me/noodlebake) — @noodlebake

🌐 [Portfolio: rhythrosalabs.github.io](https://rhythrosalabs.github.io) (more apps, music and sound design)

---
<div align="center">Built by <a href="https://rhythrosalabs.github.io/">Dan Sheils</a></div>

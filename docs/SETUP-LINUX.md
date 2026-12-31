# Setup — Linux

Thoth Workbench bootstraps its own Python runtime and optional tools into your user data
folder; no administrator rights are required.

## Quick start

```bash
cd thoth-workbench
./bin/setup.sh
./bin/thoth run
```

`bin/setup.sh` detects (or downloads) Python 3.11+, asks for a vault folder, detects your GPU/RAM
and recommends a model tier, guides backend choice, and offers to install PDF and voice tools.
After setup, `bin/thoth run` starts the local server and opens the browser UI.

## What setup installs (optional)

- **Models** — chosen Qwen3.5 default + compact slots under `~/.local/share/thoth/models` (or
  your `XDG_DATA_HOME`), with SHA-256 verification; optional Nomic embedding model.
- **PDF toolchain** — portable Pandoc + Tectonic under `~/.local/share/thoth/tools`, with a
  Tectonic cache warm-up so later builds run offline. If skipped, Build PDF is disabled with a
  clear warning.
- **Voice toolchain** — portable ffmpeg, whisper.cpp (`whisper-cli`; built from source if
  needed), `ggml-base.en` model, Piper TTS + voice under the tools/models folders. If skipped,
  Voice controls report the missing dependency.

## Backends

- **Lightweight local models** — recommended by hardware tier (mobile/CPU, 8, 12, 16, 24 GB).
- **BYO local** — point to your own `llama-server` binary and GGUF files.
- **Provider** — OpenAI-compatible base URL/model/key; warns before sending vault content off
  device (with a “don’t warn again” checkbox).

## CLI reference

```bash
./bin/thoth setup        # re-run configuration/install
./bin/thoth run          # start server + open browser UI
./bin/thoth healthcheck  # config, vault, backend, PDF/voice tools
./bin/thoth models -v    # show model catalog and sizes
```

Config and data live under `~/.config/thoth` and `~/.local/share/thoth` (unless overridden by
`THOTH_CONFIG` or `*_DIR` env vars). See `docs/MODELS.md` and `docs/PROVIDERS.md`.

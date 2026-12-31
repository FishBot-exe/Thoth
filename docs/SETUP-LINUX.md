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
- **Auto-detected Ollama** — if Ollama is running (`OLLAMA_HOST` or `127.0.0.1:11434`), setup
  lists its models and configures a local OpenAI-compatible endpoint without remote warnings.
- **BYO local** — choose from auto-detected nearby GGUF files or enter your own `llama-server`
  path; a running llama-server can also be used directly.
- **Provider** — OpenAI-compatible base URL/model/key; warns before sending vault content off
  device (with a “don’t warn again” checkbox). Local endpoints marked `local` do not warn.

## CLI reference

```bash
./bin/thoth setup        # re-run configuration/install
./bin/thoth run          # start server + open browser UI
./bin/thoth healthcheck  # config, vault, backend, PDF/voice tools
./bin/thoth discover     # auto-detect Ollama, llama-server, GGUF files
./bin/thoth models -v    # show model catalog and sizes
```

Config and data live under `~/.config/thoth` and `~/.local/share/thoth` (unless overridden by
`THOTH_CONFIG` or `*_DIR` env vars). See `docs/MODELS.md` and `docs/PROVIDERS.md`.

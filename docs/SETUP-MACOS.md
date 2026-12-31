# Setup — macOS

Thoth Workbench bootstraps a portable Python runtime into
`~/Library/Application Support/Thoth/runtime` and keeps app data under that folder.

## Quick start

```bash
cd thoth-workbench
./bin/setup.sh
./bin/thoth run
```

If Python 3.11+ is not installed, `bin/setup.sh` downloads a verified portable
python-build-standalone runtime using `curl` and `tar` (both present on macOS). Setup then
detects Apple Silicon/unified memory or discrete GPU tiers, configures your vault and backend,
and offers optional PDF/voice toolchain installation.

- **PDF:** portable Pandoc + Tectonic (Linux/macOS/Windows downloads are architecture-matched).
- **Voice:** portable ffmpeg, whisper.cpp source build (requires Xcode command line tools if
  `git`/`cmake` are available), `ggml-base.en` model, Piper TTS + voice; playback uses `afplay`
  or `ffplay`.
- If optional features are skipped, their controls display clear warnings and remain disabled.

See `docs/SETUP-LINUX.md` for CLI commands and `docs/MODELS.md` / `docs/PROVIDERS.md` for
backend choices.

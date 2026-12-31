# Quickstart

1. From the repository root run the setup script for your OS:
   - Linux/macOS: `./bin/setup.sh`
   - Windows: `powershell -ExecutionPolicy Bypass -File .\bin\setup.ps1`
2. Answer the prompts:
   - Vault folder (a starter vault with README, sample note, and seed profiles is created).
   - Model tier (auto-recommended from detected GPU/RAM) and Standard vs Creative flavor, or
     choose BYO local or an OpenAI-compatible provider.
   - Optional PDF toolchain (Pandoc + Tectonic) and voice toolchain (ffmpeg + whisper.cpp +
     Piper). Skipping disables those buttons with clear warnings; install later by re-running
     setup or `--install-pdf` / `--install-voice`.
3. Start the app with `./bin/thoth run` (or `bin\thoth.cmd run`) and open the browser UI.
4. Check everything with `./bin/thoth healthcheck`.

Full guides: `SETUP-LINUX.md`, `SETUP-MACOS.md`, `SETUP-WINDOWS.md`, `MODELS.md`,
`PROVIDERS.md`, `DEV.md`.

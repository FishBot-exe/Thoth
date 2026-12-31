# Quickstart

1. From the repository root run the setup script for your OS:
   - Linux/macOS: `./bin/setup.sh`
   - Windows: `powershell -ExecutionPolicy Bypass -File .\bin\setup.ps1`
2. Answer the prompts:
   - Vault folder (a starter vault with README, sample note, and seed profiles is created).
   - Model tier (auto-recommended from detected GPU/RAM) and Standard vs Creative flavor, or
     choose auto-detected local Ollama / BYO local / an OpenAI-compatible provider. Setup logs
     detected Ollama models, running llama-server, and nearby GGUF files automatically.
   - Optional PDF toolchain (Pandoc + Tectonic) and voice toolchain (ffmpeg + whisper.cpp +
     Piper). Skipping disables those buttons with clear warnings; install later by re-running
     setup or `--install-pdf` / `--install-voice`.
3. Start the app with `./bin/thoth run` (or `bin\thoth.cmd run`) and open the browser UI.
4. Check everything with `./bin/thoth healthcheck`.
5. In the app, open **Profiles** to pick skills/tools, edit an assistant or character-card
   profile (including **Hidden scene planning** for a private direction plan in roleplay), import
   character JSON/PNG cards, or import a `SKILL.md` folder/zip/Git URL. Use **Append to document**
   in the composer for the Manuscript Editor flow, and **Save log** to write a conversation to
   `sessions/` in the vault.

Full guides: `SETUP-LINUX.md`, `SETUP-MACOS.md`, `SETUP-WINDOWS.md`, `MODELS.md`,
`PROVIDERS.md`, `SKILLS.md`, `HELP.md`, `GAME-SCRIPT-LAB.md`, `MODEL-EVALS.md`,
`RELEASE.md`, `TESTING-WINDOWS.md`, `DEV.md`.

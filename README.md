# Thoth Workbench

**A private, offline-first AI workbench for writers, authors, and tabletop game designers.**

Thoth Workbench combines local or user-chosen AI models with a Markdown vault, grounded search
and citations, approval-only editing, PDF building, voice mode, reusable skills, and
profile-specific tools. It is designed to run locally on Linux, macOS, and Windows with no
required cloud services.

> **Project status:** v0.3.0 public preview — portable core, setup/launcher scripts, model
> catalog/hardware detection, local Ollama/BYO auto-detection, provider support, PDF/voice
> dependency installers, skills/tools registry with profile GUI, character cards, Roleplay &
> Scene with hidden planning, log export, and Manuscript Editor are implemented. Windows and
> Linux packaged installers are available on
> [GitHub Releases](https://github.com/FishBot-exe/Thoth/releases/latest); platform acceptance
> testing is ongoing. The full plan is in [`PLAN.md`](PLAN.md).

![Thoth Workbench main screen](docs/screenshots/main-thoth-theme.png)

## What it is for

- **Writers** — draft, research, proofread, and assemble Markdown into clean PDFs, with an
  approval-only editor and a safe “append to working document” workflow.
- **Tabletop game designers** — organize rules, lore, scenarios, and playtest notes in a
  searchable vault, with roleplay/scene writing support and reusable skills.
- **Privacy-conscious users** — run local models in airplane mode or on an offline desktop; when
  you choose a remote OpenAI-compatible provider, you get an explicit warning before vault
  contents leave the device.
- **Developers** — customize profiles, skills, themes, tools, document templates, and the local
  Python server.

## Core features

- Local AI chat with streaming/stop, one-shot and conversation modes, Markdown profiles, and
  model slots (default/compact) across a Qwen3.5-first hardware-tiered shelf, plus BYO local
  models or OpenAI-compatible providers.
- One shared Markdown vault for the app, Obsidian, and desktop editors; FTS5 search and optional
  semantic search; source viewer; `[S#]` citations.
- Approval-only editing proposals with snapshots and private vault-git commits.
- Offline PDF builds with **Rulebook** and **General** templates and page-layout guardrails.
- Voice mode with local speech-to-text and text-to-speech adapters.
- Agent Skills-compatible `SKILL.md` packs, profile-selected tools, dual assistant/character-card
  profiles, Roleplay & Scene workflow with an optional hidden scene-planning mod, one-click
  conversation log export, and a Manuscript Editor append-to-document flow.
- Four local themes (**Thoth**, **High Speed**, **Rust**, and experimental **High Speed V2**),
  bundled fonts, pixel companions, and zero external web requests.
- Optional reference-library pipeline (no prebundled library data).

![High Speed V2 theme](docs/screenshots/high-speed-v2-theme.png)

*High Speed V2 — one of four bundled local themes, shown here with the new Logs panel in the top bar.*

## Repository layout

```text
PLAN.md                  implementation plan and locked decisions
LICENSE / NOTICE         code license (PolyForm Shield 1.0.0)
docs/                    documentation and content license
licenses/                third-party license texts (CC, OFL fonts)
thoth/                   core Python server, web UI, book builder, library pipeline, tests
examples/vault/          starter vault sample
tools/                   release audit and developer utilities
```

More screenshots (including the character-card editor and main Thoth theme) are in [`docs/screenshots/`](docs/screenshots/).
See [`docs/DEV.md`](docs/DEV.md) for architecture, APIs, and development commands,
[`docs/HELP.md`](docs/HELP.md) for the UI guide, and [`docs/SKILLS.md`](docs/SKILLS.md) for
skills, tools, character cards, Roleplay & Scene, log export, and the Manuscript Editor workflow.
Additional guides: [`INSTALLERS.md`](docs/INSTALLERS.md),
[`GAME-SCRIPT-LAB.md`](docs/GAME-SCRIPT-LAB.md),
[`MODEL-EVALS.md`](docs/MODEL-EVALS.md), [`RELEASE.md`](docs/RELEASE.md), and
[`TESTING-WINDOWS.md`](docs/TESTING-WINDOWS.md).

## Download and install

Prebuilt installers are on the
[Releases page](https://github.com/FishBot-exe/Thoth/releases/latest):

- **Windows 11**: download `Thoth-Workbench-Setup-v0.3.0.exe`, run it, and leave **Run Thoth
  Workbench setup wizard now** checked on the finish page. No Python install is required. The
  installer is currently unsigned, so Windows SmartScreen may show an **Unknown publisher**
  warning; verify the SHA-256 checksum from the release before running it.
- **Linux x86_64**: download `Thoth-Workbench-Linux-x86_64-v0.3.0.tar.gz`, extract it, and run
  `./thoth-workbench/install.sh`. See [`docs/INSTALLERS.md`](docs/INSTALLERS.md) for details.

The in-app **Logs** button copies or downloads redacted diagnostics for bug reports.

## Quick start from source

**Linux / macOS**
```bash
./bin/setup.sh     # bootstraps Python 3.11+ if needed and runs the setup wizard
./bin/thoth run    # starts the local server + opens the browser UI
```

**Windows (PowerShell)**
```powershell
powershell -ExecutionPolicy Bypass -File .\bin\setup.ps1
.\bin\thoth.cmd run
```

Setup detects your hardware and recommends a Qwen3.5 model tier, auto-detects a running local
Ollama instance (models via `/api/tags`), a running `llama-server`, and nearby GGUF files, lets
you choose Standard vs Creative flavor (or BYO/Ollama/provider), and offers to install portable
PDF (Pandoc + Tectonic) and voice (ffmpeg + whisper.cpp + Piper) tools. If you skip optional
tools, the UI warns which features will remain unavailable. See
`docs/SETUP-{LINUX,MACOS,WINDOWS}.md`, `docs/MODELS.md`, and `docs/PROVIDERS.md`.

Packaged installers (a self-contained Windows setup `.exe` and a Linux installer `.tar.gz`) can
be built with `python3 tools/build_installers.py`; see [`docs/INSTALLERS.md`](docs/INSTALLERS.md)
for build steps, install layout, and manual test checklists. The app's **Logs** button provides
redacted diagnostics/logs for test reports.

Useful commands:

```bash
thoth setup          # reconfigure models/backend/optional tools
thoth run            # start the app
thoth healthcheck    # check config, vault, backend, tools
thoth discover       # auto-detect Ollama, llama-server, and nearby GGUF files
thoth profiles backup  # back up vault profiles before updating starters
thoth profiles sync    # add missing starter profiles (--update-defaults to refresh starters)
thoth models -v      # show the model catalog
```

## Developer quick start

```bash
cd thoth
PYTHONPATH=. python3 -m unittest discover -s tests
python3 ../tools/release_audit.py --root ..
```

The unit/API suite runs without models or network access (mocks for model/voice/provider
services).

## Licensing

- **Your work is yours.** Thoth Workbench claims no ownership, copyright, or license in the
  prose, worldbuilding, game rules, images, or other content you create with the software. You
  may publish, license, and sell your own work commercially — that is the point of the app.
- Original code: **PolyForm Shield 1.0.0** — see [`LICENSE`](LICENSE) and [`NOTICE`](NOTICE).
  Commercial use is permitted, including using Thoth for paid creative work. The main restriction
  is that you may not use the code to provide a competing product (for example, another AI writing
  workbench or a practical substitute for Thoth Workbench).
- Original docs/art: **CC BY-SA 4.0** — see
  [`docs/LICENSE-CONTENT.md`](docs/LICENSE-CONTENT.md) and
  [`licenses/CC-BY-SA-4.0.txt`](licenses/CC-BY-SA-4.0.txt). Commercial reuse is allowed with
  attribution and share-alike.
- Third-party components: see [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).

This project is source-available; it is not OSI-approved open source.

## Support

Thoth Workbench is free to use, including for commercial creative work, under the licenses
above. If it helps your writing or game design and you would like to support development, an
optional donation link will be added here — never required to use the project.

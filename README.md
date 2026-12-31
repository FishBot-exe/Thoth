# Thoth Workbench

**A private, offline-first AI workbench for writers, authors, and tabletop game designers.**

Thoth Workbench combines local or user-chosen AI models with a Markdown vault, grounded search
and citations, approval-only editing, PDF building, voice mode, reusable skills, and
profile-specific tools. It is designed to run locally on Linux, macOS, and Windows with no
required cloud services.

> **Project status:** early public scaffold (Phase 0). The implementation plan is in
> [`PLAN.md`](PLAN.md); portable setup scripts, expanded model shelf, skills/character-card GUI,
> and desktop packaging arrive in the next phases.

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

## Planned core features

- Local AI chat with streaming/stop, one-shot and conversation modes, Markdown profiles, and
  model slots (default/compact) across a Qwen3.5-first hardware-tiered shelf, plus BYO local
  models or OpenAI-compatible providers.
- One shared Markdown vault for the app, Obsidian, and desktop editors; FTS5 search and optional
  semantic search; source viewer; `[S#]` citations.
- Approval-only editing proposals with snapshots and private vault-git commits.
- Offline PDF builds with **Rulebook** and **General** templates and page-layout guardrails.
- Voice mode with local speech-to-text and text-to-speech adapters.
- Agent Skills-compatible `SKILL.md` packs, profile-selected tools, dual assistant/character-card
  profiles, Roleplay & Scene workflow, one-click conversation log export, and a Manuscript Editor
  append-to-document flow.
- Four local themes, bundled fonts, pixel companions, and zero external web requests.
- Optional reference-library pipeline (no prebundled library data).

## Repository layout

```text
PLAN.md                  implementation plan and locked decisions
LICENSE / NOTICE         code license (PolyForm Noncommercial 1.0.0)
docs/                    documentation and content license
licenses/                third-party license texts (CC, OFL fonts)
thoth/                   core Python server, web UI, book builder, library pipeline, tests
examples/vault/          starter vault sample
tools/                   release audit and developer utilities
```

See [`docs/DEV.md`](docs/DEV.md) for architecture, APIs, and development commands.

## Developer quick start

```bash
cd thoth
PYTHONPATH=. python3 -m unittest discover -s tests
```

The unit/API suite runs without models or network access (mocks for model/voice services). To
try the local server manually, copy `thoth/config.json`, point `vault`/`profiles_dir` at a local
folder, and run:

```bash
python3 server/thothd.py
```

Setup/launcher scripts that bootstrap Python, models, tools, and a starter vault are planned
for Phase 1.

## Licensing

- Original code: **PolyForm Noncommercial 1.0.0** — see [`LICENSE`](LICENSE) and [`NOTICE`](NOTICE).
  Free for noncommercial use; commercial use requires separate permission.
- Original docs/art: **CC BY-NC-SA 4.0** — see
  [`docs/LICENSE-CONTENT.md`](docs/LICENSE-CONTENT.md).
- Third-party components: see [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).

This project is source-available and noncommercial; it is not OSI-approved open source.

## Support

Thoth Workbench is free to use and share for noncommercial purposes. If it helps your writing or
game design and you would like to support development, an optional donation link will be added
here — never required to use the project.

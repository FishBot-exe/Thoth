# Developer Guide

## Architecture overview

Thoth Workbench is a local Python-standard-library HTTP server plus a static browser UI.

```text
thoth/
├─ cli.py              setup / run / healthcheck / models commands
├─ model_catalog.json  hardware tiers + Qwen3.5/Nomic model entries (URL/SHA/size/license)
├─ server/
│  ├─ thothd.py        HTTP/SSE server, API routes, tool loop, citations
│  ├─ config.py        config.json + THOTH_* env overrides + save_config
│  ├─ paths.py         OS config/data directories
│  ├─ hardware.py      GPU/RAM/disk detection + tier recommendation
│  ├─ discovery.py     local Ollama/llama-server/GGUF auto-detection
│  ├─ tools.py         PDF/voice tool detection + portable installers
│  ├─ models.py        local llama-server lifecycle (one chat model at a time)
│  ├─ embeddings.py    local nomic embed server lifecycle
│  ├─ profiles.py      Markdown profiles + character-card fields (YAML front matter + body)
│  ├─ skills.py        Agent Skills SKILL.md registry, validation, folder/zip/git import
│  ├─ tool_registry.py built-in tool specs, risk metadata, allowlist helpers
│  ├─ characters.py    common character-card JSON/PNG import + JSON export
│  ├─ planning.py      hidden per-conversation scene plans (state_dir/plans, never in vault)
│  ├─ vault.py         safe vault paths, FTS5 index, search/read tools
│  ├─ proposals.py     approval-only edit/new/append/move/delete + private vault git
│  ├─ book.py          Build PDF orchestration + template catalog
│  ├─ library.py       text-first reference library search
│  └─ voice.py         whisper.cpp STT + TTS adapter
├─ web/                static UI: index.html, style.css, themes.css, app.js, fonts, companions
├─ book/               build.py, rulebook.sty, general.sty, fonts, watermark, texture
├─ library/            ingest.py, index.py, fetch_urls.py
├─ companions/         generate.py (Pillow)
├─ skills/             built-in Agent Skills-compatible SKILL.md packs
├─ seed_profiles/      starter Markdown profiles (incl. Roleplay & Scene character card)
└─ tests/              unittest suite (stdlib + fake model/voice/provider services)

Launchers live in `bin/` (`thoth`, `setup.sh`, `thoth.cmd`/`thoth.ps1`, `setup.ps1`).

The browser UI talks only to same-origin APIs; the server CSP blocks external requests. Vault
edits are proposals until accepted; accepted writes snapshot, atomic-replace, and commit to the
private vault git directory.

## Configuration

`thoth/config.json` is the source config; `THOTH_*` environment variables override common keys
(`THOTH_VAULT`, `THOTH_PROFILES_DIR`, `THOTH_MODELS_DIR`, `THOTH_STATE_DIR`, `THOTH_PORT`, etc.).
Paths are user-expanded. The public release uses OS-appropriate app data/config directories and a
first-run setup wizard and includes `skills_dir` (default `<vault>/00-system/skills`).

## APIs (local only)

- CLI `thoth discover [--json]` prints detected Ollama models, running llama-server, and GGUF files
- CLI `thoth profiles backup|sync [--update-defaults]` backs up/syncs bundled starter profiles safely
- `GET /api/health`, `GET /api/status`, `GET /api/models` (includes `model_slots`)
- `GET/POST/PUT/DELETE /api/profiles[...]`; `GET /api/profiles/<id>/export?format=json|md`
- `GET /api/skills`, `GET/PUT/DELETE /api/skills/<id>`, `POST /api/skills/import` (`{source}`)
- `GET /api/tools` (built-in tool registry metadata)
- `POST /api/characters/import` (`{filename, content_base64}` for JSON/PNG cards)
- `POST /api/chat/export` — manual Save log (`sessions/YYYY-MM-DD-<profile>-<slug>.md`)
- `POST /api/model/ensure`
- `POST /api/chat` (SSE: `start`, `status`, `reasoning`, `delta`, `proposal`, `done`, `error`);
  optional `append_target` (first manuscript review turn), `pending_append`
  (`{target, original_text}`) for the edit/as-is/cancel follow-up, and `conversation_id` for
  hidden planning continuity (the UI generates/persists ids and resets them on Clear)
- `POST /api/reindex`, `GET /api/search`, `GET /api/vault/read`, `GET /api/vault/markdown`
- `GET /api/library/docs`, `GET /api/library/read`
- `GET /api/book/files`, `GET /api/book/recent`, `POST /api/book/build`,
  `GET /api/book/pdf?file=`
- `POST /api/proposals/<id>/accept|reject` (kinds: edit, new_file, append, move, delete)
- `GET /api/voice/status`, `POST /api/voice/transcribe`, `POST /api/voice/speak`
- `POST /api/provider/preferences` `{warn_on_vault_send}` — persist provider warning preference
- `GET /api/logs` — redacted diagnostics + thoth.log/llama-server.log/embed.log tails for the Logs panel

`/api/status` includes `backend`, `online`, `provider` (no key), and `tools` (PDF/voice
availability + missing dependency messages) for UI gating/warnings.

## Backends and model slots

- `config.backend`: `local` or `provider`.
- Local models use `llama-server` (managed process); `models` entries can include `path` (BYO
  absolute GGUF) and `ngl` (GPU layers). Provider mode sends OpenAI-compatible requests with
  bearer auth and skips `chat_template_kwargs`.
- Profiles may reference model slots (`default`, `compact`) resolved through `model_slots` to
  concrete model ids; concrete ids remain supported. Seed profiles use `default` so they adapt to
  the setup tier/flavor.
- `thoth setup` writes user config to the OS config path; `save_config()` strips runtime-only
  keys. `THOTH_CONFIG` overrides the config path.

## Book templates

`thoth/book/build.py` converts Markdown with `pandoc` and compiles LaTeX with `tectonic`.
Two templates are available:

- **rulebook** (`rulebook.sty`) — covered house style with parchment, cover/TOC, callouts.
  Fenced `::: callout` / `::: aside` blocks map to styled boxes.
- **general** (`general.sty`) — clean neutral document style for arbitrary Markdown; wraps long
  code/paths/URLs/tables inside the page, scales local images, and replaces missing/remote images
  with readable notes. Optional front matter `watermark: thoth` adds a faint ASCII watermark.

## Tests

```bash
cd thoth
PYTHONPATH=. python3 -m unittest discover -s tests
```

The suite uses fake llama-server/voice/provider services and temporary vaults; no model or
network is needed. Run `python3 tools/release_audit.py` from the repository root to check the
public tree for disallowed personal data/binaries when preparing a release. Phase 1 tests live in
`thoth/tests/test_phase1.py`; Phase 2 tests (skills, tools, cards, Roleplay & Scene, manuscript
append flows, log export) live in `thoth/tests/test_phase2.py`; Phase 3 discovery/Ollama tests live
in `thoth/tests/test_phase3.py`. CI runs the suite and release audit on Linux, Windows, and macOS with Python 3.11 and 3.12
(`.github/workflows/ci.yml`).

## Public/private workflow

Features are developed in the private personal build first, then exported to this public tree
through a sanitized one-way release process (see `PLAN.md`). Do not copy private vault content,
private edition assets, personal paths, prebuilt library data, models, or user PDFs into this
repository.

## Roadmap

Phase 0: public scaffold, sanitized core, templates/profiles, audit. Phase 1: portable core, setup
scripts, model catalog/hardware detection, providers, dependency installers. Phase 2: skills/tools
registry and profile GUI, character cards, Roleplay & Scene, log export, manuscript editor.
Phase 3 (current release candidate): local Ollama/BYO autodetect, docs/help, model eval status,
CI + release archive tooling, OS smoke tests before publishing. Phase 4: separate Android track
(see `PLAN.md` → Phase 4 for the native APK, embedded llama.cpp, adaptive-efficiency, and
model-management plan).

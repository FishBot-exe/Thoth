# Developer Guide

## Architecture overview

Thoth Workbench is a local Python-standard-library HTTP server plus a static browser UI.

```text
thoth/
├─ server/
│  ├─ thothd.py        HTTP/SSE server, API routes, tool loop, citations
│  ├─ config.py        config.json + THOTH_* environment overrides
│  ├─ models.py        local llama-server lifecycle (one chat model at a time)
│  ├─ embeddings.py    local nomic embed server lifecycle
│  ├─ profiles.py      Markdown profile files (YAML front matter + body)
│  ├─ vault.py         safe vault paths, FTS5 index, search/read tools
│  ├─ proposals.py     approval-only edits/new files + private vault git
│  ├─ book.py          Build PDF orchestration + template catalog
│  ├─ library.py       text-first reference library search
│  └─ voice.py         whisper.cpp STT + TTS adapter
├─ web/                static UI: index.html, style.css, themes.css, app.js, fonts, sprites
├─ book/               build.py, rulebook.sty, general.sty, fonts, watermark, texture
├─ library/            ingest.py, index.py, fetch_urls.py
├─ companions/         generate.py (Pillow)
├─ seed_profiles/      starter Markdown profiles
└─ tests/              unittest suite (stdlib + fake model/voice services)
```

The browser UI talks only to same-origin APIs; the server CSP blocks external requests. Vault
edits are proposals until accepted; accepted writes snapshot, atomic-replace, and commit to the
private vault git directory.

## Configuration

`thoth/config.json` is the source config; `THOTH_*` environment variables override common keys
(`THOTH_VAULT`, `THOTH_PROFILES_DIR`, `THOTH_MODELS_DIR`, `THOTH_STATE_DIR`, `THOTH_PORT`, etc.).
Paths are user-expanded. The public release will use OS-appropriate app data/config directories
and a first-run setup wizard (Phase 1).

## APIs (local only)

- `GET /api/health`, `GET /api/status`, `GET /api/models`
- `GET/POST/PUT/DELETE /api/profiles[...]`
- `POST /api/model/ensure`
- `POST /api/chat` (SSE: `start`, `status`, `reasoning`, `delta`, `proposal`, `done`, `error`)
- `POST /api/reindex`, `GET /api/search`, `GET /api/vault/read`
- `GET /api/library/docs`, `GET /api/library/read`
- `GET /api/book/files`, `GET /api/book/recent`, `POST /api/book/build`,
  `GET /api/book/pdf?file=`
- `POST /api/proposals/<id>/accept|reject`
- `GET /api/voice/status`, `POST /api/voice/transcribe`, `POST /api/voice/speak`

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

The suite uses fake llama-server/voice scripts and temporary vaults; no model or network is
needed. Run `python3 tools/release_audit.py` from the repository root to check the public tree
for disallowed personal data/binaries when preparing a release.

## Public/private workflow

Features are developed in the private personal build first, then exported to this public tree
through a sanitized one-way release process (see `PLAN.md`). Do not copy private vault content,
private edition assets, personal paths, prebuilt library data, models, or user PDFs into this
repository.

## Roadmap

Phase 0 (current): public scaffold, sanitized core, templates/profiles, audit.
Phase 1: portable core, setup scripts, model catalog/hardware detection, providers, dependency
installers. Phase 2: skills/tools registry and profile GUI, character cards, roleplay/scene,
manuscript editor. Phase 3: desktop v1 parity, docs, release. Phase 4: separate Android track.

# Thoth Workbench — Implementation Plan

**Date:** 31 Dec 2026
**Status:** Agreed plan; implementation not started
**Scope:** Public, sanitized release of Thoth for desktop, plus shared core used by the mobile
edition and future Android work.

Thoth is a private, offline-first AI workbench for writers, authors, and tabletop game
designers. It combines local or user-chosen AI models with a Markdown vault, grounded search and
citations, approval-only editing, document/PDF building, voice mode, reusable skills, and
profile-specific tools.

---

## 1. Locked decisions

### Identity and editions

- **Umbrella name:** Thoth
- **Desktop edition:** Thoth Workbench
- **Mobile edition:** Thoth Pocket Desk (private/customized build; new shared features flow to it,
  nothing removed from it)
- **CLI / command:** `thoth`
- **Repository:** `thoth-workbench` (fallback if `thoth` is unavailable)

### Licensing and distribution

- Original **code:** PolyForm Shield 1.0.0 (`PolyForm-Shield-1.0.0`). Commercial use is
  permitted, including paid creative work; providing a competing product is not.
- Original **docs and art:** Creative Commons Attribution-ShareAlike 4.0 (CC BY-SA 4.0).
- Third-party components retain their own licenses; maintain
  `THIRD_PARTY_NOTICES.md` (fonts under OFL, llama.cpp and other dependencies, model licenses,
  downloadable reference content licenses).
- README accurately describes the project as **source-available** rather than OSI open source;
  commercial use is allowed except for competing products.
- Users own the work they create with Thoth and may sell it commercially; the project claims no
  ownership or license in user-created content.
- Free to use and share under these licenses; optional donation link only, no paywalls.
- No model weights, personal vault data, user PDFs, prebuilt library indexes, or private edition
  content in the public repository.

### How public and private builds relate

- The private/personal phone build remains the feature-first working build and keeps its custom
  branding, profiles, templates, vault, and edition-specific content. New generic features are
  added to it without removing or stripping anything.
- The public repository is a **separate, sanitized export** with fresh git history and clean
  internal structure.
- A one-way export process (owned by the private workspace) copies generic core modules, rewrites
  identifiers/paths, injects public seed content/docs, and runs a release audit.
- Public source uses clean `thoth/` naming; the private build can keep its existing internal
  paths.
- Android APK distribution is a separate later track and does not block the public desktop
  release.

### Platforms and setup

- First release ships **working setup/launcher scripts for Linux, macOS, and Windows**.
- Python 3.11+ is bootstrapped automatically into an app-local portable runtime if missing
  (checksum-verified; no administrator rights required; optional system-package-manager
  fallback).
- Core server remains Python standard library only; build path invokes external CLI tools
  directly instead of requiring Python packages such as `pypandoc`.
- All app data, runtimes, models, tools, and config live under OS-appropriate user data/config
  directories; the vault is any user-selected local folder, Obsidian-compatible.
- Packaging into single-file executables/installers is deferred to a later packaging pass.

### Inference backends

Setup offers three choices, swappable later from config/UI:

1. **Lightweight local models** — guided downloads of the recommended Qwen-family model pair
   (standard/compact slots) with optional standard vs creative/uncensored flavor choice.
2. **Bring your own local model** — point to a `llama-server` binary/GGUF files and/or an existing
   OpenAI-compatible local endpoint (Ollama, LM Studio, etc.).
3. **Provider** — OpenAI-compatible API base URL/model/key stored locally. Clearly marked as
   online; warns before vault contents are sent off-device, with a persisted “don’t warn again”
   checkbox.

### Feature requirements

- **PDF building and voice mode are part of desktop v1**, not deferred.
- When PDF or voice dependencies are missing, setup/first use prompts to install them and warns
  which controls will be nonfunctional if skipped.
- **No prebundled reference library** in v1; ship ingestion/search/indexing pipeline,
  documentation, and optional open-content guidance/download helpers only.
- **No platform-specific script lab** in v1; provide generic manual/help instructions for adding a
  similar game-script/workflow lab later.
- Developer tool plugins / executable user tools are deferred. v1 supports selecting built-in
  tools and importing Agent Skills-compatible instruction skills.
- Skill and tool selection lives in the **profile editor**; no per-chat selection toggles.
- Roleplay log export is a **manual one-button UI action only**; no agent tool for saving logs.

---

## 2. Public repository layout

```text
thoth-workbench/
├─ PLAN.md                       this plan (may move under docs/ later)
├─ README.md                     quick start, screenshots, donation link
├─ LICENSE                       PolyForm Shield 1.0.0 (code)
├─ THIRD_PARTY_NOTICES.md        third-party licenses and attributions
├─ docs/
│  ├─ LICENSE-CONTENT.md         CC BY-SA 4.0 for original docs/art
│  ├─ MANUAL.md / QUICKREF.md
│  ├─ SETUP-LINUX.md / SETUP-MACOS.md / SETUP-WINDOWS.md
│  ├─ MODELS.md                  shelf, tiers, context budgets, eval results
│  ├─ PROVIDERS.md               OpenAI-compatible setup + privacy behavior
│  ├─ SKILLS.md                  Agent Skills format, import/authoring
│  ├─ CHARACTER-CARDS.md         profile/card schema + import/export
│  ├─ GAME-SCRIPT-LAB.md         generic guide for adding a script lab/tools
│  ├─ THEMES.md
│  └─ DEV.md                     architecture, APIs, tests, export/release notes
├─ bin/
│  ├─ thoth                      Linux/macOS launcher
│  ├─ thoth.cmd / thoth.ps1      Windows launcher
│  └─ setup-*.sh / setup-*.ps1   platform setup entry points
├─ thoth/
│  ├─ server/                    stdlib HTTP/SSE server, APIs, model manager,
│  │                             providers, profiles, skills, tools, proposals
│  ├─ web/                       browser UI, themes, companions, fonts
│  ├─ book/                      rulebook.sty, general.sty, build.py, fonts, watermark
│  ├─ library/                   ingest.py, index.py, fetch_urls.py
│  ├─ companions/                sprite generator + generated assets
│  ├─ skills/                    built-in starter skills
│  ├─ seed_profiles/             starter profiles and character cards
│  └─ tests/
├─ examples/vault/               generic starter vault + sample documents
└─ tools/
   ├─ eval_models.py             optional model/tier benchmark harness
   └─ release_audit.py           denies private/PII/binaries/secrets before export
```

### Data and config paths

Use OS-appropriate locations (resolved in a small platform utility):

- **Linux:** `$XDG_CONFIG_HOME/thoth` or `~/.config/thoth`; data under
  `$XDG_DATA_HOME/thoth` or `~/.local/share/thoth`.
- **macOS:** `~/Library/Application Support/Thoth` (config/data).
- **Windows:** `%APPDATA%\Thoth` and `%LOCALAPPDATA%\Thoth`.

Recommended subfolders:

```text
<config>/config.json             backend, model slots, provider settings, feature flags
<data>/runtime/                  portable Python (if bootstrapped)
<data>/tools/                    pandoc, tectonic, ffmpeg, whisper.cpp, piper, pdftotext
<data>/models/                   GGUF model files
<data>/cache/                    Tectonic cache, temp downloads
<data>/state/                    build history, proposals, snapshots (non-vault)
<vault>/                         user-selected Markdown vault (Obsidian-compatible)
```

`thoth setup` creates/updates these; `thoth` launches the server and opens the browser UI.

---

## 3. Setup, runtime, and dependency management

### First-run / setup wizard

`thoth setup` (or setup script) walks through:

1. **System detection:** OS/arch, GPU vendor + VRAM, system RAM, free disk, existing tools.
2. **Python runtime:** check system Python >= 3.11; otherwise download verified portable runtime
   into `<data>/runtime` and use it for all bundled scripts/app code.
3. **Vault:** choose an existing folder or create a starter vault (copies generic
   profiles/skills/sample docs; never overwrites existing files).
4. **Inference backend and models:** choose local lightweight / BYO local / provider; select tier
   and standard-vs-creative flavor when local; configure model slots; download with progress,
   SHA-256 checks, size estimates, and license display.
5. **Optional document/PDF toolchain:** offer to install portable `pandoc`, `tectonic`, and (for
   document reading) `pdftotext`/poppler helpers into `<data>/tools`; prewarm Tectonic's package
   cache so PDF builds work offline afterward. Warn if skipped: Build controls will be
   disabled/nonfunctional.
6. **Optional voice toolchain:** offer to install portable `ffmpeg`, `whisper.cpp` +
   `ggml-base.en` for speech-to-text, and an offline TTS engine (Piper preferred with local voice
   model; OS-native TTS fallback where suitable). Warn if skipped: Voice controls will be
   disabled/nonfunctional.
7. **Healthcheck:** verify server code, model server/endpoint, tools, vault writeability, config;
   launch UI.

All tool downloads are explicit/consented and checksum-verified; after setup the app works
offline. Setup can be re-run to add later features or change models/provider.

### Dependency adapters

- **Inference:** managed local `llama-server` child process (chat + optional embed) or OpenAI-
  compatible remote/local endpoint.
- **PDF build:** invoke `pandoc` and `tectonic` binaries directly; keep layouts/options in
  `book/build.py`; no Python third-party dependencies.
- **Voice:** STT adapter wraps `ffmpeg` + `whisper-cli`; TTS adapter prefers Piper, falls back to
  OS/browser speech if configured; APIs remain compatible with existing UI controls.
- Every optional feature reports availability and reason in `/api/status`; UI disables or warns
  accordingly.

---

## 4. Models, hardware detection, and providers

### Model slots

Profiles reference **model slots**, not hardcoded files:

- `default` — best general-quality model selected for the hardware tier.
- `compact` — smaller/lighter model for long-context writing and Roleplay/Scene sessions
  (default for that profile).
- Optional explicit model ID or provider model name; BYO/provider users map slots in config.

Setup writes slot mappings; profiles show the resolved model and can override.

### Hardware detection and recommendations

Detect:

- NVIDIA via `nvidia-smi`; AMD via ROCm/AMD tools where available.
- Apple Silicon / unified memory via `system_profiler`/platform info.
- CPU-only fallback with RAM checks.

Recommend a tier based on GPU VRAM (with system RAM/CPU fallback), showing the detected values
and allowing override. Display approximate model size and context budget before download.

### Draft public shelf (Qwen3.5-first; confirm with tier eval pass)

| Tier | Default slot | Compact slot (long context + Roleplay/Scene default) |
|---|---|---|
| Mobile / CPU-only | Qwen3.5-4B Q4_K_M | Qwen3.5-2B Q4_K_M (0.8B optional ultra-light) |
| 8 GB GPU | Qwen3.5-9B Q4_K_M (tight; ~16K context) | Qwen3.5-4B Q4_K_M/Q6_K (32–64K) |
| 12 GB GPU | Qwen3.5-9B Q6_K/Q8_0 | Qwen3.5-4B Q8_0 (long context) |
| 16 GB GPU | Qwen3.5-27B Q3_K_M/UD-IQ3_XXS or Qwen3.5-9B Q8_0 (eval decides) | Qwen3.5-9B Q4_K_M/Q6_K (64–128K) |
| 24 GB GPU | Qwen3.5-35B-A3B UD-IQ4_XS or Qwen3.5-27B Q4_K_M (eval decides) | Qwen3.5-9B Q6_K/Q8_0 (long context) |

Notes:
- Qwen family is the default shelf for consistent local behavior; users can supply similar-sized
  alternatives via BYO.
- 35B-A3B at 24 GB is tight; use IQ4_XS-class quantization and validate context/performance.
- Standard (official aligned) and creative/uncensored variants are offered where cleanly
  licensed; setup asks user preference.
- Run a reproducible eval (`tools/eval_models.py`) covering tool calling, citation accuracy,
  long-context recall, roleplay prose, and throughput; publish results in `docs/MODELS.md` before
  locking tier choices.

### Provider behavior

- OpenAI-compatible chat/completions/streaming/tools as supported by the provider.
- Config stores base URL, model, and key locally with restricted permissions; never in vault/logs.
- When provider mode would send vault/library/tool context off-device, show a clear warning
  dialog with a “Don’t warn again” checkbox persisted in config. UI displays an online/provider
  badge.
- Embeddings can use a provider if configured; otherwise local nomic or keyword-only fallback.

---

## 5. Skills and tools system

### Skills (Agent Skills / skills.sh compatible)

Format: a directory containing `SKILL.md` with YAML front matter:

- required `name` (lowercase, hyphens, matches directory) and `description`
- optional `license`, `compatibility`, `metadata`, `allowed-tools`
- Markdown instruction body; optional supporting files in the skill folder.

Behavior:

- Built-in starter skills live in `thoth/skills/`.
- User skills live in the vault at `00-system/skills/<name>/` (Obsidian-visible, protected from
  model editing, managed via GUI).
- Native Python importer handles local folder, zip, or Git URL; validates frontmatter and shows a
  preview; no Node/npx runtime required.
- v1 skills are instruction/workflow packs only; no arbitrary code execution.
- Enabled skill bodies are injected into the system prompt for the active profile within a token
  budget; relevant skill file assets remain readable for reference.
- Skills can restrict `allowed-tools`; server enforces intersection with profile tools and
  built-in policy.

Starter skills:
- Research & Citations
- Copy Editing
- Worldbuilding / Rules Organization
- Document / PDF Formatting
- Game-Script Review
- Roleplay & Scene Writing
- Manuscript Editor (append-to-document)
- A public compatibility fixture using a real skills.sh-style `SKILL.md`

### Tools (built-in registry)

Each tool has metadata: id, display name, description, JSON schema, risk label, platform/
dependency notes. Profile front matter stores `tools: [...]`; absent field defaults to all
built-in tools for backward compatibility. Server exposes only allowed tools to the model and
enforces policy.

Existing tools:
- `search_vault` (vault + library search)
- `list_files`
- `read_file`
- `propose_edit`
- `propose_new_file`
- `request_build`

Desktop v1 additions:
- `search_library`, `list_library_docs`, `read_library_page` — explicit reference-library access.
- `outline_file` — Markdown headings with line numbers.
- `read_document` — read-only text extraction from vault PDF/EPUB/DOCX/HTML with size caps; uses
  installed extractors and reports clearly if unavailable.
- `propose_move`, `propose_delete` — approval-only file operations with snapshots and vault git
  commits, matching edit safety.
- `propose_append` — approval-only append to the end of an existing Markdown document (used by
  Manuscript Editor; see §7).

No shell tool, no arbitrary code execution, no automatic web/network tool.

### Profile editor GUI

One Profiles panel handles both assistant profiles and character cards:

- Basics: name, description, model slot, temperature, top_p, max_tokens, context,
  enable_thinking.
- Kind toggle: **Assistant** / **Character card** (shows card fields inline; same Markdown file
  backend, editable in Obsidian).
- **Skills** checklist with descriptions; preview; Skills manager for add/import/edit/remove.
- **Tools** checklist with descriptions and risk notes.
- Chat shows active skills/tools read-only; no per-message skill toggles.

### Security and safety invariants

- Approval-only writes: `propose_edit`, `propose_new_file`, `propose_move`, `propose_delete`,
  `propose_append` create proposal cards; nothing writes until Accept.
- Accept re-validates file state, snapshots, writes atomically, commits to private vault git;
  Reject leaves bytes unchanged.
- Protected areas (`00-system`, `originals`, hidden paths) cannot be edited by the model.
- New files never overwrite existing paths.
- Vault search index updates after accepted edits.

---

## 6. Profiles, character cards, and Roleplay/Scene

### Profile schema

Extend Markdown profile front matter with:

- `skills: [skill-id, ...]`
- `tools: [tool-id, ...]`
- `kind: assistant | character` (default `assistant`)
- `model_slot: default | compact` (or explicit `model`)
- Character card fields when `kind: character`:

  - Identity: name, role/archetype, description/appearance, personality, voice/speech style,
    goals/motivations, relationships, boundaries.
  - Scene: setting/scenario, opening message (`first_message`), example dialogue, POV/tense,
    tone/genre, content rating, prose length/style, player-agency rules, continuity notes.
  - Metadata: tags, creator notes, alternate greetings (optional), extra preserved fields.

- Import/export:
  - Native Markdown character cards in the vault profile folder.
  - Import common JSON character cards (TavernAI/SillyTavern V2-style fields) and PNG cards with
    embedded metadata; map fields into the native schema and preserve unknown extras.
  - Export native Markdown and JSON.

### Starter profiles

- **Thoth** (default) — public starter profile with a subtle scribal/archivist framing and a light
  homage to Thoth as patron of knowledge and magic; practical first, themed second: careful
  research/writing partner, cites sources, preserves author voice, helps with drafting,
  organization, and tabletop design. Enables Manuscript Editor skill/tool by default.
- **Roleplay & Scene** — character-card-capable starter using `compact` model slot, tier-aware
  larger context, `roleplay-scene` skill, lore/search tools enabled, edit/build tools off by
  default, character fields ready to edit.
- **General Assistant** — conservative general helper with vault tools.
- Additional generic writer/designer samples as helpful; private edition profiles remain separate
  in the personal build.

### Roleplay & Scene skill

Instructions cover scene framing, character consistency, voice, player agency (never write the
user's character's actions/dialogue unless asked), pacing, prose length/style controls, content
boundaries, continuity notes, and scene close-out. Reference community roleplay prompt-engineering
guidance (including the provided video's approach); add specific techniques once shared.

### Save log button

- Manual single-button UI action in chat/roleplay view; visible when a conversation has messages.
- Writes the entire current conversation to the vault under
  `sessions/YYYY-MM-DD-<profile>-<slug>.md` (configurable folder), with:
  - YAML front matter: title/slug, profile/character, model slot/model, date/time, mode, scene
    metadata, active skills/tools.
  - Full transcript in Markdown (roles, content, optionally sources/citations; no raw hidden
    reasoning by default).
  - Unique non-overwriting filename; creates vault snapshot/git commit; toast + link to open in
    source viewer.
- No model-callable save-log tool in v1.

---

## 7. Manuscript Editor (append-to-document)

Goal: let a writer use Thoth like a text editor — paste/type a passage, flag it for appending to
the end of a working document, get proofreading help, and optionally append it unchanged.

### Components

- Built-in skill: `manuscript-editor`
- Built-in tool: `propose_append`
- Composer control: **Append to document** checkbox + **Working document** picker

### UX flow

1. Profile editor enables `manuscript-editor` skill and `propose_append` tool (enabled by default
   in public `Thoth` starter profile; toggleable per profile).
2. When enabled, composer shows an **Append to document** checkbox and a `.md` document picker
   (writable vault Markdown files; protected/hidden folders excluded). Last target remembered per
   profile/session. Checkbox is per-message and resets after send; pending target is retained for
   the confirmation turn.
3. If no target is chosen, the UI prompts for one before sending.
4. The flagged message is sent with `append_target` metadata. Server injects a hidden note:
   target path, instructions, and the immutable original passage; first turn exposes read-only
   tools (no write/proposal tools).
5. Model instructions:
   - Treat the user message as the author's draft; never rewrite or alter it in chat history.
   - Review spelling, grammar, punctuation, typos, and basic consistency with the target document.
   - Optionally read the target's end (using read-only tools) to check flow/heading/spacing.
   - Preserve voice and meaning; do not make stylistic rewrites unless asked later.
   - Reply with:
     - a brief mechanical-error statement indicating quantity, e.g., “No spelling or grammar
       errors stood out” / “There are a few spelling/grammar/punctuation mistakes I can clean up”
       / “There are several spelling and punctuation issues I can fix” (approximate count okay;
       pure spelling/punctuation/grammar issues only);
     - a clear question offering: prepare suggested edits and propose appending the cleaned
       version, **or** append the passage exactly as written. Do not show the full rewritten
       passage or call tools yet.
6. Follow-up outcomes:
   - **Accept edits:** model shows a concise summary/proposed corrected text and calls
     `propose_append(path, edited_text)`, producing a normal approval card. Accept appends and
     commits; Reject leaves document untouched.
   - **Decline edits / “as is”:** model calls `propose_append` with the **exact original flagged
     passage** (server provides/stores it immutably so the model cannot alter it accidentally),
     producing a card explicitly labeled as appending the original passage unchanged. Decline
     still preserves the append intent; Accept writes original text + commits; Reject leaves
     document untouched.
   - **Cancel append entirely:** no proposal, no tool call, target document untouched, original
     message unchanged; pending context cleared.
7. In all outcomes, the original user message remains unmodified in chat history.

### `propose_append` behavior

- Input: `path`, `text`, optional `summary`/`source` (e.g., `edited` vs `original`) for the card.
- Validates target is an existing `.md`/`.markdown` file inside the writable vault, not hidden/
  protected.
- Stores target revision/hash; diff card shows appended text at EOF with paragraph spacing.
- Accept re-validates the file is unchanged since proposal, snapshots, atomically appends with
  clean separation, and commits to vault git; Reject leaves bytes unchanged.
- If file changed concurrently, Accept refuses and asks user to re-run review.

### Tests/acceptance

- Flagged first turn exposes no write tools; initial reply contains brief error summary and
  question only.
- Negative/decline reply leads to `propose_append` with exact original bytes; no edits.
- Accept edited/original proposal appends correctly with spacing/commit; Reject byte-identical.
- Cancel/no-append leaves no proposal and no file change.
- Original chat message remains exact in history.
- Protected path, non-Markdown target, missing target, and concurrent-edit cases handled.

---

## 8. Desktop v1 parity features

- Full vault tools/search/indexing/Search panel/source viewer/Library docs.
- Profiles + skills + tools GUI; character-card mode/import/export; starter content.
- Approvals/diff cards/vault git/snapshots; all proposal tools.
- PDF builder: Rulebook (house style) and General templates; page guardrails; template picker;
  recent builds; Open PDF; optional watermark front matter; portable pandoc/Tectonic setup +
  cache prewarm.
- Voice mode: UI two-switch control (VOICE ON/OFF + PTT/AUTO), local STT/TTS adapters; dependency
  prompts/warnings; graceful degradation.
- Themes/companions/fonts/watermark/PWA assets (public generic themes; clean branding).
- Library pipeline (`ingest.py`, `index.py`, `fetch_urls.py`) with no bundled data.
- Healthcheck, recovery, logs, config diagnostics.

---

## 9. Documentation, licensing, and release

- `README.md`: purpose, feature overview, screenshots, quick start, license summary, optional
  donation link, public/private edition distinction (no private content).
- Per-OS setup guides; model/provider guide; skills guide; character-card guide; manual/quickref;
  generic game-script lab how-to; themes developer guide; DEV architecture/API/testing guide.
- `LICENSE` (PolyForm Shield 1.0.0), content license notice (CC BY-SA 4.0), user-work clause,
  `THIRD_PARTY_NOTICES.md`, font licenses, generated-asset provenance.
- `tools/release_audit.py`: deny list for private edition terms/content, personal paths/names,
  secrets, large binaries, vault/library data, PDFs; check expected licenses/notices; run in CI.
- GitHub release archive with setup scripts; no bundled models/tool binaries/library data (setup
  downloads them with consent).

---

## 10. Phased implementation and acceptance criteria

### Phase 0 — Public scaffold and sanitized export
- Fresh repo/layout, `PLAN.md`/license/notices, generic seed docs/profiles/templates, exporter
  mappings + audit tool.
- **Done when:** public tree contains no private/PII/content leaks; fresh repo has clean history;
  audit passes; private build untouched.

### Phase 1 — Portable core, setup, models, providers, PDF/voice dependencies
- OS-agnostic paths/config; portable Python bootstrap; setup/launcher scripts; hardware
  detection; model catalog/downloads/slots; BYO/provider; provider warning preference; PDF/voice
  dependency installers and health/feature gating; Tectonic cache prewarm; voice adapters.
- **Done when:** setup + launch works from scripts on Linux/macOS/Windows; each backend runs a
  smoke chat; skipped PDF/voice clearly disables with warnings; provider warning + don't-warn
  works; healthcheck passes; core offline requests stay local.

### Phase 2 — Skills/tools, profile/character cards, Roleplay/Scene, Manuscript Editor
- Skills registry/import/GUI; tool registry + profile selection; expanded tools incl.
  `propose_append`; character-card schema/import-export/profile editor dual mode; starter
  skills/profiles; Roleplay & Scene starter; Save log button; Thoth default profile; Manuscript
  Editor workflow + tests.
- **Done when:** real Agent Skills-compatible skill imports; profile skill/tool allowlist
  enforced; character JSON/PNG import works; roleplay defaults to compact slot + larger context;
  log button writes valid committed Markdown; manuscript decline-edits preserves original append
  as-is and cancel/decline-append paths are side-effect safe; tests pass.

### Phase 3 — Desktop v1 parity, docs, release
- Full web UI/PDF/voice/library/themes/companions; generic docs/help (incl. game-script lab
  guide); model tier eval results; CI + release audit; README/screenshots; GitHub release.
- **Done when:** acceptance flows pass on all three OS scripts; no external network requests in
  offline mode; tests/audit pass; docs cover setup, skills, cards, models, providers, themes,
  dev; release archive ready.

### Phase 4 — Android APK track (later, separate)

**Goal:** a user-installable **Thoth Pocket Desk** APK that runs chat and the core writing workflow
locally without Termux, Debian proot, root, ADB, or a desktop companion. Reuse the existing web UI,
Markdown vault/profiles, skill packs, character-card formats, and API concepts; keep the public
build device-agnostic.

**Reference development target:** the private edition runs on a Snapdragon 855 / 12 GB / Android 12
phone with a locked bootloader. That device is a test target and benchmark reference, not a
hardcoded public-build configuration.

#### 4.1 Platform decision and non-goals

- Stay a **native Android app on stock Android**. Do not pursue a custom Rust kernel, bare-metal
  Linux, custom ROM, bootloader unlock, or root for the public build.
- On the reference device the US Snapdragon bootloader is locked, so custom kernels cannot boot.
  Even on unlockable SM8150 hardware, mainline Linux support is incomplete and Rust-for-Linux is
  kernel/driver infrastructure inside Linux, not a drop-in replacement kernel. Those paths are
  explicitly out of scope.
- Build efficiency through native Android APIs, JNI inference, adaptive defaults, and resource
  management — not through per-device code branches. No hardcoded CPU IDs, thread counts, context
  sizes, GPU models, paths, or OEM package lists in the shared app logic.

#### 4.2 Architecture

- **App shell:** Kotlin Android app + WebView reusing `thoth/web` assets. Preserve the existing
  local HTTP/SSE or equivalent JS bridge, with loopback-only binding, per-launch auth token, and
  the same Origin/Content-Type/CSP protections as desktop. No external web requests/CDN.
- **Inference:** embed `llama.cpp` through JNI in `arm64-v8a` native libraries (following the
  upstream `examples/llama.android` Kotlin API pattern). CPU is the always-available baseline;
  `x86_64` can be included in debug/emulator builds. Run streaming generation off the UI thread;
  evaluate an isolated `:inference` service/process if memory or crash isolation requires it.
- **Core backend:** port `pocketd` behavior to Kotlin (or a shared core selected during the MVP
  spike) for profiles, vault search/FTS5, proposals/approvals, library search, and chat tooling.
  Use SQLite + Android Storage Access Framework for the Markdown vault; keep existing file formats.
  No Python/Termux/proot dependency in the APK.
- **Native extras:** skills/character cards/roleplay/manuscript flows come first. Embeddings,
  library indexing, voice (STT/TTS), and PDF building are later native-packaging work; keep clear
  UI gating when unavailable.
- **Model packaging:** keep multi-GB model weights out of the base APK. Ship a small APK with the
  engine plus a model manager:
  - curated model catalog with size/quantization/context/license/source URL/SHA-256;
  - resumable background download with disk/free-RAM checks and hash verification;
  - offline import of a user-supplied `.gguf` via SAF or PC/ADB transfer (required for the
    airplane-mode private phone);
  - optional offline model bundle/asset pack if distribution needs it;
  - default/compact model slots, matching desktop Thoth concepts.
- **Backend control:** allow embedded llama.cpp (default), an external local
  `llama-server`/Ollama/LM Studio endpoint, and an OpenAI-compatible remote provider with the
  explicit vault-leaves-device warning. Expose engine version, model management, advanced
  settings, benchmark results, and redacted diagnostics logs.

#### 4.3 Portability and adaptive efficiency

The public APK must work across RAM tiers, CPU feature levels, Android versions, and GPU vendors.
Use a **safe universal default + capability probe + optional measured tuning** model:

- **Capability probe (cached per device + engine version):** CPU features exposed by
  `llama.cpp`/NDK (`fp16`, `dotprod`, `i8mm`, SVE/SME2), core topology/capacity rather than CPU
  indices, total/available RAM and low-RAM status, thermal status, and GPU/backend availability.
- **CPU engine portability:** compile one `arm64-v8a` engine with runtime kernel dispatch
  (`GGML_NATIVE=OFF` / multi-variant builds; no global `-march` that excludes older phones). Treat
  KleidiAI/Q4_0 as a measured build/profile option, not a guarantee; Q4_K_M remains the quality
  default. The Note 10+ benchmark (`~5.6–6.2 tok/s` decode, `~22–24 tok/s` prefill at 4 threads) is
  a reference point for validating the tuner, not a fixed target.
- **GPU backends are optional:** CPU is always the fallback. OpenCL (Adreno) and Vulkan libraries
  load dynamically only when present and after a self-test; do not assume Adreno, Qualcomm, or
  vendor OpenCL kernels. NPU/Hexagon paths are deferred unless a portable, maintainable backend
  emerges.
- **Capability-based defaults:** choose model tier from total *and* currently available RAM, not
  a fixed phone model. Example guidance: compact 1–2B / 4K context on ~6 GB devices; 2–3B /
  4–8K on ~8 GB; 4B / 8K default with 16K optional on 12 GB+ devices. Always keep headroom for
  Android and refuse/warn before a load that would trigger low-memory killing.
- **Memory and throughput hygiene:** mmap GGUF weights from app-private storage; avoid `mlock`;
  one chat model resident at a time; q4/q8 KV cache; flash attention; prompt-prefix cache across
  turns; small embed model on demand or resident only when needed; avoid redundant token buffers.
- **Auto-tuning:** offer an optional, clearly labeled short benchmark (~20–30 seconds) per
  model/device/engine version to choose threads/batch/quant/backend, cached and resettable. Never
  run a heavy benchmark silently at first launch; expose Auto/Balanced/Fast/Quality presets and
  let users override.
- **Android lifecycle:** foreground service only while loading/generating/running downloads or
  when the user opts into keeping a model loaded; stop idle work by default. Handle Android 13+
  notification permission and current foreground-service type rules. Respect thermal status and
  pause/throttle with a user-visible reason. Support Android 12 through current Android, OEM
  battery savers, varying System WebView versions, scoped storage, and **16 KB page-size native
  library alignment** for Android 15+.

#### 4.4 Optional dedicated-device setup (debloating)

Debloating is an optional helper, never an automatic core feature:

- The normal APK must work on a stock phone and is not granted package-management privileges.
  Keep ADB scripts and Shizuku/Device Owner support separate from core chat/model functionality.
- If productized, ship a generic **Dedicated Device Setup** assistant: back up/restore lists,
  dry-run, disable-before-uninstall, risk labels, never-touch core packages (SystemUI, WebView,
  package installer, DocumentsUI, telephony, etc.), and data-driven lists per OEM/Android version
  rather than a hardcoded Samsung list.
- Optional advanced routes are ADB command generation, Shizuku (user setup; re-activation after
  reboot), or Device Owner/kiosk provisioning for managed dedicated devices. Warn that debloating
  gives modest inference gains compared with model/quant/thread/prompt-cache tuning.

#### 4.5 Milestones

1. **4.0 JNI spike:** build the upstream-style Android llama binding for `arm64-v8a`/API 28–31;
   benchmark Qwen3.5 2B/4B Q4_K_M and Q4_0 (and optional OpenCL) on the reference phone; record
   tok/s, load time, RAM, thermals; verify 16 KB page alignment and an emulator/debug build.
2. **4.1 Native MVP:** Kotlin + WebView shell, local API bridge, profiles/vault/SQLite, JNI chat
   streaming, foreground-service lifecycle, model import/delete, redacted logs. Verify chat,
   profile switching, vault search, and approval-only edits offline.
3. **4.2 Adaptive backend:** capability probe, capability-based defaults, optional benchmark
   tuner, model catalog/downloader with checksums, model slots, external local/remote endpoints,
   optional GPU backends with automatic CPU fallback.
4. **4.3 Native feature parity:** skills, character cards, Roleplay & Scene, manuscript flow,
   library/embeddings, then voice and PDF packaging as native work allows.
5. **4.4 Public APK release:** signed `arm64-v8a` APK + model guidance/checksums, test matrix
   covering Android 12/14/15/16, 6/8/12 GB RAM tiers, Snapdragon and Mali/non-Qualcomm devices,
   16 KB page-size devices, no-GPU fallback, offline import/download, upgrade/uninstall, and
   stock-phone (non-debloated) operation.

**Done when:** the APK installs and runs chat offline without Termux/root/ADB; models can be
downloaded, imported, switched, deleted, benchmarked, and configured; CPU fallback and adaptive
defaults work on low- and high-RAM devices across vendors; no Note 10+-specific assumptions leak
into the public build; core features pass the device matrix and public release audit.

---

## 11. Testing and verification

- Unit/API suite covering: config/paths, setup helpers, model catalog/slots, provider warning,
  profiles, character-card import/export, skills import/frontmatter validation, tool registry/
  enforcement, vault indexing/search, library search/read, proposals (edit/new/move/delete/
  append), PDF build/templates/guardrails, voice adapters (mocked), manuscript editor flows,
  roleplay log export, release audit.
- Real-build smoke tests on desktop environments and the mobile edition; PDF page/bbox checks
  for generated docs.
- Browser QA for all panels/themes/V2/companions/reduced motion/no-external requests.
- CI runs tests + release audit; manual checklist for OS setup scripts and optional dependency
  install/cancel paths.

---

## 12. Later / explicitly deferred

- Full/hybrid native APK release beyond the Phase 4 track (Phase 4 defines the Android MVP and
  adaptive model/backend plan).
- Developer tool plugins / executable user tools.
- Bundled reference-library packages or prebuilt indexes.
- Optional re-integration of a platform-specific script lab after generic tooling matures.
- Packaging desktop launchers into single-file binaries/installers.
- Vision/multimodal features.
- Any additional model families beyond Qwen-first shelf (BYO always available).

---

## 13. Open implementation notes

- **Roleplay reference:** Elodine’s “Stop Fighting Your LLM: The Prompt Engineering RolePlayers
  Hide From Suits” — encode specific techniques once notes/key takeaways are provided; v1 skill
  starts with character card/scene framing, agency boundaries, continuity, and prose protocol.
- **Model eval:** validate tier/quant choices and context budgets before locking published shelf;
  prefer Qwen-family defaults while allowing BYO alternatives.
- **Character card formats:** test import/export with common JSON (TavernAI/SillyTavern V2-style)
  and PNG metadata cards; keep native Markdown canonical.
- **Packaging:** portable runtimes/tools are downloaded during setup; single-file packaging can
  be evaluated after v1 scripts stabilize.

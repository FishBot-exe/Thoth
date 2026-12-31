# Thoth Workbench Manual

Thoth Workbench is a local-first writing, research, and tabletop-design workbench. This manual
covers the desktop app; see `QUICKSTART.md` for installation and `DEV.md` for development.

## 1. First run

Run `bin/setup.sh` (Linux/macOS) or `bin/setup.ps1` (Windows), then launch with `bin/thoth` /
`bin\thoth.cmd`. Setup chooses a vault folder, configures a model backend (local Qwen shelf,
BYO `llama-server`/GGUF, auto-detected local Ollama, or an OpenAI-compatible provider), and offers
optional PDF and voice toolchains. Skipping optional tools leaves their controls disabled with a
status explanation.

## 2. Main window

- **Profile selector:** active assistant or character card. Profiles control model slot, system
  prompt, skills, tools, and hidden scene planning.
- **Conversation / One-shot:** Conversation maintains history; One-shot answers each message
  independently.
- **Status pill:** active model, context, memory, and local vs remote endpoint. Click for details.
- **Search:** full-text vault/library search, result snippets, source viewer, library docs tab,
  and Reindex.
- **Build:** build a vault Markdown file to PDF with **Rulebook** or **General** templates.
- **Profiles:** create/edit profiles, manage skills/tools, import/export character cards.
- **Themes:** click the Thoth brand to choose a theme, toggle the companion, and pick a companion.

## 3. Chat and tools

Messages stream from the configured backend. Tool calls are shown as status lines; vault/library
answers include `[S#]` source cards you can open. File changes never happen directly: they create
approval cards showing the diff/path. Accept applies the change, snapshots the previous bytes,
and commits to the private vault git repository; Reject leaves files unchanged. Protected areas
(`00-system`, `originals`, hidden paths) cannot be edited.

## 4. Profiles, skills, and cards

Profiles are Markdown files in `<vault>/00-system/profiles/` and can also be edited in Obsidian.
Use the profile editor to select a model slot, temperature/top-p/max tokens/context, skills,
tools, and (for character cards) the character card fields. Import skills from a local folder,
zip, or Git URL. Import character cards from JSON or PNG with embedded metadata; export JSON or
native Markdown. See `SKILLS.md` and `CHARACTER-CARDS.md`.

## 5. Roleplay & Scene

The **Roleplay & Scene** starter is a character-card profile using the `compact` model slot and
`roleplay-scene` skill. It keeps player agency, continuity, tone, and pacing in mind. Enable
**Hidden scene planning** in the profile editor to let the model keep a private direction plan
that is never shown in chat or saved logs. Click **Save log** in the composer to write a full
transcript to `<vault>/sessions/YYYY-MM-DD-<profile>-<slug>.md`.

## 6. Manuscript Editor

Tick **Append to document** and choose a writable Markdown file. The first flagged turn asks the
model for a brief mechanical-error review only (read-only tools). Reply with edits, as-is, or
cancel. Accept-edits proposes cleaned text; as-is proposes the exact original passage unchanged;
cancel creates no proposal. Every append needs approval and checks that the target did not change
after the proposal. See `SKILLS.md` for details.

## 7. PDF builds

The **Rulebook** template provides cover/TOC/parchment/callouts; **General** provides a clean
document layout with image embedding and wrapping for paths/tables/code. YAML front matter may
set title, subtitle, version, date, author, credits, highlights, toc, cover, type, and optional
`watermark: thoth` (General). Missing PDF tools disable Build with a clear message.

## 8. Voice mode

Use the VOICE switch to enable microphone input and TTS; choose PTT (hold to talk) or AUTO
(voice activity). If whisper/ffmpeg/Piper models are absent, voice reports the missing pieces and
falls back gracefully where possible.

## 9. Privacy and offline operation

Local models, Ollama, and local endpoints keep content on-device. Remote provider mode is marked
`remote` and warns before sending message/vault/library content off-device; tick “Don’t warn me
again” to persist that preference in config. No vault content, model weights, or library data is
prebundled in the public repository.

## 10. Troubleshooting

Run `thoth healthcheck`. Missing PDF/voice dependencies can be installed by re-running setup or
`thoth setup --install-pdf` / `--install-voice`. Check the config path from `thoth healthcheck`
(`~/.config/thoth/config.json` on Linux, `%APPDATA%\Thoth\config.json` on Windows, Application
Support on macOS). Use `thoth discover` to inspect local Ollama/llama-server/GGUF availability.

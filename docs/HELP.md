# Help & UI Guide

Thoth Workbench is a local web app served by `thoth run`. Everything happens on your device unless
you explicitly configure a remote provider; local models/Ollama endpoints stay local.

## Main screen

- **Profile selector** (top left) — choose the active assistant, character card, or Roleplay &
  Scene profile. The profile controls the model slot, system prompt, skills, and allowed tools.
- **Conversation / One-shot** — Conversation keeps history; One-shot answers each message
  independently. Both share the same vault tools and proposal safety.
- **Status pill** — shows the active model, context, free memory, and whether the model is remote
  or a local endpoint. Click it for details.
- **Search** — search the vault and reference library; click a result to open the source viewer.
- **Build PDF** — choose a Markdown file and the **Rulebook** or **General** template. If PDF tools
  are missing, the panel explains which dependency is missing.
- **Profiles** — create/edit profiles, select skills and tools, manage/import skills, import
  character JSON/PNG cards, and export cards.
- **Themes** (click the Thoth brand) — switch themes and companions; companion visibility can be
  toggled per browser.

## Composer

- **Send / Stop** — streamed replies can be stopped; partial text stays in the chat.
- **Voice** — toggle voice; use PTT (hold to talk) or AUTO mode. If voice tools are missing, the
  controls explain what to install with `thoth setup`.
- **Append to document** — tick this and choose an existing Markdown working document to run the
  Manuscript Editor flow (review mechanical errors first, then propose an append). See
  `docs/SKILLS.md`.
- **Save log** — manually write the full conversation to
  `sessions/YYYY-MM-DD-<profile>-<slug>.md` in the vault.
- **Clear** — clears the active conversation or one-shot history and starts a fresh conversation
  id (and fresh hidden planning state).

## Proposals and safety

File changes are always proposals until you accept them. Each card shows a diff, the file path,
and Accept/Reject. Accepted edits snapshot the previous file and commit to the private vault git
repo. Protected folders (`00-system`, `originals`, hidden folders) cannot be edited. Append,
move, and delete proposals also verify the target revision before applying.

## Troubleshooting

| Symptom | Fix |
|---|---|
| Status says unreachable or model unavailable | Run `thoth healthcheck`; start Ollama/llama-server or re-run `thoth setup`; model server logs are written under the configured `logs_dir`. |
| Build PDF unavailable | Run `thoth setup --install-pdf` or install Pandoc + Tectonic; then reopen Build. |
| Voice button unavailable | Run `thoth setup --install-voice` or install ffmpeg, whisper.cpp, Piper, and models. |
| Remote provider warning appears every message | It is a safety prompt for off-device content; tick “Don’t warn again” or use a local Ollama/llama endpoint. |
| Ollama not listed in setup | Start Ollama and `ollama pull <model>`, then run `thoth discover` or `thoth setup` again. |
| Skills missing | Check `00-system/skills/` in the vault; import a `SKILL.md` folder/zip/Git URL from Profiles. |

## Logs & diagnostics

Click **Logs** in the top bar to open the **Logs & Diagnostics** panel. It shows app/model log tails
and diagnostics (version, platform, backend/provider summary without keys, tools availability,
profiles/skills, index/library/git status) plus client environment details. API keys and
home/app paths are redacted. Use **Copy logs** or **Download .txt** and attach the text to a test
report or issue; **Refresh** reloads the latest data.

See `docs/SKILLS.md`, `docs/MODELS.md`, `docs/PROVIDERS.md`, `docs/GAME-SCRIPT-LAB.md`, and
`docs/RELEASE.md`.

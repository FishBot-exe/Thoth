# Windows 11 Smoke Test (Gaming Drive + Local Ollama)

This checklist is for validating a release candidate on a Windows 11 machine that reaches the
repository on the gaming drive over Ethernet (a mapped drive or a UNC path such as
`\\<server>\<share>\projects\thoth-workbench`) and has a local Ollama instance running.

## Before starting

1. On Windows, confirm Ollama is running and has at least one model:
   ```powershell
   ollama list
   Invoke-RestMethod http://127.0.0.1:11434/api/tags | ConvertTo-Json -Depth 4
   ```
2. Open PowerShell at the repo root (mapped drive recommended; UNC works in PowerShell/pwsh).
3. Optional: test the detector without changing config:
   ```powershell
   .\bin\thoth.cmd discover
   .\bin\thoth.cmd discover --json
   ```
   If direct execution is blocked on the mapped/UNC share, use `cmd /c .\bin\thoth.cmd ...`
   or `powershell -ExecutionPolicy Bypass -File .\bin\thoth.ps1 ...`.

## Installer / setup

```powershell
powershell -ExecutionPolicy Bypass -File .\bin\setup.ps1
```

Expected:
- Portable Python 3.11+ is detected or downloaded into `%LOCALAPPDATA%\Thoth\runtime`.
- Setup logs `Detected local Ollama at http://127.0.0.1:11434` with the pulled model names.
- The backend menu includes **Use detected Ollama (...)**.
- Choosing it saves `backend: "provider"` with `provider.local: true`,
  `provider.base_url: "http://127.0.0.1:11434/v1"`, and `warn_on_vault_send: false`.
- Vault created at `%USERPROFILE%\ThothVault` (or your chosen path) with seed profiles and starter
  README; no admin rights used.
- PDF toolchain install/skip and voice install/skip prompts behave; skipping shows UI gating.

Alternative non-interactive setup for a clean config:
```powershell
.\bin\thoth.cmd setup --yes --backend ollama --ollama-url http://127.0.0.1:11434 `
  --ollama-model "<model-name-from-ollama-list>" --skip-embed
```
(or `--backend local --tier mobile --no-download` to test the local shelf config without a large
download).

## Healthcheck + automated smoke

```powershell
.\bin\thoth.cmd healthcheck
powershell -ExecutionPolicy Bypass -File .\tools\windows_smoke.ps1
# full check including PDF build and a chat call against Ollama:
powershell -ExecutionPolicy Bypass -File .\tools\windows_smoke.ps1 -TestPdf -TestChat
```

`windows_smoke.ps1` starts the server on a spare localhost port, checks `/api/health`,
`/api/status`, `/api/profiles`, `/api/skills`, `/api/tools`, `/api/vault/markdown`, and the static
UI, then stops the server. `-TestPdf` builds a PDF with the General template; `-TestChat` sends a
short message through the configured local Ollama endpoint.

## Manual UI + feature checks

```powershell
.\bin\thoth.cmd run
```

- Status pill shows the local model with `· local endpoint` and **no remote warning modal**.
- Profiles: open Roleplay & Scene; check character-card fields, skills/tools checklists, hidden
  scene planning toggle; import a JSON/PNG card; import a `SKILL.md` folder/zip/Git URL.
- Chat: send a message; verify streaming/stop, tool call/source excerpt, citation `[S#]`.
- Manuscript Editor: tick Append to document, pick a `.md` file, send a short passage, answer
  as-is, accept the proposal, verify appended text and chat history unchanged.
- Save log writes `sessions/YYYY-MM-DD-<profile>-<slug>.md` and commits.
- Build PDF panel: build a General PDF with the configured toolchain.
- Themes/companions switch, voice controls report status, reload page has no console errors and no
  external network requests.

## Report back

Record:
- Windows/Ollama versions, model name, repo path type (mapped drive vs UNC),
- `setup.ps1`/`thoth.cmd` output (especially Python bootstrap and Ollama detection),
- `windows_smoke.ps1` result and any failed endpoint/feature,
- PDF/voice tool install outcome and any path/space issues in the repo/vault paths.

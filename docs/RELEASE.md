# Release Checklist & Process

This document covers building and verifying a source release **before** publishing it. Stable
releases should be tagged/published after the maintainer has signed off on the OS smoke tests
below; public preview releases may be published earlier with known limitations documented in
the release notes.

## 1. Pre-release checks

```bash
cd thoth
PYTHONPATH=. python3 -m unittest discover -s tests -v
cd ..
python3 tools/release_audit.py --root . --denylist /path/to/private-denylist.txt
```

- All tests pass; release audit reports no disallowed files/patterns.
- Private→public export (if used) has been refreshed so public Phase 1+ work is not regressed and
  the denylist still matches zero private terms.
- No model weights, user PDFs, private vault content, prebuilt library indexes, secrets, or PII
  are in the tree.
- Docs are current: `README.md`, `docs/QUICKSTART.md`, OS setup guides, `MODELS.md`,
  `PROVIDERS.md`, `SKILLS.md`, `HELP.md`, `GAME-SCRIPT-LAB.md`, `MODEL-EVALS.md`, `DEV.md`.

## 1b. Build packaged installers

For end-user installers, build the self-contained Windows `.exe` and Linux `.tar.gz` installer
with `python3 tools/build_installers.py` (see `docs/INSTALLERS.md`). Test the Windows installer on
Windows 11 and the Linux `install.sh` on Linux before publishing. Packaging does not include
models or optional tool binaries.

## 2. Build release archives

Use the helper (writes outside the repo so audit stays clean):

```bash
python3 tools/build_release.py --out-dir ../thoth-workbench-release
```

It validates the audit, writes `thoth-workbench-v{VERSION}.tar.gz`,
`thoth-workbench-v{VERSION}.zip`, and `SHA256SUMS.txt`. Extract each archive into a clean temp
directory and re-run the unit tests and audit from the extracted copy.

## 3. OS smoke tests (manual, before publish)

### Linux
- Run `./bin/setup.sh` in a clean user environment / temp XDG dirs.
- Test local shelf (no-download or small download), provider, and local Ollama auto-detect.
- Test optional PDF install/skip and voice install/skip; verify UI gating messages.
- Build a PDF with both templates; verify one-page overview/README build.
- Start `./bin/thoth run`, check main UI, profiles, skills, cards, Manuscript Editor, Save log,
  voice status, themes/companions, and no external network requests.

### Windows 11 (network drive + local Ollama)
Run from the repo on the gaming drive (mapped drive or UNC path), with Ollama running locally:

```powershell
ollama list
powershell -ExecutionPolicy Bypass -File .\bin\setup.ps1
# choose "Use detected Ollama (...)" when offered, or ensure Ollama auto-detect logs the models
.\bin\thoth.cmd healthcheck
powershell -ExecutionPolicy Bypass -File .\tools\windows_smoke.ps1 -TestPdf -TestChat
.\bin\thoth.cmd run
```

- Confirm `bin\setup.ps1` bootstraps/uses portable Python under `%LOCALAPPDATA%\Thoth\runtime`.
- Confirm Ollama models are auto-detected and config uses a local endpoint (no remote warning).
- Confirm PDF tools install or skip cleanly and a General PDF builds.
- Confirm chat, vault search/citation, proposal edit, profiles/skills/cards, Save log, and themes
  work with the local Ollama model.
- Record results and any Windows-specific installer issues.

See `docs/TESTING-WINDOWS.md` for the detailed checklist.

### macOS
- Repeat the Linux setup/smoke flow with `./bin/setup.sh`; check Apple unified-memory tier
  recommendation and PDF/voice optional tools.

## 4. Tag and publish (manual gate)

Only after sign-off:

1. Confirm `VERSION` in `thoth/server/thothd.py` matches the intended release.
2. Commit any final doc/test fixes; ensure `git status` is clean.
3. Create a signed/annotated tag (e.g. `v0.3.0`) and push.
4. Create the GitHub release with the built archives, `SHA256SUMS.txt`, release notes, and license
   notice links (PolyForm Shield 1.0.0 code; CC BY-SA 4.0 docs/art; "your work is yours").
5. Never attach model weights, user library data, or private edition content.

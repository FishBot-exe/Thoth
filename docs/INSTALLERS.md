# Packaged Installers

## Download

Prebuilt installers are published on
[GitHub Releases](https://github.com/FishBot-exe/Thoth/releases/latest). Each release includes
`Thoth-Workbench-Setup-v<VERSION>.exe`, `Thoth-Workbench-Linux-x86_64-v<VERSION>.tar.gz`,
source archives, and `SHA256SUMS.txt`.

## Build

`tools/build_installers.py` builds a self-contained Windows installer and a Linux installer
archive. Both bundle a SHA-256-verified portable Python runtime so testers do not need Python
preinstalled. No models, PDF/voice tools, reference library data, or prebuilt
indexes are bundled; first-run setup downloads optional components with user consent.

## Windows (NSIS `.exe`)

Artifact: `Thoth-Workbench-Setup-v<VERSION>.exe`

The installer is not code-signed yet. Windows SmartScreen may require **More info → Run anyway**
after verifying the release checksum.

- Per-user install under `%LOCALAPPDATA%\Programs\Thoth Workbench`; no administrator rights.
- Bundles `runtime\python\python.exe`; launchers automatically prefer the bundled runtime.
- Start Menu entries: **Thoth Workbench** and **Thoth Workbench Setup**; Desktop shortcut for the app.
- **Upgrades/reinstalls:** if an existing Thoth Workbench install is found in the per-user
  uninstall registry, the installer asks before continuing, runs the old uninstaller in silent
  mode to replace program files, and installs the new version. Your vault, config, models,
  tools, and profiles are preserved.
- **Components page:** by default the installer offers **Back up existing vault profiles**
  (recommended, checked), which copies the configured vault's `00-system/profiles/` into
  `<vault>/00-system/profile-backups/<timestamp>/`. An optional, unchecked-by-default section
  **Update bundled starter profiles** replaces the bundled starter profile files in the vault
  with the new version's copies; it always creates a profile backup first and never touches
  custom profile files. Leave it unchecked to keep edited default profiles untouched.
- The finish page offers to run the setup wizard. The wizard auto-detects local Ollama and can
  configure a local vault, backend/model, and optional PDF/voice tools.
- Uninstall removes app files and shortcuts; it preserves your vault, `%APPDATA%\Thoth` config, and
  `%LOCALAPPDATA%\Thoth` data/models/tools.

Profile management can also be run manually from the installed app (or any launcher):

```powershell
.\bin\thoth.cmd profiles backup
.\bin\thoth.cmd profiles sync                         # add missing starter profiles only
.\bin\thoth.cmd profiles sync --update-defaults       # update starters after automatic backup
```

Manual test:

1. Copy/open `Thoth-Workbench-Setup-v0.3.0.exe` on Windows 11; run it and keep the default
   per-user install path.
2. Leave **Run Thoth Workbench setup wizard now** checked on the finish page.
3. In the setup wizard: choose **Use detected Ollama (...)** if Ollama is running, choose a local
   vault, install PDF tools (to test Build PDF), and skip or install voice tools.
4. Launch **Thoth Workbench** from the Start Menu (or `.\\bin\\thoth.cmd run` in the install
   folder). Verify chat, **Logs** button (Copy/Download), Build PDF, and the feature checklist in
   `docs/TESTING-WINDOWS.md`.
5. Test **Uninstall Thoth Workbench** from Installed Apps/Settings; confirm app files/shortcuts are
   removed while your vault/config/data remain.

## Linux (`.tar.gz` installer)

Artifact: `Thoth-Workbench-Linux-x86_64-v<VERSION>.tar.gz`

```bash
tar -xzf Thoth-Workbench-Linux-x86_64-v0.3.0.tar.gz
./thoth-workbench/install.sh
```

- Installs to `~/.local/share/thoth-workbench` (override with `THOTH_INSTALL_DIR`).
- Creates `~/.local/bin/thoth-workbench` plus application-menu entries for **Thoth Workbench** and
  **Thoth Workbench Setup**. Ensure `~/.local/bin` is on `PATH` for the command.
- Run `~/.local/bin/thoth-workbench setup` for first-run configuration (or the setup desktop entry).
- Bundled runtime: `<install>/runtime/python/bin/python3`; launchers prefer it automatically.
- Re-running `install.sh` updates the installed app files; user vault/config/data outside the
  install folder remain untouched.

## Building installers

On a Linux build host:

```bash
# One-time NSIS availability for cross-building the Windows .exe:
# install the `nsis` package, or download/extract nsis + nsis-common .debs and pass paths:
#   --makensis /path/to/usr/bin/makensis --nsis-dir /path/to/usr/share/nsis
python3 tools/build_installers.py --target all --out-dir ../thoth-installers \
  [--makensis /path/to/makensis] [--nsis-dir /path/to/nsis-share]
```

Outputs default outside the repository (to keep the release audit clean):

- `Thoth-Workbench-Setup-v<VERSION>.exe`
- `Thoth-Workbench-Linux-x86_64-v<VERSION>.tar.gz`
- `SHA256SUMS.txt`

The builder runs `tools/release_audit.py` first, downloads Python-build-standalone assets from
GitHub Releases only after verifying their published SHA-256 digest, caches downloads in
`~/.cache/thoth-build`, and skips `thoth/tests/`, `.github/`, and private/local data. macOS `.pkg`
packaging is not included in this pass; use `tools/build_release.py` for the source archive.

## Logs for test reports

Inside the app, click **Logs** in the top bar. **Copy logs** puts the redacted diagnostics and log
tails on the clipboard and **Download .txt** saves `thoth-logs-YYYYMMDD-HHMMSS.txt` for attaching
to a test report or issue. API keys and home/app paths are redacted automatically.

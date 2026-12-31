# Setup — Windows

Thoth Workbench bootstraps a portable Python runtime into `%LOCALAPPDATA%\Thoth\runtime`.

## Quick start (PowerShell)

```powershell
cd thoth-workbench
powershell -ExecutionPolicy Bypass -File .\bin\setup.ps1
.\bin\thoth.cmd run
```

`bin/setup.ps1` detects Python 3.11+ (via portable runtime, `py -3`/`python`, or downloads
a SHA-256-verified portable Python), detects NVIDIA GPU via `nvidia-smi` or CPU fallback
(AMD detection is available on Linux), recommends a model tier, auto-detects
local Ollama (`http://127.0.0.1:11434`) / running llama-server / nearby GGUF files, configures
your vault and backend, and offers portable PDF/voice tool installation. No administrator rights
are required. Running from a mapped network drive or UNC path works; keep the vault and runtime on
local paths.

For a Windows 11 machine with local Ollama on the gaming drive, see
[`TESTING-WINDOWS.md`](TESTING-WINDOWS.md) and run:

```powershell
.\bin\thoth.cmd discover
.\bin\thoth.cmd healthcheck
powershell -ExecutionPolicy Bypass -File .\tools\windows_smoke.ps1 -TestPdf -TestChat
```

PowerShell launcher alternative:

```powershell
.\bin\thoth.ps1 run
```

If PDF or voice tool installation is declined or fails, the UI shows which feature is
unavailable and why; all other features continue to work. Provider mode warns before sending
vault content off-device and includes a “don’t warn again” option.

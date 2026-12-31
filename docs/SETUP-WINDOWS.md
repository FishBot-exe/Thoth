# Setup — Windows

Thoth Workbench bootstraps a portable Python runtime into `%LOCALAPPDATA%\Thoth\runtime`.

## Quick start (PowerShell)

```powershell
cd thoth-workbench
powershell -ExecutionPolicy Bypass -File .\bin\setup.ps1
.\bin\thoth.cmd run
```

`bin/setup.ps1` detects Python 3.11+ (via `py -3`/`python` or downloads portable Python),
detects NVIDIA/AMD GPU or CPU fallback, recommends a model tier, configures your vault and
backend, and offers portable PDF/voice tool installation. No administrator rights are required.

PowerShell launcher alternative:

```powershell
.\bin\thoth.ps1 run
```

If PDF or voice tool installation is declined or fails, the UI shows which feature is
unavailable and why; all other features continue to work. Provider mode warns before sending
vault content off-device and includes a “don’t warn again” option.

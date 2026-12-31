$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$DataDir = Join-Path $env:LOCALAPPDATA "Thoth"
$RuntimePy = Join-Path $DataDir "runtime\python\python.exe"
$Py = $null
if (Test-Path $RuntimePy) { $Py = $RuntimePy }
elseif (Get-Command py -ErrorAction SilentlyContinue) { $Py = "py" ; $pre = @("-3") }
elseif (Get-Command python -ErrorAction SilentlyContinue) { $Py = "python" }
if (-not $Py) { Write-Error "Python 3.11+ not found. Run bin\setup.ps1 first."; exit 1 }
if ($pre) { & $Py @pre "$Root\thoth\cli.py" @args } else { & $Py "$Root\thoth\cli.py" @args }
exit $LASTEXITCODE

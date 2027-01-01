$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$LocalData = $env:LOCALAPPDATA
if (-not $LocalData) { $LocalData = [Environment]::GetFolderPath("LocalApplicationData") }
$RuntimePy = Join-Path $LocalData "Thoth\runtime\python\python.exe"
$BundledPy = Join-Path $Root "runtime\python\python.exe"
$Py = $null
$pre = @()
if (Test-Path $BundledPy) { $Py = $BundledPy }
elseif (Test-Path $RuntimePy) { $Py = $RuntimePy }
if (-not $Py -and (Get-Command py -ErrorAction SilentlyContinue)) {
  & py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3,11) else 1)" 2>$null
  if ($LASTEXITCODE -eq 0) { $Py = "py"; $pre = @("-3") }
}
if (-not $Py -and (Get-Command python -ErrorAction SilentlyContinue)) {
  & python -c "import sys; sys.exit(0 if sys.version_info >= (3,11) else 1)" 2>$null
  if ($LASTEXITCODE -eq 0) { $Py = "python" }
}
if (-not $Py) { Write-Error "Python 3.11+ not found. Run bin\setup.ps1 first."; exit 1 }
if ($pre) { & $Py @pre "$Root\thoth\cli.py" @args } else { & $Py "$Root\thoth\cli.py" @args }
exit $LASTEXITCODE

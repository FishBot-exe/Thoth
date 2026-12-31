$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$DataDir = Join-Path $env:LOCALAPPDATA "Thoth"
$RuntimeDir = Join-Path $DataDir "runtime"
$RuntimePy = Join-Path $RuntimeDir "python\python.exe"
$Py = $null
$pre = @()
if (Test-Path $RuntimePy) { $Py = $RuntimePy }
elseif (Get-Command py -ErrorAction SilentlyContinue) { $Py = "py"; $pre = @("-3") }
elseif (Get-Command python -ErrorAction SilentlyContinue) { $Py = "python" }
if ($Py) {
  & $Py @pre -c "import sys; sys.exit(0 if sys.version_info >= (3,11) else 1)" 2>$null
  if ($LASTEXITCODE -ne 0) { $Py = $null; $pre = @() }
}
if (-not $Py) {
  Write-Host "Python 3.11+ not found; bootstrapping portable Python into $RuntimeDir ..."
  $api = "https://api.github.com/repos/astral-sh/python-build-standalone/releases/latest"
  $rel = Invoke-RestMethod -Uri $api -Headers @{ "User-Agent" = "ThothWorkbench" }
  $asset = $rel.assets | Where-Object { $_.name -match "x86_64-pc-windows-msvc-install_only\.tar\.gz$" } | Select-Object -First 1
  if (-not $asset) { Write-Error "No portable Python asset found. Install Python 3.11+ manually and re-run."; exit 1 }
  $tmp = Join-Path $env:TEMP ("thoth-python-" + [guid]::NewGuid().ToString("N"))
  New-Item -ItemType Directory -Force -Path $tmp | Out-Null
  $arc = Join-Path $tmp "python.tar.gz"
  Write-Host "Downloading $($asset.browser_download_url)"
  Invoke-WebRequest -Uri $asset.browser_download_url -OutFile $arc -UseBasicParsing
  New-Item -ItemType Directory -Force -Path $RuntimeDir | Out-Null
  tar -xzf $arc -C $RuntimeDir
  Remove-Item -Recurse -Force $tmp
  if (-not (Test-Path $RuntimePy)) { Write-Error "Portable Python unpack failed; expected $RuntimePy"; exit 1 }
  $Py = $RuntimePy
}
& $Py @pre "$Root\thoth\cli.py" setup @args
exit $LASTEXITCODE

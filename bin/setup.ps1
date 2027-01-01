$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$LocalData = $env:LOCALAPPDATA
if (-not $LocalData) { $LocalData = [Environment]::GetFolderPath("LocalApplicationData") }
$DataDir = Join-Path $LocalData "Thoth"
$RuntimeDir = Join-Path $DataDir "runtime"
$RuntimePy = Join-Path $RuntimeDir "python\python.exe"
$BundledPy = Join-Path $Root "runtime\python\python.exe"
try { [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12 } catch { }
$Py = $null
$pre = @()
if (Test-Path $BundledPy) {
  & $BundledPy -c "import sys; sys.exit(0 if sys.version_info >= (3,11) else 1)" 2>$null
  if ($LASTEXITCODE -eq 0) { $Py = $BundledPy }
}
if (-not $Py -and (Test-Path $RuntimePy)) {
  & $RuntimePy -c "import sys; sys.exit(0 if sys.version_info >= (3,11) else 1)" 2>$null
  if ($LASTEXITCODE -eq 0) { $Py = $RuntimePy }
}
if (-not $Py -and (Get-Command py -ErrorAction SilentlyContinue)) {
  & py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3,11) else 1)" 2>$null
  if ($LASTEXITCODE -eq 0) { $Py = "py"; $pre = @("-3") }
}
if (-not $Py -and (Get-Command python -ErrorAction SilentlyContinue)) {
  & python -c "import sys; sys.exit(0 if sys.version_info >= (3,11) else 1)" 2>$null
  if ($LASTEXITCODE -eq 0) { $Py = "python" }
}
if (-not $Py) {
  Write-Host "Python 3.11+ not found; bootstrapping portable Python into $RuntimeDir ..."
  if (-not (Get-Command tar -ErrorAction SilentlyContinue)) {
    Write-Error "tar is required to unpack portable Python. Install Python 3.11+ manually and re-run."
    exit 1
  }
  $api = "https://api.github.com/repos/astral-sh/python-build-standalone/releases/latest"
  $rel = Invoke-RestMethod -Uri $api -Headers @{ "User-Agent" = "ThothWorkbench" }
  $asset = $rel.assets | Where-Object { $_.name -match "x86_64-pc-windows-msvc-install_only\.tar\.gz$" } | Select-Object -First 1
  if (-not $asset) { Write-Error "No portable Python asset found. Install Python 3.11+ manually and re-run."; exit 1 }
  $digest = [string]$asset.digest
  if (-not $digest.StartsWith("sha256:")) {
    Write-Error "No published SHA-256 digest for portable Python asset; refusing unverified download."
    exit 1
  }
  $tmp = Join-Path $env:TEMP ("thoth-python-" + [guid]::NewGuid().ToString("N"))
  New-Item -ItemType Directory -Force -Path $tmp | Out-Null
  $arc = Join-Path $tmp "python.tar.gz"
  Write-Host "Downloading $($asset.browser_download_url)"
  Invoke-WebRequest -Uri $asset.browser_download_url -OutFile $arc -UseBasicParsing
  $actual = (Get-FileHash -Algorithm SHA256 -Path $arc).Hash.ToLowerInvariant()
  $expected = $digest.Substring(7).ToLowerInvariant()
  if ($actual -ne $expected) {
    Remove-Item -Recurse -Force $tmp
    Write-Error "Portable Python checksum mismatch (expected $expected, got $actual)"
    exit 1
  }
  New-Item -ItemType Directory -Force -Path $RuntimeDir | Out-Null
  tar -xzf $arc -C $RuntimeDir
  Remove-Item -Recurse -Force $tmp
  if (-not (Test-Path $RuntimePy)) { Write-Error "Portable Python unpack failed; expected $RuntimePy"; exit 1 }
  $Py = $RuntimePy
}
& $Py @pre "$Root\thoth\cli.py" setup @args
exit $LASTEXITCODE

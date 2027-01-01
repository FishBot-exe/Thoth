param(
  [string]$Config = "",
  [int]$Port = 8097,
  [switch]$TestPdf,
  [switch]$TestChat,
  [switch]$Json
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$LocalData = $env:LOCALAPPDATA
if (-not $LocalData) { $LocalData = [Environment]::GetFolderPath("LocalApplicationData") }
$RuntimePy = Join-Path $LocalData "Thoth\runtime\python\python.exe"
$Pre = @()
if (Test-Path $RuntimePy) {
  $Py = $RuntimePy
} elseif (Get-Command py -ErrorAction SilentlyContinue) {
  $Py = "py"; $Pre = @("-3")
} elseif (Get-Command python -ErrorAction SilentlyContinue) {
  $Py = "python"
} else {
  Write-Host "FAIL: Python 3.11+ not found. Run bin\setup.ps1 first."
  exit 1
}
$Cli = Join-Path $Root "thoth\cli.py"
$Script:Failures = 0
$Script:Results = @()

function Record([string]$Name, [bool]$Ok, [string]$Detail = "") {
  if ($Ok) {
    Write-Host "PASS  $Name" $(if ($Detail) { ": $Detail" } else { "" })
    $Script:Results += [pscustomobject]@{ name = $Name; ok = $true; detail = $Detail }
  } else {
    Write-Host "FAIL  $Name" $(if ($Detail) { ": $Detail" } else { "" })
    $Script:Results += [pscustomobject]@{ name = $Name; ok = $false; detail = $Detail }
    $Script:Failures += 1
  }
}

Write-Host "Thoth Workbench Windows smoke test"
Write-Host "Repo root: $Root"
Write-Host "Python: $Py $($Pre -join ' ')"

if (-not $Config) {
  $DefaultCfg = Join-Path $env:APPDATA "Thoth\config.json"
  if (Test-Path $DefaultCfg) { $Config = $DefaultCfg }
}

# 1. Discovery (Ollama / llama-server / GGUF)
try {
  $discoverJson = (& $Py @Pre $Cli discover --json 2>&1 | Out-String)
  $disc = $discoverJson | ConvertFrom-Json
  if ($disc.ollama -and $disc.ollama.detected) {
    $names = @($disc.ollama.models | ForEach-Object { $_.name })
    Record "Ollama detected" $true ("$($disc.ollama.url) — " + ($names -join ", "))
  } else {
    Record "Ollama detected" $false "not reachable at default endpoint (start Ollama if testing provider)"
  }
  if ($disc.gguf -and @($disc.gguf).Count -gt 0) {
    Record "GGUF files detected" $true ("$(@($disc.gguf).Count) file(s)")
  }
} catch {
  Record "Discovery" $false $_.Exception.Message
}

# 2. Healthcheck
try {
  $hcArgs = @($Pre) + @($Cli, "healthcheck")
  if ($Config) { $hcArgs += @("--config", $Config) }
  $hcOut = (& $Py @hcArgs 2>&1 | Out-String)
  $hcCode = $LASTEXITCODE
  Write-Host $hcOut.Trim()
  Record "healthcheck" ($hcCode -eq 0) "exit $hcCode"
} catch {
  Record "healthcheck" $false $_.Exception.Message
}

# 3. Start the server on a spare port and check API/UI endpoints
$outFile = Join-Path $env:TEMP ("thoth-smoke-" + [guid]::NewGuid().ToString("N") + ".out.log")
$errFile = Join-Path $env:TEMP ("thoth-smoke-" + [guid]::NewGuid().ToString("N") + ".err.log")
$serverArgs = @($Pre) + @("`"$Cli`"", "run", "--no-browser", "--port", "$Port")
if ($Config) { $serverArgs += @("--config", "`"$Config`"") }
$proc = $null
$ready = $false
$base = "http://127.0.0.1:$Port"
try {
  $proc = Start-Process -FilePath $Py -ArgumentList $serverArgs -PassThru -WindowStyle Hidden -RedirectStandardOutput $outFile -RedirectStandardError $errFile
  for ($i = 0; $i -lt 40; $i++) {
    Start-Sleep -Milliseconds 500
    try {
      $h = Invoke-RestMethod -Uri "$base/api/health" -TimeoutSec 2
      if ($h.ok) { $ready = $true; break }
    } catch { }
    if ($proc.HasExited) { break }
  }
  Record "server startup" $ready "$base"
  if ($ready) {
    try {
      $st = Invoke-RestMethod -Uri "$base/api/status" -TimeoutSec 5
      Record "GET /api/status" $true ("backend=$($st.backend) alias=$($st.alias) healthy=$($st.healthy)")
    } catch { Record "GET /api/status" $false $_.Exception.Message }
    try {
      $profiles = Invoke-RestMethod -Uri "$base/api/profiles" -TimeoutSec 5
      Record "GET /api/profiles" (@($profiles.profiles).Count -gt 0) ("$(@($profiles.profiles).Count) profile(s)")
    } catch { Record "GET /api/profiles" $false $_.Exception.Message }
    try {
      $skills = Invoke-RestMethod -Uri "$base/api/skills" -TimeoutSec 5
      Record "GET /api/skills" (@($skills.skills).Count -gt 0) ("$(@($skills.skills).Count) skill(s)")
    } catch { Record "GET /api/skills" $false $_.Exception.Message }
    try {
      $tools = Invoke-RestMethod -Uri "$base/api/tools" -TimeoutSec 5
      Record "GET /api/tools" (@($tools.tools).Count -gt 0) ("$(@($tools.tools).Count) tool(s)")
    } catch { Record "GET /api/tools" $false $_.Exception.Message }
    try {
      $md = Invoke-RestMethod -Uri "$base/api/vault/markdown" -TimeoutSec 5
      Record "GET /api/vault/markdown" $true ("$(@($md.files).Count) markdown file(s)")
    } catch { Record "GET /api/vault/markdown" $false $_.Exception.Message }
    try {
      $page = Invoke-WebRequest -Uri "$base/" -UseBasicParsing -TimeoutSec 5
      Record "GET / static UI" ($page.StatusCode -eq 200 -and $page.Content -match "Thoth") "HTTP $($page.StatusCode)"
    } catch { Record "GET / static UI" $false $_.Exception.Message }

    if ($TestPdf) {
      try {
        $files = Invoke-RestMethod -Uri "$base/api/vault/markdown" -TimeoutSec 5
        $pick = @($files.files) | Where-Object { $_ -match "README\.md$" } | Select-Object -First 1
        if (-not $pick) { $pick = @($files.files) | Select-Object -First 1 }
        if (-not $pick) { throw "no Markdown file found in vault" }
        $body = @{ path = $pick; template = "general" } | ConvertTo-Json
        $build = Invoke-RestMethod -Uri "$base/api/book/build" -Method Post -ContentType "application/json" -Body $body -TimeoutSec 360
        Record "PDF build (General)" ([bool]$build.ok) "$($build.filename) ($($build.pages) pages)"
        if ($build.filename) {
          $pdf = Invoke-WebRequest -Uri ("$base/api/book/pdf?file=" + [uri]::EscapeDataString($build.filename)) -UseBasicParsing -TimeoutSec 30
          Record "PDF download" ($pdf.StatusCode -eq 200 -and $pdf.Content.Length -gt 100) ("$($pdf.Content.Length) bytes")
        }
      } catch {
        Record "PDF build (General)" $false $_.Exception.Message
      }
    }

    if ($TestChat) {
      try {
        $profiles = Invoke-RestMethod -Uri "$base/api/profiles" -TimeoutSec 5
        $profileId = $profiles.default_profile
        if (-not $profileId -and @($profiles.profiles).Count -gt 0) { $profileId = $profiles.profiles[0].id }
        if (-not $profileId) { throw "no profile available" }
        $chatBody = @{
          profile_id = $profileId
          mode = "one_shot"
          messages = @(@{ role = "user"; content = "Reply with exactly: OK" })
        } | ConvertTo-Json -Depth 5
        $resp = Invoke-WebRequest -Uri "$base/api/chat" -Method Post -ContentType "application/json" -Body $chatBody -UseBasicParsing -TimeoutSec 300
        $content = ""
        $chatError = $null
        foreach ($line in ($resp.Content -split "`n")) {
          $line = $line.Trim()
          if (-not $line.StartsWith("data:")) { continue }
          $payload = $line.Substring(5).Trim()
          if (-not $payload -or $payload -eq "[DONE]") { continue }
          $ev = $null
          try { $ev = $payload | ConvertFrom-Json } catch { continue }
          if ($ev.type -eq "delta") { $content += [string]$ev.content }
          elseif ($ev.type -eq "error") { $chatError = [string]$ev.message }
        }
        if ($chatError) { throw $chatError }
        $text = $content.Trim()
        Record "Chat via configured backend" ($text.Length -gt 0) ("reply: " + $text.Substring(0, [Math]::Min(80, $text.Length)))
      } catch {
        Record "Chat via configured backend" $false $_.Exception.Message
      }
    }
  }
} catch {
  Record "server smoke" $false $_.Exception.Message
} finally {
  if ($proc -and -not $proc.HasExited) {
    try { Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue } catch { }
  }
  if (-not $ready -and (Test-Path $errFile)) {
    Write-Host "--- server stderr ---"
    Get-Content $errFile -Tail 30 | ForEach-Object { Write-Host $_ }
  }
  Remove-Item -Force -ErrorAction SilentlyContinue $outFile, $errFile
}

Write-Host ""
if ($Json) {
  $Script:Results | ConvertTo-Json -Depth 4
}
if ($Script:Failures -gt 0) {
  Write-Host "RESULT: $($Script:Failures) check(s) failed"
  exit 1
}
Write-Host "RESULT: all smoke checks passed"
exit 0

@echo off
setlocal EnableDelayedExpansion
set "ROOT=%~dp0.."
set "BUNDLED=%ROOT%\runtime\python\python.exe"
if exist "%BUNDLED%" (
  "%BUNDLED%" -c "import sys; sys.exit(0 if sys.version_info >= (3,11) else 1)" >nul 2>nul
  if not errorlevel 1 (
    "%BUNDLED%" "%ROOT%\thoth\cli.py" %*
    exit /b !ERRORLEVEL!
  )
)
set "RT=%LOCALAPPDATA%\Thoth\runtime\python\python.exe"
if exist "%RT%" (
  "%RT%" -c "import sys; sys.exit(0 if sys.version_info >= (3,11) else 1)" >nul 2>nul
  if not errorlevel 1 (
    "%RT%" "%ROOT%\thoth\cli.py" %*
    exit /b !ERRORLEVEL!
  )
)
where py >nul 2>nul
if %ERRORLEVEL%==0 (
  py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3,11) else 1)" >nul 2>nul
  if not errorlevel 1 (
    py -3 "%ROOT%\thoth\cli.py" %*
    exit /b !ERRORLEVEL!
  )
)
where python >nul 2>nul
if %ERRORLEVEL%==0 (
  python -c "import sys; sys.exit(0 if sys.version_info >= (3,11) else 1)" >nul 2>nul
  if not errorlevel 1 (
    python "%ROOT%\thoth\cli.py" %*
    exit /b !ERRORLEVEL!
  )
)
echo Python 3.11+ not found. Run bin\setup.ps1 first. 1>&2
exit /b 1

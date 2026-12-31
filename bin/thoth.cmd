@echo off
setlocal
set "ROOT=%~dp0.."
if exist "%LOCALAPPDATA%\Thoth\runtime\python\python.exe" (
  "%LOCALAPPDATA%\Thoth\runtime\python\python.exe" "%ROOT%\thoth\cli.py" %*
  exit /b %ERRORLEVEL%
)
where py >nul 2>nul
if %ERRORLEVEL%==0 (
  py -3 "%ROOT%\thoth\cli.py" %*
  exit /b %ERRORLEVEL%
)
where python >nul 2>nul
if %ERRORLEVEL%==0 (
  python "%ROOT%\thoth\cli.py" %*
  exit /b %ERRORLEVEL%
)
echo Python 3.11+ not found. Run bin\setup.ps1 first. 1>&2
exit /b 1

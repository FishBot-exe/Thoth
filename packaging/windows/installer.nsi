!ifndef APP_VERSION
  !define APP_VERSION "0.3.0"
!endif
!ifndef APP_STAGE
  !error "APP_STAGE must be defined"
!endif
!ifndef OUTFILE
  !error "OUTFILE must be defined"
!endif

Unicode true
Name "Thoth Workbench ${APP_VERSION}"
Caption "Thoth Workbench Setup"
OutFile "${OUTFILE}"
InstallDir "$LOCALAPPDATA\Programs\Thoth Workbench"
InstallDirRegKey HKCU "Software\Thoth Workbench" "InstallDir"
RequestExecutionLevel user
SetCompressor /SOLID lzma

!include "MUI2.nsh"
!define MUI_ABORTWARNING
!define MUI_ICON "${APP_STAGE}\packaging\windows\thoth.ico"
!define MUI_UNICON "${APP_STAGE}\packaging\windows\thoth.ico"
!define MUI_FINISHPAGE_RUN_FUNCTION RunSetupWizard
!define MUI_FINISHPAGE_RUN_TEXT "Run Thoth Workbench setup wizard now (recommended)"
!define MUI_FINISHPAGE_SHOWREADME
!define MUI_FINISHPAGE_SHOWREADME_TEXT "Show installed README"
!define MUI_FINISHPAGE_SHOWREADME_FUNCTION ShowReadme

!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"

Function RunSetupWizard
  ExecShell "open" "$WINDIR\System32\WindowsPowerShell\v1.0\powershell.exe" '-NoProfile -ExecutionPolicy Bypass -File "$INSTDIR\bin\setup.ps1"' SW_SHOWNORMAL
FunctionEnd

Function ShowReadme
  ExecShell "open" "$INSTDIR\README.md" "" SW_SHOWNORMAL
FunctionEnd

Section "Thoth Workbench" SecMain
  SetOutPath "$INSTDIR"
  File /r "${APP_STAGE}\*.*"
  WriteUninstaller "$INSTDIR\Uninstall Thoth Workbench.exe"

  CreateDirectory "$SMPROGRAMS\Thoth Workbench"
  CreateShortCut "$SMPROGRAMS\Thoth Workbench\Thoth Workbench.lnk" "$WINDIR\System32\WindowsPowerShell\v1.0\powershell.exe" '-NoProfile -ExecutionPolicy Bypass -File "$INSTDIR\bin\thoth.ps1" run' "$INSTDIR\packaging\windows\thoth.ico" 0
  CreateShortCut "$SMPROGRAMS\Thoth Workbench\Thoth Workbench Setup.lnk" "$WINDIR\System32\WindowsPowerShell\v1.0\powershell.exe" '-NoProfile -ExecutionPolicy Bypass -File "$INSTDIR\bin\setup.ps1"' "$INSTDIR\packaging\windows\thoth.ico" 0
  CreateShortCut "$DESKTOP\Thoth Workbench.lnk" "$WINDIR\System32\WindowsPowerShell\v1.0\powershell.exe" '-NoProfile -ExecutionPolicy Bypass -File "$INSTDIR\bin\thoth.ps1" run' "$INSTDIR\packaging\windows\thoth.ico" 0

  WriteRegStr HKCU "Software\Thoth Workbench" "InstallDir" "$INSTDIR"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\ThothWorkbench" "DisplayName" "Thoth Workbench ${APP_VERSION}"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\ThothWorkbench" "DisplayVersion" "${APP_VERSION}"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\ThothWorkbench" "Publisher" "Thoth Workbench"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\ThothWorkbench" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\ThothWorkbench" "UninstallString" '"$INSTDIR\Uninstall Thoth Workbench.exe"'
  WriteRegDWORD HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\ThothWorkbench" "NoModify" 1
  WriteRegDWORD HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\ThothWorkbench" "NoRepair" 1
SectionEnd

Section "Uninstall"
  Delete "$SMPROGRAMS\Thoth Workbench\Thoth Workbench.lnk"
  Delete "$SMPROGRAMS\Thoth Workbench\Thoth Workbench Setup.lnk"
  RMDir "$SMPROGRAMS\Thoth Workbench"
  Delete "$DESKTOP\Thoth Workbench.lnk"
  DeleteRegKey HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\ThothWorkbench"
  DeleteRegKey HKCU "Software\Thoth Workbench"
  RMDir /r "$INSTDIR"
SectionEnd

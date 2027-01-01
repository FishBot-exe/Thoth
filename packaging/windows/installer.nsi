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
!insertmacro MUI_PAGE_LICENSE "${APP_STAGE}\LICENSE"
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_COMPONENTS
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"

LangString DESC_SecMain ${LANG_ENGLISH} "Install Thoth Workbench with its bundled Python runtime."
LangString DESC_SecBackup ${LANG_ENGLISH} "Copies your existing vault profiles to 00-system\profile-backups\<timestamp> before anything else. Your profiles are never overwritten by this installer unless you choose the update option below."
LangString DESC_SecUpdateProfiles ${LANG_ENGLISH} "Optional: replace the bundled starter profiles (thoth.md, roleplay-scene.md, etc.) in your vault with this version. A backup is created automatically first; custom profiles are untouched."
!insertmacro MUI_FUNCTION_DESCRIPTION_BEGIN
  !insertmacro MUI_DESCRIPTION_TEXT ${SecMain} $(DESC_SecMain)
  !insertmacro MUI_DESCRIPTION_TEXT ${SecBackup} $(DESC_SecBackup)
  !insertmacro MUI_DESCRIPTION_TEXT ${SecUpdateProfiles} $(DESC_SecUpdateProfiles)
!insertmacro MUI_FUNCTION_DESCRIPTION_END

Var OldVersion
Var OldLocation
Var HasOld

Function .onInit
  StrCpy $HasOld "0"
  ReadRegStr $OldLocation HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\ThothWorkbench" "InstallLocation"
  ReadRegStr $OldVersion HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\ThothWorkbench" "DisplayVersion"
  IfFileExists "$OldLocation\Uninstall Thoth Workbench.exe" 0 done
    StrCpy $HasOld "1"
    MessageBox MB_YESNO|MB_ICONQUESTION "Thoth Workbench $OldVersion is already installed at:$\n$OldLocation$\n$\nUpgrade/reinstall to ${APP_VERSION}?$\nYour vault, profiles, config, models, and tools will be preserved. Previous program files will be replaced." IDYES done
    Abort
  done:
FunctionEnd

Function RunSetupWizard
  ExecShell "open" "$WINDIR\System32\WindowsPowerShell\v1.0\powershell.exe" '-NoProfile -ExecutionPolicy Bypass -File "$INSTDIR\bin\setup.ps1"' SW_SHOWNORMAL
FunctionEnd

Function ShowReadme
  ExecShell "open" "$INSTDIR\README.md" "" SW_SHOWNORMAL
FunctionEnd

Section "Thoth Workbench" SecMain
  IfFileExists "$OldLocation\Uninstall Thoth Workbench.exe" 0 NoOldUninstall
    DetailPrint "Removing previous Thoth Workbench program files (v$OldVersion)..."
    ExecWait '"$OldLocation\Uninstall Thoth Workbench.exe" /S _?=$OldLocation'
    Sleep 500
  NoOldUninstall:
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

Section "Back up existing vault profiles (recommended)" SecBackup
  DetailPrint "Backing up existing Thoth profiles (if configured)..."
  nsExec::ExecToLog '"$INSTDIR\runtime\python\python.exe" "$INSTDIR\thoth\cli.py" profiles backup --version "${APP_VERSION}"'
  Pop $0
  DetailPrint "Profile backup finished (status $0)."
SectionEnd

Section /o "Update bundled starter profiles (backup created first)" SecUpdateProfiles
  DetailPrint "Syncing bundled starter profiles with backup..."
  nsExec::ExecToLog '"$INSTDIR\runtime\python\python.exe" "$INSTDIR\thoth\cli.py" profiles sync --update-defaults --version "${APP_VERSION}"'
  Pop $0
  DetailPrint "Starter profile update finished (status $0)."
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

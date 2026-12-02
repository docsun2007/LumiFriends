Unicode true
Target amd64-unicode
!include "MUI2.nsh"
!include "nsDialogs.nsh"
Var RemoveData
Var RemoveDataBox
!define APP "Lumi & Friends"
!define VERSION "1.1.1"
!define UNREG "Software\Microsoft\Windows\CurrentVersion\Uninstall\LumiFriends"

Name "${APP}"
OutFile "..\dist\LumiFriends-Setup-${VERSION}.exe"
InstallDir "$LOCALAPPDATA\Programs\LumiFriends"
InstallDirRegKey HKCU "${UNREG}" "InstallLocation"
RequestExecutionLevel user
SetCompressor /SOLID lzma
ManifestDPIAware true
VIProductVersion "1.1.1.0"
VIAddVersionKey /LANG=2052 "ProductName" "${APP}"
VIAddVersionKey /LANG=2052 "FileVersion" "${VERSION}"
VIAddVersionKey /LANG=2052 "FileDescription" "Lumi & Friends 安装程序"
VIAddVersionKey /LANG=2052 "LegalCopyright" "Lumi & Friends"
!define MUI_ICON "..\..\assets\icons\app.ico"
!define MUI_UNICON "..\..\assets\icons\app.ico"
!define MUI_ABORTWARNING
!define MUI_FINISHPAGE_RUN "$INSTDIR\LumiFriends.exe"
!define MUI_FINISHPAGE_RUN_TEXT "启动 Lumi & Friends"
!define MUI_FINISHPAGE_RUN_NOTCHECKED
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_COMPONENTS
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
UninstPage custom un.DataPage un.DataLeave
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "SimpChinese"

!macro CheckRunning SUFFIX
Function ${SUFFIX}CheckRunning
  System::Call 'kernel32::OpenMutexW(i 0x00100000, i 0, w "Local\LumiFriendsInstallerGuard") p.r0'
  ${If} $0 != 0
    System::Call 'kernel32::CloseHandle(p r0)'
    MessageBox MB_ICONEXCLAMATION|MB_OK "请先在桌宠托盘菜单选择“退出程序”，然后重试。" /SD IDOK
    SetErrorLevel 2
    Abort
  ${EndIf}
FunctionEnd
!macroend
!insertmacro CheckRunning ""
!insertmacro CheckRunning "un."

Function .onInit
  SetShellVarContext current
  Call CheckRunning
FunctionEnd

Function un.onInit
  SetShellVarContext current
  Call un.CheckRunning
FunctionEnd

Function un.DataPage
  nsDialogs::Create 1018
  Pop $0
  ${If} $0 == error
    Abort
  ${EndIf}
  ${NSD_CreateLabel} 0 0 100% 45u "默认保留聊天记录、便签、书架、设置及密钥，重新安装后可以继续使用。$\r$\n资料目录：$LOCALAPPDATA\LumiFriends"
  Pop $0
  ${NSD_CreateCheckbox} 0 55u 100% 24u "同时永久删除本机 Lumi & Friends 用户资料"
  Pop $RemoveDataBox
  ${NSD_SetState} $RemoveDataBox ${BST_UNCHECKED}
  nsDialogs::Show
FunctionEnd

Function un.DataLeave
  ${NSD_GetState} $RemoveDataBox $RemoveData
  ${If} $RemoveData == ${BST_CHECKED}
    MessageBox MB_ICONEXCLAMATION|MB_YESNO|MB_DEFBUTTON2 "确定永久删除本机聊天记录、便签、书架、设置和已保存密钥？请先导出需要保留的资料。" IDYES confirmed
    Abort
    confirmed:
  ${EndIf}
FunctionEnd

Section "应用程序和开始菜单快捷方式" Core
  SectionIn RO
  SetOutPath "$INSTDIR"
  File /r "..\dist\LumiFriends\*"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  CreateShortcut "$SMPROGRAMS\Lumi & Friends.lnk" "$INSTDIR\LumiFriends.exe" "" "$INSTDIR\LumiFriends.exe" 0
  WriteRegStr HKCU "${UNREG}" "DisplayName" "${APP}"
  WriteRegStr HKCU "${UNREG}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegStr HKCU "${UNREG}" "QuietUninstallString" '"$INSTDIR\Uninstall.exe" /S'
  WriteRegStr HKCU "${UNREG}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${UNREG}" "Publisher" "${APP}"
  WriteRegStr HKCU "${UNREG}" "DisplayIcon" "$INSTDIR\LumiFriends.exe"
  WriteRegStr HKCU "${UNREG}" "InstallLocation" "$INSTDIR"
  WriteRegDWORD HKCU "${UNREG}" "NoModify" 1
  WriteRegDWORD HKCU "${UNREG}" "NoRepair" 1
SectionEnd

Section /o "桌面快捷方式" Desktop
  CreateShortcut "$DESKTOP\Lumi & Friends.lnk" "$INSTDIR\LumiFriends.exe" "" "$INSTDIR\LumiFriends.exe" 0
SectionEnd

Section "Uninstall"
  Delete "$SMPROGRAMS\Lumi & Friends.lnk"
  Delete "$DESKTOP\Lumi & Friends.lnk"
  DeleteRegValue HKCU "Software\Microsoft\Windows\CurrentVersion\Run" "LumiFriends"
  DeleteRegKey HKCU "${UNREG}"
  Delete "$INSTDIR\LumiFriends.exe"
  Delete "$INSTDIR\用户说明.md"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir /r "$INSTDIR\_internal"
  RMDir "$INSTDIR"
  ${If} $RemoveData == ${BST_CHECKED}
    RMDir /r "$LOCALAPPDATA\LumiFriends"
  ${EndIf}
SectionEnd

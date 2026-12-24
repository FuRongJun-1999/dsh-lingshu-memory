# 功能名：安装已核对的松笺程序。适用条件：由同包的 x64 向导启动。
# 子功能：先在同卷解包，再切换版本和登记当前用户快捷方式。不适用条件：不升级资料库，不请求管理员权限。
Unicode true
RequestExecutionLevel user
SilentInstall silent
SilentUnInstall normal
AutoCloseWindow true
SetCompressor /SOLID lzma
SetCompressorDictSize 32
Name "灵枢 · 松笺"
OutFile "${BUNDLE}\engine.exe"
Icon "${BUNDLE}\songjian.ico"
UninstallIcon "${BUNDLE}\songjian.ico"
VIProductVersion "${NUMERIC}"
VIAddVersionKey /LANG=2052 "ProductName" "灵枢 · 松笺"
VIAddVersionKey /LANG=2052 "ProductVersion" "${VERSION}"
VIAddVersionKey /LANG=2052 "FileDescription" "灵枢当前用户安装与维护"
VIAddVersionKey /LANG=2052 "FileVersion" "${VERSION}"
VIAddVersionKey /LANG=2052 "LegalCopyright" "MIT"
!include "LogicLib.nsh"
!include "FileFunc.nsh"
!include "x64.nsh"
!include "WinMessages.nsh"
!include "MUI2.nsh"
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_UNPAGE_FINISH
!insertmacro MUI_LANGUAGE "SimpChinese"

!define PRODUCT "Lingshu.Songjian.1"
!define ENTRY "Software\Microsoft\Windows\CurrentVersion\Uninstall\Lingshu.Songjian"
!define LINK "灵枢 · 松笺.lnk"
Var Sandbox
Var Menu
Var Desk
Var DesktopOption
Var MenuOption
Var Previous
Var AddedDesktop
Var AddedMenu
Var Stage
Var Backup
Var OldVersion
Var OldApp

# 功能名：串行执行安装与卸载。适用条件：同一登录会话。
# 子功能：保留互斥量至进程退出。不适用条件：不干预其他工作台会话。
!macro TakeLock
  System::Call 'kernel32::CreateMutexW(p 0, i 0, w "Local\Lingshu.Songjian.Setup") p.r7 ?e'
  Pop $8
  ${If} $7 == 0
  ${OrIf} $8 == 183
    SetErrorLevel 13
    Quit
  ${EndIf}
!macroend

# 功能名：识别运行中的旧版映像。适用条件：目录切换或卸载之前。
# 子功能：独占请求写权限后立即关闭，不修改内容。不适用条件：不强制关闭工作进程。
!macro CheckIdle DIR BUSY
  !insertmacro CheckProgram "${DIR}\lingshu.exe" ${BUSY}
  !insertmacro CheckProgram "${DIR}\lingshu1.exe" ${BUSY}
  !insertmacro CheckProgram "${DIR}\lingshu-desktop.exe" ${BUSY}
!macroend
!macro CheckProgram FILE BUSY
  ${If} ${FileExists} "${FILE}"
    System::Call 'kernel32::CreateFileW(w "${FILE}", i 0x40000000, i 0, p 0, i 3, i 0x80, p 0) p.r8'
    StrCmp $8 "-1" ${BUSY}
    System::Call 'kernel32::CloseHandle(p r8)'
  ${EndIf}
!macroend

# 功能名：只清理固定清单。适用条件：本次新建的暂存目录或有标志的程序目录。
# 子功能：按文件名移除程序并尝试移除空目录。不适用条件：不递归清空，不跟随资料目录。
!macro RemoveFiles DIR
  Delete "${DIR}\adapters\dsh_plugin.mjs"
  Delete "${DIR}\adapters\dsh_host.mjs"
  Delete "${DIR}\adapters\dsh_session.mjs"
  Delete "${DIR}\adapters\dsh_check.mjs"
  RMDir "${DIR}\adapters"
  Delete "${DIR}\lingshu-desktop.exe"
  Delete "${DIR}\lingshu1.exe"
  Delete "${DIR}\lingshu.exe"
  Delete "${DIR}\LICENSE"
  Delete "${DIR}\uninstall.exe"
  Delete "${DIR}\install.ini"
  RMDir "${DIR}"
!macroend

# 功能名：识别程序创建的快捷方式。适用条件：更新或卸载时有旧版时间戳。
# 子功能：外部替换后保留链接。不适用条件：不根据名称猜测归属。
!macro RemoveLink DIR NAME BASE
  ReadINIStr $1 "${BASE}\install.ini" "Links" "${NAME}"
  ${If} $1 != ""
  ${AndIf} ${FileExists} "${DIR}\${LINK}"
    GetFileTime "${DIR}\${LINK}" $2 $3
    ${If} "$2-$3" == "$1"
      Delete "${DIR}\${LINK}"
    ${EndIf}
  ${EndIf}
!macroend

# 功能名：按选择登记快捷方式。适用条件：已切换到新程序。
# 子功能：记录本次新建项以供失败回滚，复用未变化的同一快捷方式。不适用条件：不覆盖同名第三方文件。
!macro AddLink DIR NAME ADDED
  CreateDirectory "${DIR}"
  IfErrors rollback
  ${If} ${FileExists} "${DIR}\${LINK}"
    ReadINIStr $1 "$Backup\install.ini" "Links" "${NAME}"
    GetFileTime "${DIR}\${LINK}" $2 $3
    ${If} "$2-$3" != "$1"
      Goto rollback
    ${EndIf}
  ${Else}
    CreateShortCut "${DIR}\${LINK}" "$INSTDIR\lingshu-desktop.exe" "" "$INSTDIR\lingshu-desktop.exe" 0 SW_SHOWNORMAL "" "灵枢 · 松笺"
    IfErrors rollback
    StrCpy ${ADDED} 1
    GetFileTime "${DIR}\${LINK}" $2 $3
    IfErrors rollback
  ${EndIf}
  WriteINIStr "$INSTDIR\install.ini" "Links" "${NAME}" "$2-$3"
  IfErrors rollback
!macroend

# 功能名：设置固定安装范围。适用条件：当前用户安装，或验证脚本显式提供的隔离目录。
# 子功能：隔离模式将两个快捷方式留在样本目录，完全跳过注册表。不适用条件：不接受外部覆盖实际安装目录。
Function .onInit
  !insertmacro TakeLock
  SetErrorLevel 11
  ${IfNot} ${RunningX64}
    Quit
  ${EndIf}
  SetRegView 64
  SetShellVarContext current
  ReadEnvStr $0 "LINGSHU_SETUP_MODE"
  ReadEnvStr $Sandbox "LINGSHU_SETUP_SANDBOX"
  ${If} $0 == "isolated"
    ${If} $Sandbox == ""
      Quit
    ${EndIf}
    StrCpy $INSTDIR "$Sandbox\Programs\灵枢"
    StrCpy $Desk "$Sandbox\Desktop"
    StrCpy $Menu "$Sandbox\Start Menu"
  ${ElseIf} $0 == "current"
    StrCpy $Sandbox ""
    StrCpy $INSTDIR "$LOCALAPPDATA\Programs\灵枢"
    StrCpy $Desk "$DESKTOP"
    StrCpy $Menu "$SMPROGRAMS"
    ReadRegStr $OldApp HKCU "${ENTRY}" "InstallLocation"
    ReadRegStr $OldVersion HKCU "${ENTRY}" "DisplayVersion"
    ${If} $OldApp != ""
    ${AndIf} $OldApp != $INSTDIR
      Quit
    ${EndIf}
  ${Else}
    Quit
  ${EndIf}
  ReadEnvStr $0 "LINGSHU_SETUP_DEST"
  ${If} $0 != $INSTDIR
    Quit
  ${EndIf}
  ReadEnvStr $DesktopOption "LINGSHU_SETUP_DESKTOP"
  ReadEnvStr $MenuOption "LINGSHU_SETUP_MENU"
  StrCpy $Stage "$INSTDIR.installing"
  StrCpy $Backup "$INSTDIR.previous"
  StrCpy $Previous 0
  StrCpy $AddedDesktop 0
  StrCpy $AddedMenu 0
  ClearErrors
FunctionEnd

Section
  SetErrorLevel 11
  IfFileExists "$Stage\*.*" blocked
  IfFileExists "$Backup\*.*" blocked
  ${If} ${FileExists} "$INSTDIR\*.*"
    ReadINIStr $0 "$INSTDIR\install.ini" "Songjian" "Owner"
    StrCmp $0 "${PRODUCT}" 0 blocked
    StrCpy $Previous 1
  ${EndIf}
  SetErrorLevel 13
  ClearErrors
  CreateDirectory "$Stage"
  IfErrors blocked
  SetOutPath "$Stage"
  File "${APP}\lingshu.exe"
  File "${APP}\lingshu-desktop.exe"
  File "${BUNDLE}\install.ini"
  File "${ROOT}\LICENSE"
  CopyFiles /SILENT "$Stage\lingshu.exe" "$Stage\lingshu1.exe"
  SetOutPath "$Stage\adapters"
  File "${ROOT}\lingshu\adapters\dsh_plugin.mjs"
  File "${ROOT}\lingshu\adapters\dsh_session.mjs"
  File "${ROOT}\lingshu\adapters\dsh_check.mjs"
  File "${ROOT}\lingshu\adapters\dsh_host.mjs"
  SetOutPath "$Stage"
  WriteUninstaller "$Stage\uninstall.exe"
  ${If} $Sandbox == ""
    WriteINIStr "$Stage\install.ini" "Songjian" "Isolated" "0"
  ${Else}
    WriteINIStr "$Stage\install.ini" "Songjian" "Isolated" "1"
  ${EndIf}
  IfErrors stage_failed
  IfFileExists "$Stage\lingshu1.exe" 0 stage_failed
  SetOutPath "$TEMP"
  ${If} $Previous == 1
    !insertmacro CheckIdle "$INSTDIR" stage_failed
    Rename "$INSTDIR" "$Backup"
    IfErrors stage_failed
    !insertmacro CheckIdle "$Backup" restore
  ${EndIf}
  Rename "$Stage" "$INSTDIR"
  IfErrors restore
  SetOutPath "$INSTDIR"
  ${If} $DesktopOption == "1"
    !insertmacro AddLink "$Desk" "Desktop" $AddedDesktop
  ${EndIf}
  ${If} $MenuOption == "1"
    !insertmacro AddLink "$Menu" "Menu" $AddedMenu
  ${EndIf}
  ${If} $Sandbox == ""
    ClearErrors
    WriteRegStr HKCU "${ENTRY}" "DisplayName" "灵枢 · 松笺"
    WriteRegStr HKCU "${ENTRY}" "DisplayVersion" "${VERSION}"
    WriteRegStr HKCU "${ENTRY}" "InstallLocation" "$INSTDIR"
    WriteRegStr HKCU "${ENTRY}" "DisplayIcon" "$INSTDIR\lingshu-desktop.exe"
    WriteRegStr HKCU "${ENTRY}" "UninstallString" '"$INSTDIR\uninstall.exe"'
    WriteRegDWORD HKCU "${ENTRY}" "NoModify" 1
    WriteRegDWORD HKCU "${ENTRY}" "NoRepair" 1
    IfErrors registry_failed
  ${EndIf}
  ${If} $Previous == 1
    ${If} $DesktopOption != "1"
      !insertmacro RemoveLink "$Desk" "Desktop" "$Backup"
    ${EndIf}
    ${If} $MenuOption != "1"
      !insertmacro RemoveLink "$Menu" "Menu" "$Backup"
    ${EndIf}
    !insertmacro RemoveFiles "$Backup"
  ${EndIf}
  SetErrorLevel 0
  Quit
  registry_failed:
    ${If} $OldApp == ""
      DeleteRegKey HKCU "${ENTRY}"
    ${Else}
      WriteRegStr HKCU "${ENTRY}" "DisplayVersion" "$OldVersion"
    ${EndIf}
  rollback:
    ${If} $AddedDesktop == 1
      Delete "$Desk\${LINK}"
    ${EndIf}
    ${If} $AddedMenu == 1
      Delete "$Menu\${LINK}"
    ${EndIf}
    SetOutPath "$TEMP"
    Rename "$INSTDIR" "$Stage"
    IfErrors blocked
  restore:
    ${If} $Previous == 1
      Rename "$Backup" "$INSTDIR"
    ${EndIf}
  stage_failed:
    SetOutPath "$TEMP"
    !insertmacro RemoveFiles "$Stage"
  blocked:
    Quit
SectionEnd

# 功能名：卸载当前用户程序。适用条件：标志、作用域和实际目录都与首次安装一致。
# 子功能：移除本程序登记的文件和链接，保留个人资料和偏好。不适用条件：不处理旧版 Python 环境、授权和其他目录。
Function un.onInit
  !insertmacro TakeLock
  SetRegView 64
  SetShellVarContext current
  SetErrorLevel 11
  ReadINIStr $0 "$INSTDIR\install.ini" "Songjian" "Owner"
  StrCmp $0 "${PRODUCT}" 0 invalid
  ReadINIStr $0 "$INSTDIR\install.ini" "Songjian" "Isolated"
  ${If} $0 == "1"
    ${GetParent} "$INSTDIR" $1
    ${GetParent} "$1" $Sandbox
    StrCmp "$Sandbox\Programs\灵枢" "$INSTDIR" 0 invalid
    StrCpy $Desk "$Sandbox\Desktop"
    StrCpy $Menu "$Sandbox\Start Menu"
  ${ElseIf} $0 == "0"
    StrCpy $Sandbox ""
    StrCmp "$LOCALAPPDATA\Programs\灵枢" "$INSTDIR" 0 invalid
    ReadRegStr $1 HKCU "${ENTRY}" "InstallLocation"
    StrCmp $1 "$INSTDIR" 0 invalid
    StrCpy $Desk "$DESKTOP"
    StrCpy $Menu "$SMPROGRAMS"
  ${Else}
    Goto invalid
  ${EndIf}
  # 拒绝通过目录联接或符号链接移除其他位置的文件。
  System::Call 'kernel32::GetFileAttributesW(w "$INSTDIR") i.r1'
  IntOp $1 $1 & 0x400
  StrCmp $1 0 0 invalid
  System::Call 'kernel32::GetFileAttributesW(w "$INSTDIR\adapters") i.r1'
  IntOp $1 $1 & 0x400
  StrCmp $1 0 0 invalid
  !insertmacro CheckIdle "$INSTDIR" busy
  SetErrorLevel 0
  Return
  busy:
    SetErrorLevel 13
    IfSilent +2
    MessageBox MB_OK|MB_ICONEXCLAMATION "请先关闭正在运行的灵枢工作台或命令行，再卸载。"
    Quit
  invalid:
    Quit
FunctionEnd

Section "Uninstall"
  SetOutPath "$TEMP"
  !insertmacro CheckIdle "$INSTDIR" in_use
  !insertmacro RemoveLink "$Desk" "Desktop" "$INSTDIR"
  !insertmacro RemoveLink "$Menu" "Menu" "$INSTDIR"
  ${If} $Sandbox == ""
    DeleteRegKey HKCU "${ENTRY}"
  ${EndIf}
  !insertmacro RemoveFiles "$INSTDIR"
  SetErrorLevel 0
  Quit
  in_use:
    SetErrorLevel 13
    Abort
SectionEnd

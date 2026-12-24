# 功能名：验收独立的 Windows x64 安装包。适用条件：PowerShell 7、已构建的候选程序和隔离目录。
# 子功能：核对安装、冲突保护、升级、卸载和资料留存。不适用条件：不写入用户桌面、开始菜单和卸载注册表。
[CmdletBinding()]
param([Parameter(Mandatory)][string]$Setup)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest
$setupPath = (Resolve-Path -LiteralPath $Setup).Path
$base = Join-Path (Split-Path $PSScriptRoot -Parent) ".work"
$root = (New-Item -ItemType Directory -Path (Join-Path $base ("安装 验收-" + [guid]::NewGuid().ToString('N'))) -Force).FullName
$program = Join-Path $root "Programs/灵枢"
$cli = Join-Path $program "lingshu.exe"
$aliasPath = Join-Path $program "lingshu1.exe"
$desktop = Join-Path $program "lingshu-desktop.exe"
$uninstall = Join-Path $program "uninstall.exe"
$personal = Join-Path $root "资料/独立合成库"
$shortcuts = @("Desktop/灵枢 · 松笺.lnk", "Start Menu/灵枢 · 松笺.lnk")
$identity = Join-Path $program "install.ini"
$testPath = "$env:SystemRoot\System32;$env:SystemRoot"

# 功能名：独立执行测试程序。适用条件：所有路径均在本次新建目录内。
# 子功能：保留退出码并限制进程搜索范围。不适用条件：不读取用户的开发配置或请求提升权限。
function Invoke-IsolatedProcess {
    param([string]$File, [string[]]$Options, [int]$Expected = 0)
    $info = [Diagnostics.ProcessStartInfo]::new()
    $info.FileName = $File
    $info.UseShellExecute = $false
    $info.CreateNoWindow = $true
    $info.WorkingDirectory = $root
    $info.Environment['PATH'] = $testPath
    $info.Environment['TEMP'] = $root
    $info.Environment['TMP'] = $root
    foreach ($arg in $Options) { $info.ArgumentList.Add($arg) }
    $process = [Diagnostics.Process]::Start($info)
    try {
        if (!$process.WaitForExit(90000)) { throw "程序未在限定时间退出" }
        if ($process.ExitCode -ne $Expected) { throw "预期退出码 $Expected，实际 $($process.ExitCode)" }
    } finally { $process.Dispose() }
}

# 功能名：安装到专用验证目录。适用条件：本次临时环境。
# 子功能：显式指定隔离和静默标志。不适用条件：不接管已安装的应用。
function Invoke-TestInstall {
    param([int]$Expected = 0, [string[]]$Options = @())
    Invoke-IsolatedProcess $setupPath (@('--isolated', $root, '--silent') + $Options) $Expected
}

$env:Path = $testPath
if (Get-Command python, python3, py, node -ErrorAction SilentlyContinue) { throw "测试路径中存在额外运行时" }
Invoke-TestInstall
$actual = @(Get-ChildItem -LiteralPath $program -File -Recurse | ForEach-Object {
    [IO.Path]::GetRelativePath($program, $_.FullName).Replace('\', '/')
})
$expected = @("lingshu.exe", "lingshu1.exe", "lingshu-desktop.exe", "LICENSE", "uninstall.exe", "install.ini",
              "adapters/dsh_plugin.mjs", "adapters/dsh_host.mjs", "adapters/dsh_session.mjs", "adapters/dsh_check.mjs")
if (Compare-Object $expected $actual) { throw "安装文件与白名单不一致" }
$wsh = New-Object -ComObject WScript.Shell
foreach ($item in $shortcuts) {
    $link = $wsh.CreateShortcut((Join-Path $root $item))
    if ($link.TargetPath -ne $desktop) { throw "快捷方式目标不正确" }
}
if ((Get-FileHash -LiteralPath $cli).Hash -ne (Get-FileHash -LiteralPath $aliasPath).Hash) { throw '别名不一致' }
New-Item -ItemType Directory -Path (Split-Path $personal -Parent) | Out-Null
$before = & $cli init --workspace $personal | ConvertFrom-Json
if ($LASTEXITCODE -or !$before.head) { throw '建库失败' }
$history = & $aliasPath status --workspace $personal | ConvertFrom-Json
if ($LASTEXITCODE -or $history.head -ne $before.head) { throw '重开失败' }
$launch = [Diagnostics.ProcessStartInfo]::new()
$launch.FileName = $cli
$launch.WorkingDirectory = $root
$launch.CreateNoWindow = $true
$launch.UseShellExecute = $false
$launch.RedirectStandardOutput = $true
foreach ($arg in @('studio', '--workspace', $personal)) { $launch.ArgumentList.Add($arg) }
$studio = [Diagnostics.Process]::Start($launch)
try {
    $address = $studio.StandardOutput.ReadLineAsync().WaitAsync([TimeSpan]::FromSeconds(12)).GetAwaiter().GetResult()
    if ($address -notmatch '^http://127\.0\.0\.1:\d+/$') { throw '工作台没有绑定回环地址' }
    $body = (Invoke-WebRequest -NoProxy -Uri $address -TimeoutSec 10).Content
    if ($body -notmatch 'data-start="reader"' -or $body -match '__SESSION_KEY__') { throw '阅读入口异常' }
    if ($studio.Modules.ModuleName -match '^python.*\.dll$|^vcruntime') { throw '不应加载额外运行库' }
    Invoke-TestInstall 13
    if ((Test-Path -LiteralPath "$program.previous") -or (Test-Path -LiteralPath "$program.installing") -or
        !(Test-Path -LiteralPath $identity)) { throw '运行中的版本已被移动' }
} finally {
    if (!$studio.HasExited) { $studio.Kill(); $studio.WaitForExit() }
    $studio.Dispose()
}
$again = & $cli status --workspace $personal | ConvertFrom-Json
if ($LASTEXITCODE -or $again.head -ne $before.head) { throw '中止后无法按原版本重开' }
$original = [IO.File]::ReadAllText($identity)
$version = [regex]::Match($original, '(?m)^Version=([0-9.]+)').Groups[1].Value
if (!$version) { throw '缺少版本' }
[IO.File]::WriteAllText($identity, $original.Replace("Version=$version", 'Version=9999.0.0.0'), [Text.Encoding]::ASCII)
Invoke-TestInstall 12
if (!(Select-String -LiteralPath $identity -SimpleMatch 'Version=9999.0.0.0')) { throw '未保护较新版本' }
[IO.File]::WriteAllText($identity, $original.Replace("Version=$version", 'Version=0.0.0.1'), [Text.Encoding]::ASCII)
$locked = [IO.File]::Open($cli, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::None)
try { Invoke-TestInstall 13 } finally { $locked.Dispose() }
if (!(Select-String -LiteralPath $identity -SimpleMatch 'Version=0.0.0.1')) { throw '占用时破坏旧版本' }
# 用同名外部快捷方式触发切换后的失败。检查旧清单、应用和被替换的快捷方式都未受影响。
$conflict = Join-Path $root $shortcuts[1]
$oldTime = [IO.File]::GetLastWriteTimeUtc($conflict)
[IO.File]::SetLastWriteTimeUtc($conflict, $oldTime.AddDays(-1))
Invoke-TestInstall 13
if (![IO.File]::Exists($conflict) -or [IO.File]::GetLastWriteTimeUtc($conflict) -ne $oldTime.AddDays(-1)) {
    throw '覆盖了非本次安装创建的快捷方式'
}
if (!(Select-String -LiteralPath $identity -SimpleMatch 'Version=0.0.0.1') -or
    (Test-Path -LiteralPath "$program.previous") -or (Test-Path -LiteralPath "$program.installing")) {
    throw '切换失败后未回滚'
}
[IO.File]::SetLastWriteTimeUtc($conflict, $oldTime)
Invoke-TestInstall 0 @('--no-desktop')
if (Test-Path -LiteralPath (Join-Path $root $shortcuts[0])) { throw '未按选择停用桌面快捷方式' }
if (!(Select-String -LiteralPath $identity -SimpleMatch "Version=$version")) { throw '旧版未升级' }
$keep = Join-Path $program "个人文件.txt"
[IO.File]::WriteAllText($keep, '保留内容')
Invoke-TestInstall 11
Invoke-IsolatedProcess $uninstall @('/S')
$watch = [Diagnostics.Stopwatch]::StartNew()
while ((Test-Path -LiteralPath $identity) -and $watch.Elapsed.TotalSeconds -lt 20) { Start-Sleep -Milliseconds 100 }
if ([IO.File]::ReadAllText($keep) -ne '保留内容') { throw '非安装文件被误处理' }
foreach ($file in $expected) {
    if (Test-Path -LiteralPath (Join-Path $program $file)) { throw "仍存在程序文件 $file" }
}
foreach ($item in $shortcuts) {
    if (Test-Path -LiteralPath (Join-Path $root $item)) { throw '仍有快捷方式' }
}
$reopen = Join-Path $root '再次安装'
Invoke-IsolatedProcess $setupPath @('--isolated', $reopen, '--silent', '--no-desktop', '--no-start')
$history = & (Join-Path $reopen 'Programs/灵枢/lingshu.exe') status --workspace $personal | ConvertFrom-Json
if ($LASTEXITCODE -or $history.head -ne $before.head) { throw '卸载后资料无法重开' }
Invoke-IsolatedProcess (Join-Path $reopen 'Programs/灵枢/uninstall.exe') @('/S')
$watch.Restart()
$cleanProgram = Join-Path $reopen 'Programs/灵枢'
while ((Test-Path -LiteralPath $cleanProgram) -and $watch.Elapsed.TotalSeconds -lt 20) { Start-Sleep -Milliseconds 100 }
if (Test-Path -LiteralPath $cleanProgram) { throw '空程序目录仍存在' }
Write-Output '安装验收通过。独立目录、快捷方式、版本保护、占用拒绝、升级、卸载和重开均符合预期。'

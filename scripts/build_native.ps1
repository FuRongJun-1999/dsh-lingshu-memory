# 功能名：生成松笺 Windows x64 本机安装包。适用条件：PowerShell 7、MSVC、Windows SDK、Node 和 Unicode NSIS 3。
# 子功能：锁定原生依赖和适配器清单，复用桌面矢量图并生成安装包及校验值。不适用条件：不安装、签名、上传或发布。
[CmdletBinding()]
param(
    [string]$MakeNSIS = $env:LINGSHU_MAKENSIS,
    [string]$ResourceCompiler = $env:LINGSHU_RC,
    [switch]$Offline
)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
if (!$IsWindows -or ![Environment]::Is64BitOperatingSystem) { throw '请在 Windows x64 上构建' }
$root = Split-Path $PSScriptRoot -Parent
$manifest = Join-Path $root 'native/Cargo.toml'
$target = 'x86_64-pc-windows-msvc'
if (!$MakeNSIS) {
    $found = Get-Command makensis.exe -ErrorAction SilentlyContinue
    $MakeNSIS = if ($found) { $found.Source } else { Join-Path ${env:ProgramFiles(x86)} 'NSIS/makensis.exe' }
}
$MakeNSIS = (Resolve-Path -LiteralPath $MakeNSIS).Path
if (!$ResourceCompiler) {
    $sdk = (Get-ItemProperty 'HKLM:/SOFTWARE/Microsoft/Windows Kits/Installed Roots').KitsRoot10
    $ResourceCompiler = (Get-ChildItem "$sdk/bin/*/x64/rc.exe" |
        Sort-Object { [version]$_.Directory.Parent.Name } -Descending | Select-Object -First 1).FullName
}
$ResourceCompiler = (Resolve-Path -LiteralPath $ResourceCompiler).Path
$work = (New-Item -ItemType Directory -Force -Path (Join-Path $root ('.work/package-' + [guid]::NewGuid().ToString('N')))).FullName
$dist = (New-Item -ItemType Directory -Force -Path (Join-Path $root '.work/dist')).FullName
if (!$env:CARGO_TARGET_DIR) { $env:CARGO_TARGET_DIR = Join-Path $root '.work/target' }
$env:CARGO_TARGET_DIR = [IO.Path]::GetFullPath($env:CARGO_TARGET_DIR)
$release = Join-Path $env:CARGO_TARGET_DIR "$target/release"
$env:CARGO_TARGET_X86_64_PC_WINDOWS_MSVC_RUSTFLAGS = '-C target-feature=+crt-static'
$env:CARGO_PROFILE_RELEASE_STRIP = 'symbols'
$env:LINGSHU_WIN_RESOURCE = $null
$env:LINGSHU_SETUP_ENGINE = $null
$env:TEMP = $env:TMP = $work
$build = @('build', '--locked', '--manifest-path', $manifest, '--target', $target, '--release')
if ($Offline) { $build += '--offline' }

# 功能名：逐步执行本机工具。适用条件：已选定程序及独立参数。
# 子功能：任一步失败时立即停止。不适用条件：不通过命令解释器拼接路径。
function Invoke-CheckedTool {
    param([string]$Program, [string[]]$Options)
    & $Program @Options
    if ($LASTEXITCODE) { throw "构建失败 $Program，退出码 $LASTEXITCODE" }
}

$metadata = cargo metadata --offline --locked --no-deps --format-version 1 --manifest-path $manifest | ConvertFrom-Json
if ($LASTEXITCODE) { throw '无法读取原生版本' }
$version = ($metadata.packages | Where-Object name -eq 'lingshu-native').version
if ($version -notmatch '^(\d+)\.(\d+)\.(\d+)(?:-(dev|rc)\.(\d+))?$') { throw '未知版本格式' }
$revision = switch ($Matches[4]) {
    'dev' { [int]$Matches[5] }
    'rc' { 30000 + [int]$Matches[5] }
    default { 65535 }
}
if ($revision -gt 65535 -or ($Matches[4] -and [int]$Matches[5] -ge 30000)) { throw '版本超出 Windows 文件版本范围' }
$numbers = @([int]$Matches[1], [int]$Matches[2], [int]$Matches[3], $revision)
$numeric = $numbers -join '.'
$tuple = $numbers -join ','
Invoke-CheckedTool cargo ($build + @('--example', 'songjian-icon'))
Invoke-CheckedTool (Join-Path $release 'examples/songjian-icon.exe') @("$work/songjian.ico")
@"
#pragma code_page(65001)
1 ICON "songjian.ico"
1 VERSIONINFO
FILEVERSION $tuple
PRODUCTVERSION $tuple
FILEOS 0x40004
FILETYPE 1
BEGIN
  BLOCK "StringFileInfo"
  BEGIN
    BLOCK "080404B0"
    BEGIN
      VALUE "ProductName", "灵枢 · 松笺\0"
      VALUE "FileDescription", "灵枢 · 松笺本机版\0"
      VALUE "ProductVersion", "$version\0"
      VALUE "FileVersion", "$version\0"
      VALUE "LegalCopyright", "MIT\0"
    END
  END
  BLOCK "VarFileInfo"
  BEGIN
    VALUE "Translation", 2052, 1200
  END
END
"@ | Set-Content -LiteralPath "$work/songjian.rc" -Encoding utf8
Push-Location -LiteralPath $work
try {
    Invoke-CheckedTool $ResourceCompiler @('/nologo', '/c65001', '/fo', 'songjian.res', 'songjian.rc')
} finally { Pop-Location }
$env:LINGSHU_WIN_RESOURCE = Join-Path $work 'songjian.res'
Invoke-CheckedTool cargo ($build + @('--bin', 'lingshu', '--bin', 'lingshu-desktop'))
$cli = Join-Path $release 'lingshu.exe'
$versionOutput = & $cli --version
if ($LASTEXITCODE -or $versionOutput -ne "lingshu-native $version") { throw '命令版本与安装包不一致' }
$files = [ordered]@{
    'lingshu.exe' = $cli
    'lingshu1.exe' = $cli
    'lingshu-desktop.exe' = (Join-Path $release 'lingshu-desktop.exe')
    'LICENSE' = (Join-Path $root 'LICENSE')
}
$assets = (Get-Content -LiteralPath (Join-Path $root 'pyproject.toml') -Raw)
$declared = [regex]::Match($assets, '(?s)"lingshu\.adapters"\s*=\s*\[([^\]]+)\]').Groups[1].Value
foreach ($asset in [regex]::Matches($declared, '"(dsh_[a-z]+\.mjs)"')) {
    $name = $asset.Groups[1].Value
    $files["adapters/$name"] = Join-Path $root "lingshu/adapters/$name"
}
if ($files.Count -ne 8) { throw '请复核 DSH 适配器安装清单' }
$lines = @('[Songjian]', 'Owner=Lingshu.Songjian.1', "Version=$numeric", "Release=$version", '[Files]')
foreach ($item in $files.GetEnumerator()) {
    $lines += "$($item.Key)=$((Get-FileHash -Algorithm SHA256 -LiteralPath $item.Value).Hash)"
}
$lines | Set-Content -LiteralPath "$work/install.ini" -Encoding ascii
Invoke-CheckedTool $MakeNSIS @('/V2', '/INPUTCHARSET', 'UTF8', "/DROOT=$root", "/DAPP=$release",
    "/DBUNDLE=$work", "/DNUMERIC=$numeric", "/DVERSION=$version", (Join-Path $root 'native/installer/windows.nsi'))
$env:LINGSHU_SETUP_ENGINE = Join-Path $work 'engine.exe'
Invoke-CheckedTool cargo ($build + @('--features', 'installer', '--bin', 'lingshu-setup'))
$output = Join-Path $dist "Lingshu-Songjian-$version-windows-x64-setup.exe"
Copy-Item -LiteralPath (Join-Path $release 'lingshu-setup.exe') -Destination $output
$digest = (Get-FileHash -LiteralPath $output -Algorithm SHA256).Hash.ToLowerInvariant()
"$digest  $(Split-Path $output -Leaf)" | Set-Content -LiteralPath "$output.sha256" -Encoding ascii
Write-Output "安装包已生成 $output"
Write-Output "SHA-256 $digest"

# 灵枢独立恢复入口。仅随本次构建生成，不读取用户填写的下载站点。
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$version = '__VERSION__'
$source = '__SOURCE__'
$gui = '__GUI__'
$service = '__SERVICE__'
$repo = 'FuRongJun-1999/dsh-memory'
$release = "https://github.com/$repo/releases/tag/v$version"
$name = "lingshu-$version-windows-x64"
$oldFolder = [IO.Path]::GetDirectoryName($env:LINGSHU_RESTORE_FILE)
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.IO.Compression.FileSystem

function Read-LingshuRelease {
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    Invoke-RestMethod -UseBasicParsing -Headers @{'User-Agent'='Lingshu-Recovery'} -TimeoutSec 30 -MaximumRedirection 0 -Uri "https://api.github.com/repos/$repo/releases/tags/v$version"
}

function Receive-LingshuArchive([string]$url, [string]$target) {
    Invoke-WebRequest -UseBasicParsing -TimeoutSec 300 -Uri $url -OutFile $target
}

function Start-LingshuChecked([string]$program, [string[]]$options) {
    $proc = Start-Process -FilePath $program -ArgumentList $options -WorkingDirectory ([IO.Path]::GetDirectoryName($program)) -WindowStyle Hidden -PassThru -Wait
    return $proc.ExitCode
}

function Install-LingshuCopy {
    $script:problem = '联系不到 GitHub。请检查网络，稍后重试。'
    $info = Read-LingshuRelease
    $url = "https://github.com/$repo/releases/download/v$version/$name.zip"
    $assets = @($info.assets | Where-Object { $_.name -ceq "$name.zip" })
    $script:problem = '找不到同一版的完整程序，或无法确认下载来源。不会替你换到其他版本。'
    if ($info.tag_name -cne "v$version" -or $info.draft -or $assets.Count -ne 1 -or
        $assets[0].browser_download_url -cne $url -or $assets[0].digest -cnotmatch '^sha256:[a-f0-9]{64}$') { throw 'release' }
    $script:problem = '无法在本机建立新文件夹，请检查可用空间后重试。'
    $folder = Join-Path $env:LOCALAPPDATA ('Lingshu-Recovered\' + [Guid]::NewGuid().ToString('N'))
    [void](New-Item -ItemType Directory -Path $folder -ErrorAction Stop)
    $zip = Join-Path $folder "$name.zip"
    $script:problem = '下载中断或文件不完整，请重试。'
    Receive-LingshuArchive $url $zip
    $actual = (Get-FileHash -Algorithm SHA256 -LiteralPath $zip).Hash.ToLowerInvariant()
    if ($assets[0].digest -cne "sha256:$actual") { throw 'digest' }
    $script:problem = '完整包与原程序的构建不匹配，已停止。请核对官方版本。'
    [IO.Compression.ZipFile]::ExtractToDirectory($zip, $folder)
    $dest = Join-Path $folder $name
    $main = Join-Path $dest '灵枢.exe'
    $mcp = Join-Path $dest 'lingshu-mcp.exe'
    $manifest = [IO.File]::ReadAllText((Join-Path $dest '_internal\bundle.json')) | ConvertFrom-Json
    if ($manifest.source -cne $source -or $manifest.version -cne $version -or
        (Get-FileHash -LiteralPath $main -Algorithm SHA256).Hash -ne $gui -or
        ($service -and (Get-FileHash -LiteralPath $mcp -Algorithm SHA256).Hash -ne $service)) { throw 'build' }
    $script:problem = '新程序没有通过启动检查。未切换连接，请重试。'
    if ((Start-LingshuChecked $main @('--self-test')) -ne 0) { throw 'startup' }
    $script:problem = '原助手连接有变化或正在使用，已停止切换。请退出助手后重试。'
    $result = Start-LingshuChecked $main @('--restore-links', ('"' + $oldFolder + '"'))
    if ($result -eq 16) {
        $script:problem = '切换时其他程序改动了连接。已保留两份程序，请退出助手后重试。'
        throw 'changed'
    }
    if ($result -ne 0) { throw 'links' }
    return $main
}

function Show-LingshuResult([string]$program) {
    [void][Windows.Forms.MessageBox]::Show("已在新文件夹恢复完整程序。原程序和记忆均保留。请重新打开助手。新入口在此处：" + [Environment]::NewLine + $program, '灵枢')
    Start-Process -FilePath $program -WorkingDirectory ([IO.Path]::GetDirectoryName($program))
}

do {
    $problem = '程序未恢复，请检查网络后重试。'
    try {
        $restored = Install-LingshuCopy
    } catch {
        $answer = [Windows.Forms.MessageBox]::Show($problem + [Environment]::NewLine + '原程序和资料仍在。点「是」重试，「否」查看官方页面，或取消。', '恢复完整程序', 'YesNoCancel', 'Warning')
        if ($answer -eq 'No') { Start-Process $release }
        if ($answer -ne 'Yes') { exit 1 }
        continue
    }
    Show-LingshuResult $restored
    exit 0
} while ($true)

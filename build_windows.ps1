[CmdletBinding()]
param(
    [string]$Python = "py",
    [switch]$SkipTests
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest
$env:PYTHONUTF8 = "1"
$env:PYTHONIOENCODING = "utf-8"
$env:PIP_PROGRESS_BAR = "off"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

if ($env:OS -ne "Windows_NT") {
    throw "Windows EXE 必须在 Windows 上构建。"
}

$Venv = Join-Path $Root ".venv-build"
if (-not (Test-Path $Venv)) {
    # py 启动器：py -3.12；直接 python.exe：python -m venv（Wine/无 py 场景）
    if ($Python -eq "py") {
        & $Python -3.12 -m venv $Venv
    } else {
        & $Python -m venv $Venv
    }
    if ($LASTEXITCODE -ne 0) {
        throw "创建 Python 3.12 构建环境失败。请安装 64 位 Python 3.12。"
    }
}

$Py = Join-Path $Venv "Scripts\python.exe"
& $Py -m pip install --upgrade pip
& $Py -m pip install -r requirements-build.txt
if ($LASTEXITCODE -ne 0) { throw "安装构建依赖失败。" }

if (-not $SkipTests) {
    & $Py tests\run_unit_tests.py
    if ($LASTEXITCODE -ne 0) { throw "单元测试失败，已停止打包。" }
    & $Py tests\test_import.py
    if ($LASTEXITCODE -ne 0) { throw "导入测试失败，已停止打包。" }
}

Remove-Item -Recurse -Force build, dist -ErrorAction SilentlyContinue
& $Py -m PyInstaller --noconfirm --clean BossResumeFilter.spec
if ($LASTEXITCODE -ne 0) { throw "PyInstaller 构建失败。" }

$Release = Join-Path $Root "dist\BossResumeFilter"
$LauncherDir = Join-Path $Root "packaging\launchers"
if (-not (Test-Path $LauncherDir)) {
    throw "缺少 packaging\launchers 目录。"
}
Get-ChildItem -Path $LauncherDir -Filter "*.bat" | ForEach-Object {
    $raw = [IO.File]::ReadAllText($_.FullName)
    # 统一 CRLF，避免在 Linux 仓库写出的 LF 在 cmd 下异常
    $normalized = ($raw -replace "`r`n", "`n" -replace "`n", "`r`n")
    [IO.File]::WriteAllText(
        (Join-Path $Release $_.Name),
        $normalized,
        [Text.UTF8Encoding]::new($true)
    )
}
Copy-Item "WINDOWS使用说明.md" (Join-Path $Release "使用说明.md")

& $Py packaging\validate_release.py $Release
if ($LASTEXITCODE -ne 0) { throw "发布包隐私/完整性审计失败。" }

& (Join-Path $Release "BossResumeFilter.exe") --help | Out-Null
if ($LASTEXITCODE -ne 0) { throw "构建后的 EXE 启动自检失败。" }

$Zip = Join-Path $Root "dist\BossResumeFilter-Windows-x64.zip"
Remove-Item $Zip -Force -ErrorAction SilentlyContinue
Compress-Archive -Path (Join-Path $Release "*") -DestinationPath $Zip -CompressionLevel Optimal
Write-Host "构建完成：$Release"
Write-Host "压缩包：$Zip"

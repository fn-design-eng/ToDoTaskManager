param(
    [string]$DestinationRoot,
    [string]$WebView2Sdk
)

$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
if (!$DestinationRoot) { $DestinationRoot = Join-Path $root 'dist' }
$nativeBuild = Join-Path $root 'build/native'

Push-Location $root
try {
    $configure = @('-S', '.', '-B', $nativeBuild, '-G', 'Visual Studio 17 2022', '-A', 'x64')
    if ($WebView2Sdk) { $configure += "-DWEBVIEW2_SDK=$WebView2Sdk" }
    cmake @configure
    if ($LASTEXITCODE -ne 0) { throw 'CMake configuration failed.' }
    cmake --build $nativeBuild --config Release
    if ($LASTEXITCODE -ne 0) { throw 'C++ build failed.' }

    $exe = Join-Path $nativeBuild 'Release/ToDoTaskManager.exe'
    $version = (Get-Item -LiteralPath $exe).VersionInfo.ProductVersion
    if ($version -notmatch '^\d+\.\d+\.\d+-dev\.\d+$') { throw "Unexpected dev version $version" }
    $versionDir = Join-Path $DestinationRoot $version
    if (Test-Path -LiteralPath $versionDir) { throw "Destination already exists: $versionDir" }

    $destination = Join-Path $versionDir 'ToDoTaskManager'
    New-Item -ItemType Directory -Path $destination | Out-Null
    Copy-Item -LiteralPath $exe -Destination $destination
    Copy-Item -LiteralPath (Join-Path $nativeBuild 'Release/web') -Recurse -Destination $destination
    Copy-Item -LiteralPath 'scripts/demo.cmd' -Destination (Join-Path $destination 'サンプルを見る.cmd')
    Copy-Item -LiteralPath 'LICENSE' -Destination $destination
    Copy-Item -LiteralPath 'docs/CPP_DEV.md' -Destination (Join-Path $destination 'README.md')
    $notices = Join-Path $destination 'licenses'
    New-Item -ItemType Directory -Path $notices | Out-Null
    Copy-Item -LiteralPath (Join-Path $nativeBuild 'generated/nlohmann-JSON-LICENSE.txt') -Destination $notices
    $sdkLine = Select-String -LiteralPath (Join-Path $nativeBuild 'CMakeCache.txt') -Pattern '^WEBVIEW2_SDK:PATH=(.+)$'
    $sdkPath = $sdkLine.Matches[0].Groups[1].Value
    Copy-Item -LiteralPath (Join-Path $sdkPath 'LICENSE.txt') -Destination (Join-Path $notices 'WebView2-SDK-LICENSE.txt')
    Copy-Item -LiteralPath (Join-Path $sdkPath 'NOTICE.txt') -Destination (Join-Path $notices 'WebView2-SDK-NOTICE.txt')
    Write-Output $destination
} finally {
    Pop-Location
}
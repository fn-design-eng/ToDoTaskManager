param(
    [string]$DestinationRoot,
    [string]$WebView2Sdk
)

$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
if (!$DestinationRoot) { $DestinationRoot = Join-Path $root 'dist' }
$nativeBuild = Join-Path $root 'build/native'
$backendBuild = Join-Path $root 'build/backend-dist'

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

    $assetPath = (Resolve-Path web).Path + ';web'
    $pack = @('--noconfirm', '--onedir', '--console', '--name', 'ttm-backend',
        '--contents-directory', 'backend-runtime', '--distpath', $backendBuild,
        '--workpath', 'build/backend-work', '--specpath', 'build', '--paths', $root, '--add-data', $assetPath,
        '--exclude-module', 'PySide6', '--exclude-module', 'native_drop', '--exclude-module', 'pyreadline3',
        'native/backend.py')
    py -3.12 -m PyInstaller @pack
    if ($LASTEXITCODE -ne 0) { throw 'Compatibility backend build failed.' }

    $destination = Join-Path $versionDir 'ToDoTaskManager'
    New-Item -ItemType Directory -Path $destination | Out-Null
    Copy-Item -LiteralPath $exe -Destination $destination
    Get-ChildItem -LiteralPath (Join-Path $backendBuild 'ttm-backend') |
        Copy-Item -Recurse -Destination $destination
    Copy-Item -LiteralPath 'LICENSE' -Destination $destination
    Copy-Item -LiteralPath 'docs/CPP_DEV.md' -Destination (Join-Path $destination 'README.md')
    $notices = Join-Path $destination 'licenses'
    New-Item -ItemType Directory -Path $notices | Out-Null
    $licenses = @(
        'bzip2-1.0.8-LICENSE.txt', 'libffi-3.4.4-LICENSE.txt',
        'OpenSSL-3.0.16-LICENSE.txt', 'PyInstaller-6.19.0-COPYING.txt',
        'Python-3.12.10-LICENSE.txt', 'xz-5.2.5-COPYING.txt', 'zlib-1.3.1-LICENSE.txt'
    )
    foreach ($license in $licenses) {
        Copy-Item -LiteralPath (Join-Path 'licenses/third-party' $license) -Destination $notices
    }
    $sdkLine = Select-String -LiteralPath (Join-Path $nativeBuild 'CMakeCache.txt') -Pattern '^WEBVIEW2_SDK:PATH=(.+)$'
    $sdkPath = $sdkLine.Matches[0].Groups[1].Value
    Copy-Item -LiteralPath (Join-Path $sdkPath 'LICENSE.txt') -Destination (Join-Path $notices 'WebView2-SDK-LICENSE.txt')
    Copy-Item -LiteralPath (Join-Path $sdkPath 'NOTICE.txt') -Destination (Join-Path $notices 'WebView2-SDK-NOTICE.txt')
    Write-Output $destination
} finally {
    Pop-Location
}
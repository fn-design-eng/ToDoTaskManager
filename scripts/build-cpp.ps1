param(
    [string]$DestinationRoot,
    [string]$WebView2Sdk,
    [string]$ArchiveRoot,
    [switch]$FormalRelease
)

$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$version = if ($FormalRelease) { '1.0.2' } else { '1.0.2-dev.1' }
if (!$DestinationRoot) { $DestinationRoot = Join-Path $root 'dist' }
$nativeBuild = Join-Path $root "build/native-release-$version"
$versionDir = Join-Path $DestinationRoot $version
$destination = Join-Path $versionDir 'ToDoTaskManager'

Push-Location $root
try {
    if (Test-Path -LiteralPath $versionDir) { throw "Destination already exists: $versionDir" }
    if ($ArchiveRoot) {
        $archive = Join-Path $ArchiveRoot "ToDoTaskManager-$version-windows-x64.zip"
        $checksum = "$archive.sha256"
        if ((Test-Path -LiteralPath $archive) -or (Test-Path -LiteralPath $checksum)) {
            throw "Archive or checksum already exists: $archive"
        }
    }
    foreach ($file in @('docs/PORTABLE.md', 'THIRD_PARTY_NOTICES_CXX.md')) {
        if (!(Test-Path -LiteralPath $file -PathType Leaf)) { throw "Required file missing: $file" }
    }

    $configure = @('-S', '.', '-B', $nativeBuild, '-G', 'Visual Studio 17 2022', '-A', 'x64')
    $configure += $(if ($FormalRelease) { '-DTTM_FORMAL_RELEASE=ON' } else { '-DTTM_FORMAL_RELEASE=OFF' })
    if ($WebView2Sdk) { $configure += "-DWEBVIEW2_SDK=$WebView2Sdk" }
    cmake @configure
    if ($LASTEXITCODE -ne 0) { throw 'CMake configuration failed.' }
    cmake --build $nativeBuild --config Release
    if ($LASTEXITCODE -ne 0) { throw 'C++ build failed.' }

    $exe = Join-Path $nativeBuild 'Release/ToDoTaskManager.exe'
    $actualVersion = (Get-Item -LiteralPath $exe).VersionInfo.ProductVersion
    if ($actualVersion -ne $version) { throw "Unexpected version $actualVersion" }

    New-Item -ItemType Directory -Path $destination | Out-Null
    Copy-Item -LiteralPath $exe -Destination $destination
    Copy-Item -LiteralPath (Join-Path $nativeBuild 'Release/web') -Recurse -Destination $destination
    Copy-Item -LiteralPath 'scripts/demo.cmd' -Destination (Join-Path $destination 'サンプルを見る.cmd')
    Copy-Item -LiteralPath 'LICENSE' -Destination $destination
    Copy-Item -LiteralPath 'docs/PORTABLE.md' -Destination (Join-Path $destination 'README.md')
    Copy-Item -LiteralPath 'THIRD_PARTY_NOTICES_CXX.md' -Destination (Join-Path $destination 'THIRD_PARTY_NOTICES.md')
    $notices = Join-Path $destination 'licenses'
    New-Item -ItemType Directory -Path $notices | Out-Null
    Copy-Item -LiteralPath (Join-Path $nativeBuild 'generated/nlohmann-JSON-LICENSE.txt') -Destination $notices
    $sdkLine = Select-String -LiteralPath (Join-Path $nativeBuild 'CMakeCache.txt') -Pattern '^WEBVIEW2_SDK:PATH=(.+)$'
    $sdkPath = $sdkLine.Matches[0].Groups[1].Value
    Copy-Item -LiteralPath (Join-Path $sdkPath 'LICENSE.txt') -Destination (Join-Path $notices 'WebView2-SDK-LICENSE.txt')
    Copy-Item -LiteralPath (Join-Path $sdkPath 'NOTICE.txt') -Destination (Join-Path $notices 'WebView2-SDK-NOTICE.txt')

    if ($ArchiveRoot) {
        New-Item -ItemType Directory -Path $ArchiveRoot -Force | Out-Null
        $temporaryArchive = Join-Path $ArchiveRoot ("ttm-" + [guid]::NewGuid().ToString('N') + '.zip')
        $temporaryChecksum = "$temporaryArchive.sha256"
        try {
            Compress-Archive -LiteralPath $destination -DestinationPath $temporaryArchive
            $hash = (Get-FileHash -LiteralPath $temporaryArchive -Algorithm SHA256).Hash.ToLowerInvariant()
            $hashLine = "$hash  " + (Split-Path $archive -Leaf)
            Set-Content -LiteralPath $temporaryChecksum -Value $hashLine -Encoding ascii
            Move-Item -LiteralPath $temporaryArchive -Destination $archive
            Move-Item -LiteralPath $temporaryChecksum -Destination $checksum
        } finally {
            if (Test-Path -LiteralPath $temporaryArchive) { Remove-Item -LiteralPath $temporaryArchive }
            if (Test-Path -LiteralPath $temporaryChecksum) { Remove-Item -LiteralPath $temporaryChecksum }
        }
        Write-Output $archive
        Write-Output $checksum
    }
    Write-Output $destination
} finally {
    Pop-Location
}

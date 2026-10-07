param([switch]$NoArchive)
$ErrorActionPreference = 'Stop'
$taskRoot = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
Push-Location $taskRoot
try {
    $taskVersion = '0.2.2'
    $taskDistRoot = Join-Path $taskRoot ('dist\' + $taskVersion)
    $taskDist = Join-Path $taskDistRoot 'ToDoTaskManager'
    $taskRelease = Join-Path $taskRoot 'release'
    $taskArchive = Join-Path $taskRelease 'ToDoTaskManager-0.2.2-windows-x64.zip'
    if ((Test-Path -LiteralPath $taskArchive) -or (Test-Path -LiteralPath ($taskArchive + '.sha256'))) {
        throw '同じ版のZIPが既にあります。完成済みの配布物を残し、新しい版のファイル名に変更してください。'
    }
    if ((Test-Path -LiteralPath (Join-Path $taskDist 'settings.json')) -or (Test-Path -LiteralPath (Join-Path $taskDist 'data'))) {
        throw '以前の配布フォルダーに利用者データがあるため、上書きビルドを中止しました。フォルダー全体を別の場所へ保管してから実行してください。'
    }
    python scripts/make_icon.py
    if ($LASTEXITCODE -ne 0) { throw 'アイコン作成に失敗しました。' }
    python -m PyInstaller --noconfirm --clean --distpath $taskDistRoot ToDoTaskManager.spec
    if ($LASTEXITCODE -ne 0) { throw 'EXEビルドに失敗しました。' }
    foreach ($taskName in @('README.md', 'LICENSE', 'THIRD_PARTY_NOTICES.md')) {
        Copy-Item -LiteralPath (Join-Path $taskRoot $taskName) -Destination $taskDist -Force
    }
    Copy-Item -LiteralPath (Join-Path $taskRoot 'licenses') -Destination $taskDist -Recurse -Force
    Copy-Item -LiteralPath (Join-Path $taskRoot 'docs') -Destination $taskDist -Recurse -Force
    Copy-Item -LiteralPath (Join-Path $taskRoot 'scripts\demo.cmd') -Destination (Join-Path $taskDist 'サンプルを見る.cmd') -Force
    python scripts/audit_portable.py $taskDist
    if ($LASTEXITCODE -ne 0) { throw '配布内容の確認に失敗しました。' }
    if (-not $NoArchive) {
        New-Item -ItemType Directory -Path $taskRelease -Force | Out-Null
        Compress-Archive -LiteralPath $taskDist -DestinationPath $taskArchive
        $taskHash = Get-FileHash -LiteralPath $taskArchive -Algorithm SHA256
        ($taskHash.Hash.ToLowerInvariant() + '  ' + [System.IO.Path]::GetFileName($taskArchive)) | Set-Content -LiteralPath ($taskArchive + '.sha256') -Encoding ascii
        $taskHash
    }
} finally {
    Pop-Location
}

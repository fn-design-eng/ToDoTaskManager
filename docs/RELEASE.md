# GitHubでの公開・配布手順

公開先は [fn-design-eng/ToDoTaskManager](https://github.com/fn-design-eng/ToDoTaskManager) です。

## v1.0.0 以降の C++ 版

Visual Studio 2022 の C++ ビルドツール、Windows SDK、CMake 3.24 以上と Microsoft.Web.WebView2 NuGet パッケージ 1.0.3650.58 を用意します。SDK を NuGet キャッシュ以外に展開したときは `-WebView2Sdk` に展開先を指定します。

```powershell
powershell -ExecutionPolicy Bypass -File scripts/build-cpp.ps1 -ArchiveRoot release -FormalRelease
```

- `dist/<バージョン>/ToDoTaskManager/` に EXE、`web/`、起動案内とライセンスを配置します。
- `release/ToDoTaskManager-<バージョン>-windows-x64.zip` と同名の `.zip.sha256` を作成します。ZIP を展開すると `ToDoTaskManager` フォルダーが作られます。通常起動のデータと設定は Windows ユーザーの AppData に作成されます。
- 正式版のコミットと EXE の版を確認し、ZIP の整合性、同梱ファイル、SHA-256 を検証します。旧 SQLite・JSON の互換性は `scripts/check_cpp_api.py` で確認します。
- 正式版のコミットに対応するタグを push し、GitHub Release の下書きに ZIP と SHA-256 を添付します。公開後は未認証で両方をダウンロードし、公開前のハッシュと照合します。
- WebView2 Runtime は利用者の Windows 側のものを使います。配布内容と条文は [C++ 版の第三者ライセンス](../THIRD_PARTY_NOTICES_CXX.md) に記載します。Python 版の対応ソースと既存 ZIP は各旧版の Release に保存します。

## v0.2.x の Python 版

v0.2.4のソースは [v0.2.4タグ](https://github.com/fn-design-eng/ToDoTaskManager/tree/v0.2.4) から取得できます。公開案内などの文書更新はmainブランチで管理し、完成済みZIPは上書きしません。初回公開v0.2.3のソースは [v0.2.3タグ](https://github.com/fn-design-eng/ToDoTaskManager/tree/v0.2.3) から取得できます。

## 配布物

`scripts/build.ps1` は次を作成します。

- `release/ToDoTaskManager-0.2.4-windows-x64.zip`: EXE、動的ライブラリ、使い方、第三者ライセンスを含むフォルダー。
- 同名の `.zip.sha256`: ZIPのSHA-256。

受け取った人はZIPを任意の場所に展開し、`ToDoTaskManager.exe` を実行します。インストーラは使用しません。EXEだけを取り出さず、`_internal` と文書を含むフォルダー全体を維持してください。

## 公開する際の確認

1. バージョン番号を `README.md`、`web/index.html`、`scripts/version_info.txt`、`scripts/build.ps1` に反映します。
2. `python -m unittest discover -s tests` と `node --check web/app.js` を実行します。
3. `scripts/build.ps1` でビルドします。EXEを起動し、分類・タスクの追加、ドラッグ移動、折りたたみ状態の再起動後の復元、完了と再開を確認します。
4. `LICENSE`、`THIRD_PARTY_NOTICES.md`、`licenses/` がZIPに含まれることを確認します。Qt・PySide6の対応ソースを同じReleaseに添付し、公式SHA-256と一致することを確認します。[対応ソース](SOURCES.md) も更新します。
5. 個人データ、保存先設定、バックアップがGit・ZIPに含まれていないことを確認します。ビルドはソースの `data/` や各設定ファイルを同梱しません。
6. ソースをコミットし、公開したい版に `v0.2.4` 等のタグを付けます。GitHubのReleaseを下書きで作成し、ZIP・SHA-256・対応ソースを添付してから公開します。ソースコードも同じタグで公開します。公開後は未認証でのダウンロードと添付ファイルのハッシュを確認します。

`.github/workflows/build-portable.yml` はタグのpushまたは手動実行でWindows版をビルドし、Actionsの成果物としてZIPとハッシュを保存します。Releaseへの添付は公開する際に行います。

ビルド時は個人データ、外部ICU DLL、使わないGPLのみのQt部品が入っていないことを `scripts/audit_portable.py` で確認します。完成済みの同じ版のZIPは上書きせず、次の版の名前で作成してください。EXEの出力先も `dist/<バージョン>/` に分けます。

## 利用者データの更新

AppData に保存する C++ 版は、同じ Windows ユーザーなら新しい配布 ZIP を別フォルダーに展開しても同じデータと設定を開きます。従来のアプリフォルダーに保存したデータは [起動と旧版からの引き継ぎ](PORTABLE.md) に沿って移行します。

初期版は個人の単一PC利用向けです。GitHub公開前の最終確認では、対象のWindows環境で実際のファイル・フォルダー・URLを開く操作も確認してください。

開発用の `dist/<バージョン>/ToDoTaskManager/` でアプリを使った場合、次のビルドの前にフォルダー全体を別の場所に保管してください。利用者データが残った配布フォルダーをビルドで消さないよう、ビルドスクリプトは `data/` または `settings.json` を見つけると上書きを中止します。

# GitHubでの公開・配布手順

公開先は [fnkuroko-design/ToDoTaskManager](https://github.com/fnkuroko-design/ToDoTaskManager) です。以下は v0.2.x の Python 版の公開手順です。[C++ 開発版のビルド](CPP_DEV.md) は別の手順で行います。

v0.2.4は、完成済みのZIPと対応するソースコミット `925dfb6bd854557f0c5ea192f11f4af235270cf9` を使用します。公開案内などの文書更新はmainブランチで管理し、完成済みZIPは上書きしません。初回公開v0.2.3の対応コミットは `8348f133def5d66ee162d301a8956bc367ca2851` です。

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
5. 個人データ、保存先設定、バックアップがGit・ZIPに含まれていないことを確認します。ビルドはソースの `data/` や `settings.json` を同梱しません。
6. ソースをコミットし、公開したい版に `v0.2.4` 等のタグを付けます。GitHubのReleaseを下書きで作成し、ZIP・SHA-256・対応ソースを添付してから公開します。ソースコードも同じタグで公開します。公開後は未認証でのダウンロードと添付ファイルのハッシュを確認します。

`.github/workflows/build-portable.yml` はタグのpushまたは手動実行でWindows版をビルドし、Actionsの成果物としてZIPとハッシュを保存します。Releaseへの添付は公開する際に行います。

ビルド時は個人データ、外部ICU DLL、使わないGPLのみのQt部品が入っていないことを `scripts/audit_portable.py` で確認します。完成済みの同じ版のZIPは上書きせず、次の版の名前で作成してください。EXEの出力先も `dist/<バージョン>/` に分けます。

## 利用者データの更新

新しい版を別フォルダーに展開した場合は、新しい版の保存先設定から旧版で使用していたSQLiteファイルを開きます。アプリフォルダー内にデータを置いている場合、`data/` も保管してください。利用者のデータを新しい配布ZIPで上書きしないでください。

初期版は個人の単一PC利用向けです。GitHub公開前の最終確認では、対象のWindows環境で実際のファイル・フォルダー・URLを開く操作も確認してください。

開発用の `dist/<バージョン>/ToDoTaskManager/` でアプリを使った場合、次のビルドの前にフォルダー全体を別の場所に保管してください。利用者データが残った配布フォルダーをビルドで消さないよう、ビルドスクリプトは `data/` または `settings.json` を見つけると上書きを中止します。

# ToDoTaskManager 1.0.0-dev.1

C++ 移行は、v0.2.4 の画面構成・日本語表記・操作結果・保存済みデータとの互換性を保ちながら、実行してから一覧を操作できるまでの時間を短縮することが目標です。評価では、同じデータを用いて一覧の表示・詳細の開閉・データへの反映を旧版と比較します。

dev.1 はウィンドウと起動制御を Win32 C++ で実装し、Windows の Microsoft Edge WebView2 Runtime で既存の HTML・CSS・JavaScript を表示します。タスク操作、SQLite、バックアップと復元には既存の Python データ処理を同梱しています。今後の C++ 移行でも、旧版と同じ操作で同じデータ結果になることを受け入れ条件とします。

## 起動

Windows x64 でフォルダー全体を保存し、`ToDoTaskManager.exe` を実行します。Microsoft Edge WebView2 Runtime が必要です。Python の個別インストールは不要です。

- `ToDoTaskManager.exe --demo` はサンプルを開きます。通常データとは別に保存します。
- 通常起動では EXE の隣に `data/tasks.sqlite3` と `settings.json` を作成します。旧版のデータを試すときは、旧版で作成した SQLite バックアップのコピーを「保存先・バックアップ」→「既存ファイルを開く」で選択してください。

## ビルド

Visual Studio 2022 の C++ ビルドツール、Windows SDK、CMake 3.24 以上、Python 3.12、PyInstaller 6.19.0、Microsoft.Web.WebView2 NuGet パッケージ 1.0.3650.58 を使用します。NuGet の既定キャッシュ以外に展開した場合は `-WebView2Sdk` でパッケージのルートを指定します。

```powershell
powershell -ExecutionPolicy Bypass -File scripts/build-cpp.ps1
```

成果物は `dist/1.0.0-dev.1/ToDoTaskManager/` に出力されます。

自作コードは MIT です。Python と同梱ライブラリ、PyInstaller、WebView2 SDK の条文は同梱の `licenses/` を参照してください。SQLite はパブリックドメインです。WebView2 Evergreen Runtime は Windows 側のランタイムを使用します。
## dev.1 の検証結果

Windows 11 x64 の同一 PC で、v0.2.4 と dev.1 に同じサンプル SQLite のコピーを渡して交互に3回ずつ起動しました。プロセス起動から、主要なタスク行が描画され、初期ウィンドウの調整が終わるまでを計測しています。OS のファイルキャッシュは消去していません。

| 版 | 1回目 | 2回目 | 3回目 | 中央値 |
|---|---:|---:|---:|---:|
| v0.2.4 | 1,326 ms | 1,252 ms | 1,245 ms | 1,252 ms |
| 1.0.0-dev.1 | 919 ms | 473 ms | 475 ms | 475 ms |

7件の一覧表示と並び順が一致しました。サンプルではコンテンツ領域が旧版 361×791、dev.1 360×792 CSS px でした。詳細の別ウィンドウ表示、閉じる時のメモ保存、削除と取り消し、完了状態への移行を自動操作で確認しました。エクスプローラーからの実ファイル・フォルダーのドロップと保存ダイアログは実操作での確認が残っています。

# ToDoTaskManager 1.0.0

Windows x64 向けのポータブル版です。ZIP をすべて展開し、展開したフォルダーの `ToDoTaskManager.exe` を実行してください。アプリのフォルダーは、書き込みができる場所に置いてください。

Microsoft Edge WebView2 Runtime が必要です。見つからない場合は、Microsoft の [WebView2 ダウンロードページ](https://developer.microsoft.com/microsoft-edge/webview2/#download) から Evergreen Runtime を入手できます。

## 旧版のデータを開く

1. 旧版でデータベースをバックアップし、旧版を終了します。
2. 新版を別のフォルダーに展開して起動します。
3. 「保存先・バックアップ」から「既存ファイルを開く」を選び、旧版の SQLite ファイルを指定します。バックアップのコピーを選べば、元のファイルを使わずに新版を試せます。

通常起動の初期保存先は、実行ファイルと同じフォルダーの `data/tasks.sqlite3` です。指定した保存先は `settings.json` に記録されます。フォルダーを移動する前に、保存先とバックアップの場所を確認してください。

## サンプル

`サンプルを見る.cmd` または `ToDoTaskManager.exe --demo` で、通常データから分離したサンプルを開けます。

[操作説明とソースコード](https://github.com/fn-design-eng/ToDoTaskManager/tree/v1.0.0) · [リリース一覧](https://github.com/fn-design-eng/ToDoTaskManager/releases)
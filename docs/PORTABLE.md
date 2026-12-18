# ToDoTaskManager

Windows x64 向けのポータブル版です。ZIP をすべて展開し、作成された `ToDoTaskManager` フォルダーの `ToDoTaskManager.exe` を実行してください。アプリのフォルダーは、書き込みができる場所に置いてください。

Microsoft Edge WebView2 Runtime が必要です。見つからない場合は、Microsoft の [WebView2 ダウンロードページ](https://developer.microsoft.com/microsoft-edge/webview2/#download) から Evergreen Runtime を入手できます。

## 常に前面に表示

メイン画面のタイトルバーを右クリックするか、`Alt+Space` を押して「常に前面に表示」を選びます。チェックが付いている間は、メイン画面と開いた詳細が通常のウィンドウより前に表示されます。もう一度選ぶと解除されます。オン・オフは切り替えると実行ファイルの隣に保存され、次回の起動時に復元されます。初回はオフです。

## 旧版のデータを開く

1. 旧版でデータベースをバックアップし、旧版を終了します。
2. 新版を別のフォルダーに展開して起動します。
3. 「保存先・バックアップ」から「既存ファイルを開く」を選び、旧版の SQLite ファイルを指定します。バックアップのコピーを選べば、元のファイルを使わずに新版を試せます。

通常起動の初期保存先は、実行ファイルと同じフォルダーの `data/tasks.sqlite3` です。指定した保存先は `settings.json` に記録されます。フォルダーを移動する前に、保存先とバックアップの場所を確認してください。

## サンプル

`サンプルを見る.cmd` または `ToDoTaskManager.exe --demo` で、通常データから分離したサンプルを開けます。

[操作説明とソースコード](https://github.com/fn-design-eng/ToDoTaskManager) · [リリース一覧](https://github.com/fn-design-eng/ToDoTaskManager/releases)
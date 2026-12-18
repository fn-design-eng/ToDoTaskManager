# ToDoTaskManager

Windows x64 向けのポータブル版です。ZIP をすべて展開し、作成された `ToDoTaskManager` フォルダーの `ToDoTaskManager.exe` を実行してください。通常起動のデータと設定には、現在の Windows ユーザーの AppData を使います。

Microsoft Edge WebView2 Runtime が必要です。見つからない場合は、Microsoft の [WebView2 ダウンロードページ](https://developer.microsoft.com/microsoft-edge/webview2/#download) から Evergreen Runtime を入手できます。

## 常に前面に表示

メイン画面のタイトルバーを右クリックするか、`Alt+Space` を押して「常に前面に表示」を選びます。チェックが付いている間は、メイン画面と開いた詳細が通常のウィンドウより前に表示されます。もう一度選ぶと解除されます。オン・オフは切り替えるとユーザーのアプリ設定に保存され、次回の起動時に復元されます。初回はオフです。

## 常駐とクイック追加

タイトルバーを右クリックするか `Alt+Space` を押して常駐を有効にします。ウィンドウを閉じた後は、通知領域から本体を開いたり、アプリを終了したりできます。

クイック追加の初期ショートカットは `Ctrl+Alt+N` です。`Ctrl+Alt+Shift+N` に切り替えられます。通知領域のメニューからも開けます。Enter で未分類に追加します。「本体を開く」や Esc で閉じた場合は、アプリ実行中なら入力を再開できます。

ログオン時の起動を有効にすると、次回の Windows ログオン時に通知領域に起動します。新しい場所に展開した後は、旧版を終了し、新しい EXE を一度開いて自動起動先を更新します。

## データの保存先と旧版からの引き継ぎ

通常起動では、標準データは `%LOCALAPPDATA%\ToDoTaskManager\data\tasks.sqlite3` に、設定は同じ AppData 内のアプリフォルダーに保存します。一度使い始めると、次の版を別のフォルダーに展開しても同じデータと設定が開きます。

- AppData 版を初めて起動する場合、起動した EXE の隣に旧版のデータがあれば引き継ぎます。旧版の標準データはコピーを作り、別の場所に設定済みのデータは同じファイルを開きます。
- 旧版を別のフォルダーに残している場合は、旧版を終了してから「保存先・バックアップ → 標準の保存先にコピー」で旧版の SQLite ファイルを選びます。元のファイルを残したまま、コピーしたデータを次回から自動で開きます。
- 外部の SQLite ファイルをその場所で使い続けるには「既存ファイルを開く」を選びます。

## サンプル

`サンプルを見る.cmd` または `ToDoTaskManager.exe --demo` で、通常データから分離したサンプルを開けます。

[操作説明とソースコード](https://github.com/fn-design-eng/ToDoTaskManager) · [リリース一覧](https://github.com/fn-design-eng/ToDoTaskManager/releases)
# v0.2.4の対応ソース

本アプリはQt・PySide6・shiboken6をLGPLv3の条件で使用し、共有ライブラリとして配布します。ライセンス全文、著作権通知、ライブラリの置換方法は [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md) と配布ZIPに含まれています。ライブラリに本アプリ独自の改変は加えていません。

対応ソースは、アプリのバイナリと同じ [v0.2.4 Release](https://github.com/fnkuroko-design/ToDoTaskManager/releases/tag/v0.2.4) に添付しています。通常のアプリ利用にはWindows版ZIPを取得してください。

| 対応ソース | Releaseの添付ファイル | 取得した公式配布元 |
|---|---|---|
| Qt 6.11.0一式（Qt WebEngine・Chromiumを含む） | [qt-everywhere-src-6.11.0.zip](https://github.com/fnkuroko-design/ToDoTaskManager/releases/download/v0.2.4/qt-everywhere-src-6.11.0.zip) | [Qt公式](https://download.qt.io/official_releases/qt/6.11/6.11.0/single/qt-everywhere-src-6.11.0.zip) |
| PySide6・shiboken6 6.11.0 | [pyside-setup-everywhere-src-6.11.0.zip](https://github.com/fnkuroko-design/ToDoTaskManager/releases/download/v0.2.4/pyside-setup-everywhere-src-6.11.0.zip) | [Qt for Python公式](https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-6.11.0-src/pyside-setup-everywhere-src-6.11.0.zip) |

公式配布元のSHA-256と照合した値です。

```text
0c8f99a4727a63262d5241201b84c883ab61617bdc5c431820073f2ebcd75ad5  qt-everywhere-src-6.11.0.zip
887326afd5e98af50499536e4b561333d1845a19c6b5493b9256bba973eabc16  pyside-setup-everywhere-src-6.11.0.zip
```

アプリ本体のソースは [v0.2.4タグ](https://github.com/fnkuroko-design/ToDoTaskManager/tree/v0.2.4) から取得できます。ビルド手順は [README](../README.md#開発ビルド)、PyInstaller設定は [ToDoTaskManager.spec](../ToDoTaskManager.spec) です。配布EXEと同じアプリのソースコミットは `925dfb6bd854557f0c5ea192f11f4af235270cf9` です。

完成済みZIPを維持するため、ZIP内の文書には前回のv0.2.3への案内が残っています。Qt・PySide6の版と対応ソースはv0.2.3と同じ6.11.0です。v0.2.4のアプリ本体ソースは上記タグから取得してください。

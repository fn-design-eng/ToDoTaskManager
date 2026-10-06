# Third-party notices

本アプリのソースコードと配布フォルダーには、以下の第三者ソフトウェアが含まれます。本アプリ自身のライセンスは [`LICENSE`](LICENSE) を参照してください。

## 同梱ライブラリとライセンス

| ソフトウェア | 配布物で確認した版 | ライセンスと同梱文書 |
|---|---:|---|
| Python runtime | 3.12.10 | Python Software Foundation License 2.0。全文: [`Python-3.12.10-LICENSE.txt`](licenses/third-party/Python-3.12.10-LICENSE.txt) |
| PySide6、PySide6-Essentials、PySide6-Addons、shiboken6 | 6.11.0 | LGPLv3を選択。全文: [`LGPL-3.0.txt`](licenses/third-party/LGPL-3.0.txt)、LGPLv3が参照するGPLv3: [`GPL-3.0.txt`](licenses/third-party/GPL-3.0.txt) |
| Qt runtime / Qt WebEngine | 6.11.0 | QtのLGPLv3選択肢を使用。LGPLv3全文は上記。Qt 6.11.0のライセンス本文: [`qtwebengine`](licenses/third-party/qt-runtime/qtwebengine/)、Qt全体の通知: [`QT_RUNTIME_LICENSES.md`](docs/QT_RUNTIME_LICENSES.md) |
| Chromium由来コード | Chromium 140.0.7339.225 | Chromium本体のBSD 3-Clause通知: [`chromium/LICENSE`](licenses/third-party/qt-runtime/qtwebengine-chromium/chromium/LICENSE)、Chromium依存のLGPLv2.1全文: [`LGPL-2.1.txt`](licenses/third-party/LGPL-2.1.txt)。依存元のライセンス本文と取得元・SHA-256: [`qtwebengine-chromium manifest`](licenses/third-party/qt-runtime/qtwebengine-chromium/manifest.json) |
| PyInstaller | 6.19.0 | GPLv2以降 + Bootloader Exception。全文と例外: [`PyInstaller-6.19.0-COPYING.txt`](licenses/third-party/PyInstaller-6.19.0-COPYING.txt) |
| SQLite engine | 3.49.1 | Public Domain。追加ライセンス本文なし。公式説明: [SQLite Copyright](https://sqlite.org/copyright.html) |
| Python付属OpenSSL、libffi、bzip2、liblzma、zlib、Microsoft VC runtime | 実ファイルとCPython指定版を照合 | ライセンス本文、版、再配布条件の取得元: [`PYTHON_RUNTIME_LICENSES.md`](docs/PYTHON_RUNTIME_LICENSES.md) |
| WindowsソフトウェアOpenGL（Mesa llvmpipe） | Qt wheelに付属 | MIT / Boost Software License 1.0。Qt公式通知の保存版と説明: [`QT_RUNTIME_LICENSES.md`](docs/QT_RUNTIME_LICENSES.md) |

Qtの共有ライブラリ、プラグイン、QtWebEngineのChromium構成部品は、最終的なonedir出力に含まれるファイルによって適用通知が変わります。GPLのみで提供されるQtモジュールを誤って同梱しないよう、公開用ビルドごとに実ファイル一覧を確認してください。

## Qt / Qt for Python / Chromiumの公式資料

- Qtのライセンス選択とGPLのみのモジュール一覧: [Qt Licensing](https://doc.qt.io/qt-6/licensing.html)
- LGPL利用時の共有ライブラリ、ソースコード提供、置換・再リンク、リバースエンジニアリング、インストール情報に関するQt公式説明: [Obligations of the GPL and LGPL](https://www.qt.io/development/open-source-lgpl-obligations)
- PySide6とShiboken6の公式Python bindingとライセンス説明: [Qt for Python](https://doc.qt.io/qtforpython-6/)
- Qt WebEngineの一般的なライセンス説明: [Qt WebEngine Licensing](https://doc.qt.io/qt-6/qtwebengine-licensing.html)。同梱するQt 6.11.0に対応するソースのライセンス本文と出典・SHA-256: [`qtwebengine manifest`](licenses/third-party/qt-runtime/qtwebengine/manifest.json)。Chromiumサブモジュールの固定コミットと、`README.chromium` の `Shipped: yes` 依存本文: [`qtwebengine-chromium manifest`](licenses/third-party/qt-runtime/qtwebengine-chromium/manifest.json)。
- QtとQt WebEngineの対応ソース: [Qt 6.11.0 source archive](https://download.qt.io/official_releases/qt/6.11/6.11.0/single/qt-everywhere-src-6.11.0.zip)、[Qt WebEngine 6.11.0 source archive](https://download.qt.io/official_releases/qt/6.11/6.11.0/submodules/qtwebengine-everywhere-src-6.11.0.zip)、[Qt for Python 6.11.0 source archive](https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-6.11.0-src/pyside-setup-everywhere-src-6.11.0.zip)。Qt WebEngineのソースタグ `v6.11.0` はChromiumソースをサブモジュールに固定しています。
- FSFの各ライセンス原文: [LGPLv3](https://www.gnu.org/licenses/lgpl-3.0.html)、[GPLv3](https://www.gnu.org/licenses/gpl-3.0.html)、[LGPLv2.1](https://www.gnu.org/licenses/old-licenses/lgpl-2.1.html)。同梱テキストはそれぞれの全文です。
- PyInstaller 6.19.0のソース: [PyInstaller v6.19.0](https://github.com/pyinstaller/pyinstaller/tree/v6.19.0)。Python 3.12.10のライセンス: [Python License](https://docs.python.org/3.12/license.html)。

Qt 6.11.0の固定ソースからChromiumの配布用通知365本文、外部ソース参照15本文、READMEの著作権・依存情報を保存しました。複数OS・ビルド用を含む広い通知セットです。詳細は [CHROMIUM_LICENSES.md](docs/CHROMIUM_LICENSES.md) を参照してください。依存を更新する場合は、対象のソース版・実ファイル・通知も合わせて更新します。

## LGPLライブラリの置換と確認

本アプリはPyInstallerのonedir形式でQt/PySide6共有ライブラリをアプリケーションコードと分けて同梱します。利用者が同じABIに適合する変更版ライブラリへ置き換え、変更をデバッグできるよう、以下の手順で確認できます。

1. 配布フォルダーを複製し、元の共有ライブラリを別に保管します。Qt、PySide6、Pythonの版とプロセッサー構成を合わせた変更版を用意します。
2. 複製したonedirフォルダー内で、置換対象DLLを元と同じ相対パス・ファイル名に置き換えます。変更したPySide6 bindingやshiboken6自体も使う場合は、対応する `.pyd` と関連ライブラリを同じ版のビルドに揃えます。アプリEXE、`web`、設定ファイル、利用者データは変更しません。
3. 変更版を入れた同じ `ToDoTaskManager.exe` を起動し、対象機能を確認します。Windows PowerShellから読み込まれた共有ライブラリの場所を確認できます。

```powershell
$p = Get-Process -Name ToDoTaskManager
$p.Modules |
  Where-Object { $_.ModuleName -match '^(Qt6|shiboken|pyside)' } |
  Select-Object ModuleName, FileName
```

LGPLのソース提供条件に対応するため、各公開バイナリと同じ版のQt 6.11.0、Qt WebEngine、PySide6、shiboken6の対応ソースを公開リリースから入手できるようにしてください。改変を加えたライブラリがあれば、該当パッチまたは改変済み対応ソースも公開物に含めます。配布時には各受領者へLGPLライブラリの利用と権利を明示し、この文書とライセンス全文を配布フォルダーに残してください。Pythonランタイム資料は [`PYTHON_RUNTIME_LICENSES.md`](docs/PYTHON_RUNTIME_LICENSES.md) を参照してください。

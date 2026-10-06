# Python Windows ランタイムのライセンス資料

この文書は、配布フォルダーのPythonランタイム関連ファイルと、対応するライセンス資料の取得元を記録します。

## 対象とライセンス本文

CPython 3.12.10 の Windows ビルドスクリプト [`PCbuild/get_externals.bat`](https://raw.githubusercontent.com/python/cpython/v3.12.10/PCbuild/get_externals.bat) は bzip2 1.0.8、libffi 3.4.4、OpenSSL 3.0.16、XZ Utils 5.2.5、zlib 1.3.1 を指定しています。配布フォルダー `dist/ToDoTaskManager/_internal` では Python 拡張と OpenSSL、libffi、VC ランタイムのファイルを確認しました。

| ランタイム要素 | `_internal` で確認したファイル | 版・ライセンス | 同梱した本文と一次資料 |
|---|---|---|---|
| Python | `python312.dll`, `python3.dll` など | CPython 3.12.10 / PSF License 2.0 | [`Python-3.12.10-LICENSE.txt`](../licenses/third-party/Python-3.12.10-LICENSE.txt)、[CPython v3.12.10](https://github.com/python/cpython/tree/v3.12.10) |
| OpenSSL | `_ssl.pyd`, `_hashlib.pyd`, `libcrypto-3.dll`, `libssl-3.dll` | 3.0.16 / Apache License 2.0 | [`OpenSSL-3.0.16-LICENSE.txt`](../licenses/third-party/OpenSSL-3.0.16-LICENSE.txt)、[OpenSSL 3.0.16 LICENSE.txt](https://raw.githubusercontent.com/openssl/openssl/openssl-3.0.16/LICENSE.txt) |
| libffi | `libffi-8.dll` | 3.4.4 / MIT 型ライセンス | [`libffi-3.4.4-LICENSE.txt`](../licenses/third-party/libffi-3.4.4-LICENSE.txt)、[libffi v3.4.4 LICENSE](https://raw.githubusercontent.com/libffi/libffi/v3.4.4/LICENSE) |
| bzip2 / libbzip2 | `_bz2.pyd` | 1.0.8 / bzip2 ライセンス | [`bzip2-1.0.8-LICENSE.txt`](../licenses/third-party/bzip2-1.0.8-LICENSE.txt)、[CPython source-deps bzip2-1.0.8](https://raw.githubusercontent.com/python/cpython-source-deps/bzip2-1.0.8/LICENSE) |
| XZ Utils / liblzma | `_lzma.pyd` | 5.2.5 / XZ の `COPYING` は liblzma を Public Domain と説明 | [`xz-5.2.5-COPYING.txt`](../licenses/third-party/xz-5.2.5-COPYING.txt)、[CPython source-deps xz-5.2.5](https://raw.githubusercontent.com/python/cpython-source-deps/xz-5.2.5/COPYING) |
| zlib | Python組み込みの `zlib` モジュール | 1.3.1。`zlib.ZLIB_RUNTIME_VERSION` で確認 | [`zlib-1.3.1-LICENSE.txt`](../licenses/third-party/zlib-1.3.1-LICENSE.txt)、[zlib v1.3.1 LICENSE](https://raw.githubusercontent.com/madler/zlib/v1.3.1/LICENSE) |

XZ Utils の `COPYING` は、コマンドラインツールや補助スクリプトには別のライセンスが適用されると説明しています。この配布物で確認したのは Python の `_lzma.pyd` であり、コマンドラインツールの GPL/LGPL 条文が同梱されると判断したものではありません。同文書は、コンパイラーなどがバイナリに加えるコード片は別途権利表示を持つ可能性も述べています。

`sqlite3.dll` と `_sqlite3.pyd` も同梱しています。実行環境の `sqlite3.sqlite_version` は3.49.1で、CPython 3.12.10の指定する版と一致します。SQLiteはPublic Domainです。

OpenSSLは実行環境の `ssl.OPENSSL_VERSION` と配布DLLのバージョン情報の両方で3.0.16を確認しました。libffiはCPythonの依存指定に基づく3.4.4で、DLL自体にはバージョン情報がありません。

配布するOpenSSLとlibffiのDLLは、インストール済みCPython 3.12.10の `DLLs/` にある原本とSHA-256が一致しています。

## Microsoft Visual C++ ランタイム

配布フォルダーにはCPython由来の `VCRUNTIME140.dll` / `VCRUNTIME140_1.dll`（14.42.34438.0）と、PySide6・shiboken6由来の `MSVCP140*.dll` / `VCRUNTIME140*.dll`（14.44.35211.0）があります。実ファイルのバージョン情報で確認しました。再配布条件は以下のMicrosoft公式資料に従います。

- [Visual C++ ファイルの再配布 — Microsoft Learn](https://learn.microsoft.com/en-us/cpp/windows/redistributing-visual-cpp-files?view=msvc-170)
- [Visual Studio 2022 の再配布可能ファイル一覧 — Microsoft Learn](https://learn.microsoft.com/en-us/visualstudio/releases/2022/redistribution)
- [Microsoft Visual C++ Runtime 2015–2022 のライセンス条項](https://visualstudio.microsoft.com/license-terms/vs2022-cruntime/)
- [サポート対象の Visual C++ Redistributable ダウンロード](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist?view=msvc-170)

Microsoft の資料では、Visual C++ ランタイムの再配布は該当する Visual Studio ライセンス条項に従い、ライセンスを持つ利用者に限定されます。配布するランタイムファイルの許可リスト、改変禁止、取得元との一致を公開前に確認してください。

## 公開前に残る確認

- 公開用 `dist` の全ファイルと、Python・Qt・その他依存物の実際の構成を照合し、必要な通知とライセンス本文を確定する。
- 依存を更新したときは、実行環境の版と対応するライセンス・通知を更新する。
- Microsoft ランタイムの再配布条件を、配布元の Visual Studio ライセンスと対象ファイルに照らして確認する。
- 公開用通知一覧へ本文ファイルと参照リンクを反映する。

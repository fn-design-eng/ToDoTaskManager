# Qt 6.11.0の第三者通知

配布するQt/PySide6は6.11.0です。使用しないVirtualKeyboard、Quick3D、QMLデバッグ用プラグインはビルド時に除外しています。Qtライブラリ自身のLGPLv3全文は `licenses/third-party/` にあります。

Qt公式ソースの `v6.11.0` タグから、各 `qt_attribution.json`、参照されるライセンス本文、第三者の著作権通知、および各リポジトリの `LICENSES/` を保存しました。取得元URLとSHA-256は [manifest.json](../licenses/third-party/qt-runtime/manifest.json) に記録しています。

| 公式リポジトリ | 対応する主要ライブラリ | 同梱資料 |
|---|---|---|
| [qtbase v6.11.0](https://github.com/qt/qtbase/tree/v6.11.0) | Core、Gui、Widgets、Network、OpenGL、PrintSupportと画像プラグイン | [qtbase](../licenses/third-party/qt-runtime/qtbase/) |
| [qtdeclarative v6.11.0](https://github.com/qt/qtdeclarative/tree/v6.11.0) | Qml、Quick、QuickWidgets | [qtdeclarative](../licenses/third-party/qt-runtime/qtdeclarative/) |
| [qtimageformats v6.11.0](https://github.com/qt/qtimageformats/tree/v6.11.0) | TIFF、WebPなどの画像プラグイン | [qtimageformats](../licenses/third-party/qt-runtime/qtimageformats/) |
| [qtsvg v6.11.0](https://github.com/qt/qtsvg/tree/v6.11.0) | SvgとSVGプラグイン | [qtsvg](../licenses/third-party/qt-runtime/qtsvg/) |
| [qtwebchannel v6.11.0](https://github.com/qt/qtwebchannel/tree/v6.11.0) | WebChannel | [qtwebchannel](../licenses/third-party/qt-runtime/qtwebchannel/) |
| [qtpositioning v6.11.0](https://github.com/qt/qtpositioning/tree/v6.11.0) | WebEngineの依存ライブラリPositioning | [qtpositioning](../licenses/third-party/qt-runtime/qtpositioning/) |

通知は203ファイルのソース単位の広いセットで、他OS・ビルド専用の資料も含みます。各資料の原文と著作権表示を維持しています。Qt WebEngine / Chromiumは別途 `THIRD_PARTY_NOTICES.md` に記載します。

Qtに含まれるFreeTypeとJPEGコードについて、次の謝辞を表示します。

Portions of this software are copyright © 1996–2025 The FreeType Project (www.freetype.org). All rights reserved.

This software is based in part on the work of the Independent JPEG Group.

Windows向けの `opengl32sw.dll` の通知は、[Qt公式Mesa llvmpipe attribution](https://doc.qt.io/qt-6/qt-attribution-llvmpipe.html) の [保存版](../licenses/third-party/Mesa-llvmpipe-Qt-official.html) にあります。Mesa/KhronosのMIT条項とC11 threads.hエミュレーションのBoost Software License 1.0を含みます。これは現行Qt文書の参照用保存版（ページ表題はQt 6.12）で、アプリのQt自体の版は6.11.0です。文書のGFDLv1.3全文は [GFDL-1.3-no-invariants-only.txt](../licenses/third-party/qt-runtime/qtbase/LICENSES/GFDL-1.3-no-invariants-only.txt) にあります。

依存を更新する際は同じ版のタグから資料も更新し、実際の配布ファイルとの対応を確認してください。対応ソースの入手先と共有ライブラリの置換方法も `THIRD_PARTY_NOTICES.md` にあります。

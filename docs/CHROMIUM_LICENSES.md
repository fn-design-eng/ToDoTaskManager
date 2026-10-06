# Qt WebEngine / Chromiumの通知

Qt WebEngine 6.11.0の公式ソースタグ `v6.11.0` が参照するChromiumサブモジュールのコミットは `2794a524285bd7ae6eaecd9b9545eed7adf2d05d` です。このコミットに固定してライセンス資料を保存しました。

- Qt WebEngine自身のライセンス本文: [qtwebengine/](../licenses/third-party/qt-runtime/qtwebengine/)
- Chromium本体の通知: [chromium/LICENSE](../licenses/third-party/qt-runtime/qtwebengine-chromium/chromium/LICENSE)
- 依存ごとの通知、取得元URL、SHA-256、対象範囲: [manifest.json](../licenses/third-party/qt-runtime/qtwebengine-chromium/manifest.json)

`README.chromium` 545ファイルの586依存ブロックを調べ、`Shipped: yes` の385エントリーを記録しました。参照されるライセンス365本文と、固定された外部ソース参照15本文を同梱しています。共通のSPDXライセンス本文を使う項目はmanifestの `shared_license_texts` で本文との対応を示しています。

資料は複数OSとビルド専用の依存を含むソース単位の広いセットです。Fuchsia SDKの `sdk/LICENSE` は外部取得されるSDK内の一括通知で、このソースツリーにはありません。Fuchsia向けSDKは本アプリのWindows配布には含まれず、ソース一覧の未取得項目としてmanifestに記録しています。`py_vulcanize` の `N/A` はライセンスファイル参照ではないメタデータとして保存しています。

Qtの `.pak` に集約クレジットHTMLはなく、この実行環境の `chrome://credits` もエラーページだったため、ソースの原文を保存する方法にしました。版の違うQt 6.11.2の一覧HTMLを、6.11.0の通知として扱っていません。

Qt WebEngineとChromiumの対応ソース入手先、LGPLライブラリの置換方法は [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md) にあります。

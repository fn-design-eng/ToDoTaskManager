# QtWebEngineの型情報がQtQml/QtQuickのPythonバインディングを参照します。
# このアプリはHTMLを使うため、別機能のQMLモジュール一式は同梱しません。
from PyInstaller.utils.hooks.qt import add_qt6_dependencies

hiddenimports, binaries, datas = add_qt6_dependencies(__file__)

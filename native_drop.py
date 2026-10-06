"""Qtが受け取ったローカルファイルのパスを画面へ渡す。ファイル内容は読み込まない。"""
import json
from pathlib import Path

from PySide6.QtCore import QObject, QEvent, Qt
from PySide6.QtWidgets import QWidget


class LocalFileDropFilter(QObject):
    def __init__(self, view, bridge):
        super().__init__(view)
        self.view = view
        self.bridge = bridge

    def eventFilter(self, receiver, event):
        kind = event.type()
        if kind not in (QEvent.DragEnter, QEvent.DragMove, QEvent.DragLeave, QEvent.Drop):
            return False
        if not isinstance(receiver, QWidget) or not (receiver is self.view or self.view.isAncestorOf(receiver)):
            return False
        if kind == QEvent.DragLeave:
            self.bridge.localDragChanged.emit(False)
            return False
        urls = event.mimeData().urls()
        if not urls or not all(url.isLocalFile() for url in urls):
            return False
        event.setDropAction(Qt.CopyAction)
        event.accept()
        if kind == QEvent.Drop:
            self.bridge.localDragChanged.emit(False)
            items = []
            for url in urls:
                path = Path(url.toLocalFile())
                items.append({"target": str(path), "label": path.name or str(path),
                              "kind": "folder" if path.is_dir() else "file"})
            self.bridge.filesDropped.emit(json.dumps(items, ensure_ascii=False))
        else:
            self.bridge.localDragChanged.emit(True)
        return True

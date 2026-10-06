import json
import os
from pathlib import Path
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QObject, QMimeData, QPoint, QPointF, Qt, QUrl, Signal
from PySide6.QtGui import QDragEnterEvent, QDropEvent
from PySide6.QtWidgets import QApplication, QWidget
from native_drop import LocalFileDropFilter


class Bridge(QObject):
    filesDropped = Signal(str)
    localDragChanged = Signal(bool)


class NativeDropTests(unittest.TestCase):
    def test_qt_file_and_folder_drop_preserves_absolute_unicode_paths(self):
        qt = QApplication.instance() or QApplication([])
        view = QWidget()
        child = QWidget(view)
        child.setAcceptDrops(True)
        bridge = Bridge()
        handler = LocalFileDropFilter(view, bridge)
        qt.installEventFilter(handler)
        received = []
        bridge.filesDropped.connect(lambda value: received.append(json.loads(value)))
        try:
            with tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                file = root / "日本語 資料.txt"
                file.write_text("test", encoding="utf-8")
                mime = QMimeData()
                mime.setUrls([QUrl.fromLocalFile(str(file)), QUrl.fromLocalFile(str(root))])
                enter = QDragEnterEvent(QPoint(5, 5), Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier)
                qt.sendEvent(child, enter)
                self.assertTrue(enter.isAccepted())
                drop = QDropEvent(QPointF(5, 5), Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier)
                qt.sendEvent(child, drop)
                self.assertTrue(drop.isAccepted())
                self.assertEqual(len(received), 1)
                self.assertEqual([(item["target"], item["kind"]) for item in received[0]],
                                 [(str(file), "file"), (str(root), "folder")])
        finally:
            qt.removeEventFilter(handler)
            view.close()

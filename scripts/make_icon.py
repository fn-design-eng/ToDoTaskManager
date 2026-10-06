from pathlib import Path
from PySide6.QtCore import QRectF
from PySide6.QtGui import QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

root = Path(__file__).resolve().parent.parent
image = QImage(256, 256, QImage.Format.Format_ARGB32)
image.fill(0)
painter = QPainter(image)
QSvgRenderer(str(root / "assets" / "icon.svg")).render(painter, QRectF(0, 0, 256, 256))
painter.end()
if not image.save(str(root / "assets" / "icon.ico"), "ICO"):
    raise RuntimeError("アイコンを作成できませんでした")

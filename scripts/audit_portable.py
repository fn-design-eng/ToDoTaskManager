"""配布フォルダーへの個人データ・不要DLL混入を防ぐ最小確認。"""
from pathlib import Path
import sys


def audit(folder: Path) -> None:
    required = (
        "ToDoTaskManager.exe", "_internal/web/index.html", "_internal/web/app.js",
        "_internal/web/styles.css", "_internal/web/notebook.css", "_internal/web/reorder.js", "_internal/web/calendar.js", "_internal/web/select.js", "_internal/web/links.js",
        "README.md", "LICENSE", "THIRD_PARTY_NOTICES.md",
        "licenses/third-party/LGPL-3.0.txt", "licenses/third-party/GPL-3.0.txt",
        "licenses/third-party/qt-runtime/manifest.json",
        "licenses/third-party/OpenSSL-3.0.16-LICENSE.txt",
        "licenses/third-party/libffi-3.4.4-LICENSE.txt",
        "licenses/third-party/qt-runtime/qtwebengine-chromium/manifest.json",
        "licenses/third-party/qt-runtime/qtwebengine/LICENSES/LGPL-3.0-only.txt",
    )
    missing = [name for name in required if not (folder / name).is_file()]
    forbidden = []
    gpl_modules = (
        "qt6canvaspainter", "qt6coap", "qt6graphs", "qt6grpc", "qt6httpserver",
        "qt6lottie", "qt6mqtt", "qt6networkauth", "qt6qmlcompiler", "qt6quick3d",
        "qt6quicktimeline", "qt6virtualkeyboard", "qt6waylandcompositor",
    )
    for path in folder.rglob("*"):
        rel = path.relative_to(folder).as_posix().lower()
        name = path.name.lower()
        if rel in {"data", "backups", "settings.json"}:
            forbidden.append(rel)
        elif path.is_file() and (
            path.suffix.lower() in {".sqlite3", ".db", ".log"}
            or name.startswith(gpl_modules)
            or name == "qtvirtualkeyboardplugin.dll"
            or "/qmltooling/" in rel
            or (name.startswith("icu") and name.endswith(".dll"))
        ):
            forbidden.append(rel)
    if missing or forbidden:
        raise SystemExit(f"配布内容の確認失敗: missing={missing}, forbidden={forbidden}")
    print(f"配布内容OK: {folder}")


if __name__ == "__main__":
    audit(Path(sys.argv[1] if len(sys.argv) > 1 else "dist/0.2.2/ToDoTaskManager"))

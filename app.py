from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import http.server
import json
import mimetypes
import os
import re
import secrets
import sqlite3
import sys
import threading
import time
import traceback
import urllib.parse
import urllib.request
import uuid
import webbrowser
from pathlib import Path, PureWindowsPath
from typing import Any, Iterator


APP_FORMAT = "todo-task-manager"
APP_VERSION = 1
SCHEMA_VERSION = 1
UNASSIGNED_ID = "__unassigned__"
COOKIE_NAME = "ttm_session"
MAX_BODY_BYTES = 20 * 1024 * 1024
DELETED_TASK_UNDO_TTL_SECONDS = 5 * 60
MAX_DELETED_TASK_UNDO_SNAPSHOTS = 32
STATUS_LABELS = {"todo": "未着手", "doing": "進行中", "waiting": "確認待ち", "done": "完了"}
EXECUTABLE_SUFFIXES = {
    ".exe", ".com", ".bat", ".cmd", ".msi", ".msp", ".scr", ".pif", ".hta",
    ".cpl", ".msc", ".jar", ".lnk", ".url", ".reg", ".ps1", ".psm1", ".psd1",
    ".vbs", ".vbe", ".js", ".jse", ".wsf", ".wsh", ".scf", ".sh", ".bash",
    ".py", ".pyw", ".app", ".command", ".desktop", ".dll", ".sys",
}

if getattr(sys, "frozen", False):
    APP_DIR = Path(sys.executable).resolve().parent
    ASSET_DIR = Path(getattr(sys, "_MEIPASS", APP_DIR)) / "web"
else:
    APP_DIR = Path(__file__).resolve().parent
    ASSET_DIR = APP_DIR / "web"

DEFAULT_DB_PATH = APP_DIR / "data" / "tasks.sqlite3"
SETTINGS_PATH = APP_DIR / "settings.json"


class AppError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.message = message
        self.status = status


SCHEMA_SQL = """
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS app_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
INSERT OR IGNORE INTO app_meta(key, value) VALUES ('format', 'todo-task-manager');
INSERT OR IGNORE INTO app_meta(key, value) VALUES ('schema_version', '1');
CREATE TABLE IF NOT EXISTS projects (
    id TEXT PRIMARY KEY, name TEXT NOT NULL, description TEXT NOT NULL DEFAULT '',
    color TEXT NOT NULL DEFAULT '#64748b', archived INTEGER NOT NULL DEFAULT 0 CHECK (archived IN (0, 1)),
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS tasks (
    id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    title TEXT NOT NULL, description TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL CHECK (status IN ('todo', 'doing', 'waiting', 'done')),
    priority TEXT NOT NULL CHECK (priority IN ('normal', 'high')), due_date TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL, completed_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_tasks_project ON tasks(project_id);
-- Keep task ordering in a side table so legacy positional INSERTs into tasks remain compatible.
CREATE TABLE IF NOT EXISTS task_order (
    task_id TEXT PRIMARY KEY REFERENCES tasks(id) ON DELETE CASCADE,
    sort_order INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS comments (
    id TEXT PRIMARY KEY, task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    body TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_comments_task ON comments(task_id);
CREATE TABLE IF NOT EXISTS links (
    id TEXT PRIMARY KEY, project_id TEXT REFERENCES projects(id) ON DELETE CASCADE,
    task_id TEXT REFERENCES tasks(id) ON DELETE CASCADE, label TEXT NOT NULL, target TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('url', 'file', 'folder')), created_at TEXT NOT NULL,
    CHECK ((project_id IS NULL) <> (task_id IS NULL))
);
CREATE TABLE IF NOT EXISTS events (
    id TEXT PRIMARY KEY, task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    kind TEXT NOT NULL, body TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_events_task ON events(task_id);
PRAGMA user_version = 1;
"""


def now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def new_id() -> str:
    return str(uuid.uuid4())


def _text(value: Any, field: str, *, limit: int = 20000, required: bool = False) -> str:
    if not isinstance(value, str):
        raise AppError(f"「{field}」は文字列で指定してください。")
    if required:
        value = value.strip()
        if not value:
            raise AppError(f"「{field}」を入力してください。")
    if len(value) > limit:
        raise AppError(f"「{field}」は{limit}文字以内で入力してください。")
    return value


def _id(value: Any, field: str = "ID") -> str:
    if not isinstance(value, str) or not value or len(value) > 100:
        raise AppError(f"「{field}」が正しくありません。")
    return value


def _timestamp(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value:
        raise AppError(f"「{field}」が正しくありません。")
    try:
        dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise AppError(f"「{field}」はISO形式の日付時刻で指定してください。") from exc
    return value


def _due_date(value: Any) -> str:
    if value in (None, ""):
        return ""
    if not isinstance(value, str):
        raise AppError("「期限」はYYYY-MM-DD形式で指定してください。")
    try:
        dt.date.fromisoformat(value)
    except ValueError as exc:
        raise AppError("「期限」はYYYY-MM-DD形式で指定してください。") from exc
    return value


def _color(value: Any) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", value):
        raise AppError("色は#RRGGBB形式で指定してください。")
    return value.lower()


def _json_object(raw: bytes) -> dict[str, Any]:
    try:
        value = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise AppError("JSONを読み取れませんでした。UTF-8形式を確認してください。") from exc
    if not isinstance(value, dict):
        raise AppError("JSONの最上位はオブジェクトで指定してください。")
    return value


def _dict(row: sqlite3.Row) -> dict[str, Any]:
    return dict(row)


def initialize_database(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=10)
    try:
        conn.executescript(SCHEMA_SQL)
        conn.commit()
    finally:
        conn.close()
    _ensure_task_order_schema(path)


def _ensure_task_order_schema(path: Path) -> None:
    """Add ordering storage and seed it from the legacy task display order."""
    conn = sqlite3.connect(path.resolve().as_uri() + "?mode=rw", uri=True, timeout=10)
    try:
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("""CREATE TABLE IF NOT EXISTS task_order (
            task_id TEXT PRIMARY KEY REFERENCES tasks(id) ON DELETE CASCADE,
            sort_order INTEGER NOT NULL
        )""")
        next_by_project: dict[str, int] = {}
        existing = conn.execute("""SELECT t.project_id, MAX(o.sort_order)
                                     FROM tasks t JOIN task_order o ON o.task_id=t.id
                                     GROUP BY t.project_id""").fetchall()
        for project_id, maximum in existing:
            next_by_project[project_id] = int(maximum) + 1
        missing = conn.execute("""SELECT t.id, t.project_id FROM tasks t
                                  LEFT JOIN task_order o ON o.task_id=t.id
                                  WHERE o.task_id IS NULL
                                  ORDER BY CASE WHEN t.due_date='' THEN 1 ELSE 0 END,
                                           t.due_date, t.created_at DESC, t.id""").fetchall()
        for task_id, project_id in missing:
            sort_order = next_by_project.get(project_id, 0)
            conn.execute("INSERT INTO task_order(task_id,sort_order) VALUES(?,?)", (task_id, sort_order))
            next_by_project[project_id] = sort_order + 1
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def validate_database(path: Path) -> None:
    if not path.exists() or not path.is_file():
        raise AppError("指定したデータベースファイルが見つかりません。")
    try:
        conn = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=5)
        conn.row_factory = sqlite3.Row
        try:
            if conn.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise AppError("データベースの整合性を確認できません。")
            meta = dict(conn.execute("SELECT key,value FROM app_meta").fetchall())
            if meta.get("format") != APP_FORMAT or meta.get("schema_version") != str(SCHEMA_VERSION):
                raise AppError("このアプリのデータベースではありません。")
            expected = {
                "projects": {"id", "name", "description", "color", "archived", "created_at"},
                "tasks": {"id", "project_id", "title", "description", "status", "priority", "due_date", "created_at", "updated_at", "completed_at"},
                "comments": {"id", "task_id", "body", "created_at"},
                "links": {"id", "project_id", "task_id", "label", "target", "kind", "created_at"},
                "events": {"id", "task_id", "kind", "body", "created_at"},
            }
            for table, columns in expected.items():
                actual = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}
                if not columns.issubset(actual):
                    raise AppError("データベースの形式が対応していません。")
            if conn.execute("PRAGMA user_version").fetchone()[0] != SCHEMA_VERSION:
                raise AppError("データベースのバージョンが対応していません。")
        finally:
            conn.close()
    except AppError:
        raise
    except sqlite3.DatabaseError as exc:
        raise AppError("選択したファイルを有効なデータベースとして読み取れません。") from exc


def _read_settings() -> tuple[str | None, str | None]:
    if not SETTINGS_PATH.exists():
        return None, None
    try:
        settings = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
        path = settings.get("storage_path") if isinstance(settings, dict) else None
        if not isinstance(path, str) or not path:
            return None, "保存先設定を読み取れません。設定画面からデータベースを選択してください。"
        return str(Path(path).expanduser().resolve()), None
    except (OSError, ValueError, TypeError):
        return None, "保存先設定ファイルを読み取れません。設定画面からデータベースを選択してください。"


def _system_theme() -> str:
    if sys.platform == "win32":
        try:
            import winreg
            key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize")
            try:
                use_light, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
            finally:
                winreg.CloseKey(key)
            return "light" if int(use_light) else "dark"
        except (ImportError, OSError, ValueError, TypeError):
            pass
    return "light"


def _write_settings(path: Path) -> None:
    SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
    temp = SETTINGS_PATH.with_name(f".{SETTINGS_PATH.name}.{uuid.uuid4().hex}.tmp")
    try:
        try:
            settings = json.loads(SETTINGS_PATH.read_text(encoding="utf-8")) if SETTINGS_PATH.exists() else {}
        except (OSError, ValueError):
            settings = {}
        if not isinstance(settings, dict):
            settings = {}
        settings["storage_path"] = str(path.resolve())
        settings.pop("theme", None)
        with temp.open("w", encoding="utf-8", newline="\n") as stream:
            stream.write(json.dumps(settings, ensure_ascii=False, indent=2) + "\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, SETTINGS_PATH)
    finally:
        with contextlib.suppress(FileNotFoundError):
            temp.unlink()


def normalize_link_target(target: str) -> str:
    target = target.strip()
    wrappers = {'"': '"', "'": "'", '“': '”', '”': '”', '<': '>', '＜': '＞'}
    while len(target) >= 2 and wrappers.get(target[0]) == target[-1]:
        target = target[1:-1].strip()
    if target.lower().startswith('file:'):
        parsed = urllib.parse.urlsplit(target)
        target = urllib.request.url2pathname(parsed.path)
        if parsed.netloc and parsed.netloc.lower() != 'localhost':
            target = '\\\\' + parsed.netloc + target
    return target


def _validate_link_target(kind: str, target: str, *, check_exists: bool) -> None:
    if kind == "url":
        parsed = urllib.parse.urlsplit(target)
        if parsed.scheme.lower() not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password:
            raise AppError("URLはユーザー情報のないHTTPまたはHTTPSアドレスで指定してください。")
        return
    path = Path(target).expanduser()
    if not path.is_absolute() and not PureWindowsPath(target).is_absolute():
        raise AppError("ファイルやフォルダーのリンク先には絶対パスを指定してください。")
    if kind == "file" and path.suffix.lower() in EXECUTABLE_SUFFIXES:
        raise AppError("実行可能なファイル形式は開けません。")
    if check_exists:
        if not path.exists():
            raise AppError("リンク先が見つかりません。移動または削除されている可能性があります。")
        if kind == "file" and not path.is_file():
            raise AppError("リンク先はファイルではありません。")
        if kind == "folder" and not path.is_dir():
            raise AppError("リンク先はフォルダーではありません。")


class StoreManager:
    """全DB処理と保存先切替をひとつのロックで直列化します。"""

    def __init__(self, path: Path, *, demo: bool = False, recovery_message: str | None = None,
                 theme: str | None = None):
        self.lock = threading.RLock()
        self._deleted_task_snapshots: dict[str, dict[str, Any]] = {}
        self.path = path.expanduser().resolve()
        self.demo = demo
        self.recovery = recovery_message is not None
        self.startup_error = recovery_message
        self.theme = theme if theme in ("light", "dark") else _system_theme()
        self.qt_theme_source = False
        if not self.recovery:
            validate_database(self.path)
            try:
                _ensure_task_order_schema(self.path)
            except sqlite3.DatabaseError as exc:
                raise AppError("タスクの並び順を保存する準備ができません。保存先を確認してください。", 409) from exc

    @classmethod
    def from_args(cls, db_arg: str | None, demo: bool) -> "StoreManager":
        system_theme = _system_theme()
        if demo:
            path = (APP_DIR / "data" / "demo.sqlite3").resolve()
            if not path.exists():
                initialize_database(path)
            validate_database(path)
            store = cls(path, demo=True, theme=system_theme)
            if not store.get_state()["projects"]:
                store.seed_demo()
            return store
        if db_arg:
            path = Path(db_arg).expanduser().resolve()
            try:
                if not path.exists():
                    initialize_database(path)
                validate_database(path)
                return cls(path, theme=system_theme)
            except (AppError, OSError, sqlite3.DatabaseError) as exc:
                message = exc.message if isinstance(exc, AppError) else "起動時に指定したデータベースを開けません。"
                return cls(path, recovery_message=f"{message} 設定画面から保存先を開くか、新しいデータベースを作成してください。", theme=system_theme)
        saved, error = _read_settings()
        if error:
            return cls(DEFAULT_DB_PATH, recovery_message=error, theme=system_theme)
        if saved:
            path = Path(saved)
            try:
                validate_database(path)
                return cls(path, theme=system_theme)
            except AppError as exc:
                return cls(path, recovery_message=f"保存先を開けません: {exc.message} 設定画面からデータベースを開くか、新規作成してください。", theme=system_theme)
        try:
            if not DEFAULT_DB_PATH.exists():
                initialize_database(DEFAULT_DB_PATH)
            validate_database(DEFAULT_DB_PATH)
            _write_settings(DEFAULT_DB_PATH)
            return cls(DEFAULT_DB_PATH, theme=system_theme)
        except (AppError, OSError, sqlite3.DatabaseError) as exc:
            message = exc.message if isinstance(exc, AppError) else "初期データベースを作成できません。設定画面から保存先を選択してください。"
            return cls(DEFAULT_DB_PATH, recovery_message=message, theme=system_theme)

    def _connect(self, write: bool = False) -> sqlite3.Connection:
        if self.recovery:
            raise AppError(self.startup_error or "保存先データベースを選択してください。", 409)
        try:
            # mode=rw prevents a deleted/moved database from silently becoming an empty file.
            conn = sqlite3.connect(self.path.resolve().as_uri() + "?mode=rw", uri=True, timeout=10)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys=ON")
            conn.execute("PRAGMA busy_timeout=10000")
            conn.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            return conn
        except sqlite3.DatabaseError as exc:
            raise AppError("データベースに接続できません。保存先を確認してください。", 409) from exc

    @contextlib.contextmanager
    def session(self, *, write: bool = False) -> Iterator[sqlite3.Connection]:
        with self.lock:
            conn = self._connect(write)
            try:
                yield conn
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()

    @staticmethod
    def _project(conn: sqlite3.Connection, project_id: str) -> dict[str, Any]:
        row = conn.execute("SELECT * FROM projects WHERE id=?", (project_id,)).fetchone()
        if row is None:
            raise AppError("リストが見つかりません。", 404)
        item = _dict(row)
        item["archived"] = bool(item["archived"])
        return item

    @staticmethod
    def _task(conn: sqlite3.Connection, task_id: str) -> dict[str, Any]:
        row = conn.execute("""SELECT t.*, COALESCE(o.sort_order,0) AS sort_order
                               FROM tasks t LEFT JOIN task_order o ON o.task_id=t.id WHERE t.id=?""",
                           (task_id,)).fetchone()
        if row is None:
            raise AppError("タスクが見つかりません。", 404)
        return _dict(row)

    @staticmethod
    def _next_task_order(conn: sqlite3.Connection, project_id: str) -> int:
        return int(conn.execute("""SELECT COALESCE(MAX(o.sort_order),-1)+1
                                  FROM tasks t JOIN task_order o ON o.task_id=t.id
                                  WHERE t.project_id=?""", (project_id,)).fetchone()[0])

    @staticmethod
    def _ordered_task_ids(conn: sqlite3.Connection, project_id: str) -> list[str]:
        return [row["id"] for row in conn.execute("""SELECT t.id FROM tasks t
            LEFT JOIN task_order o ON o.task_id=t.id WHERE t.project_id=?
            ORDER BY COALESCE(o.sort_order,0), t.created_at DESC, t.id""", (project_id,))]

    @staticmethod
    def _write_task_order(conn: sqlite3.Connection, task_ids: list[str]) -> None:
        conn.executemany("UPDATE task_order SET sort_order=? WHERE task_id=?",
                         ((index, task_id) for index, task_id in enumerate(task_ids)))

    @staticmethod
    def _collapsed_projects(value: Any) -> list[str]:
        if not isinstance(value, list) or len(value) > 100000:
            raise AppError("「collapsed_projects」は分類IDの一覧で指定してください。")
        result: list[str] = []
        seen: set[str] = set()
        for project_id in value:
            project_id = _id(project_id, "分類ID")
            if project_id not in seen:
                seen.add(project_id)
                result.append(project_id)
        return result

    @staticmethod
    def _project_order(conn: sqlite3.Connection) -> list[str]:
        existing = [row["id"] for row in conn.execute("SELECT id FROM projects ORDER BY created_at,name")]
        default = [UNASSIGNED_ID, *(project_id for project_id in existing if project_id != UNASSIGNED_ID)]
        allowed = set(existing) | {UNASSIGNED_ID}
        row = conn.execute("SELECT value FROM app_meta WHERE key='project_order'").fetchone()
        if row is None:
            return default
        try:
            saved = json.loads(row["value"])
            if not isinstance(saved, list) or any(not isinstance(item, str) for item in saved):
                return default
        except (TypeError, ValueError):
            return default
        order: list[str] = []
        seen: set[str] = set()
        for project_id in saved:
            if project_id in allowed and project_id not in seen:
                seen.add(project_id)
                order.append(project_id)
        order.extend(project_id for project_id in default if project_id not in seen)
        return order

    @staticmethod
    def _save_project_order(conn: sqlite3.Connection, project_ids: list[str]) -> None:
        conn.execute("""INSERT INTO app_meta(key,value) VALUES('project_order',?)
                        ON CONFLICT(key) DO UPDATE SET value=excluded.value""",
                     (json.dumps(project_ids, ensure_ascii=False),))

    def get_state(self) -> dict[str, Any]:
        if self.recovery:
            projects, tasks, comments, links, events = [], [], [], [], []
            ui_settings = {"collapsed_projects": [], "project_order": [UNASSIGNED_ID]}
        else:
            with self.session() as conn:
                projects = [_dict(row) for row in conn.execute("SELECT * FROM projects ORDER BY created_at,name")]
                for item in projects:
                    item["archived"] = bool(item["archived"])
                tasks = [_dict(row) for row in conn.execute("""SELECT t.*, COALESCE(o.sort_order,0) AS sort_order
                    FROM tasks t LEFT JOIN task_order o ON o.task_id=t.id
                    ORDER BY CASE WHEN t.due_date='' THEN 1 ELSE 0 END,
                             t.due_date, t.created_at DESC, t.id""")]
                comments = [_dict(row) for row in conn.execute("SELECT * FROM comments ORDER BY created_at DESC")]
                links = [_dict(row) for row in conn.execute("SELECT * FROM links ORDER BY created_at DESC")]
                events = [_dict(row) for row in conn.execute("SELECT * FROM events ORDER BY created_at DESC")]
                ui_row = conn.execute("SELECT value FROM app_meta WHERE key='collapsed_projects'").fetchone()
                try:
                    collapsed = json.loads(ui_row["value"]) if ui_row else []
                    if not isinstance(collapsed, list) or any(not isinstance(item, str) for item in collapsed):
                        collapsed = []
                except (TypeError, ValueError):
                    collapsed = []
                allowed_projects = {item["id"] for item in projects} | {UNASSIGNED_ID}
                ui_settings = {"collapsed_projects": [item for item in collapsed if item in allowed_projects],
                               "project_order": self._project_order(conn)}
        theme = self.theme if self.qt_theme_source else _system_theme()
        return {"projects": projects, "tasks": tasks, "comments": comments, "links": links, "events": events,
                "ui_settings": ui_settings, "demo": self.demo,
                "storage": {"path": str(self.path), "recovery": self.recovery},
                "startup_error": self.startup_error, "theme": theme}

    def update_ui_settings(self, body: dict[str, Any]) -> dict[str, Any]:
        if body.keys() - {"collapsed_projects"} or "collapsed_projects" not in body:
            raise AppError("画面設定の更新内容が正しくありません。")
        collapsed = self._collapsed_projects(body["collapsed_projects"])
        with self.session(write=True) as conn:
            allowed_projects = {row["id"] for row in conn.execute("SELECT id FROM projects")} | {UNASSIGNED_ID}
            collapsed = [project_id for project_id in collapsed if project_id in allowed_projects]
            conn.execute("""INSERT INTO app_meta(key,value) VALUES('collapsed_projects',?)
                            ON CONFLICT(key) DO UPDATE SET value=excluded.value""",
                         (json.dumps(collapsed, ensure_ascii=False),))
        return {"collapsed_projects": collapsed}

    def create_project(self, body: dict[str, Any]) -> dict[str, Any]:
        name = _text(body.get("name"), "リスト名", limit=200, required=True)
        description = _text(body.get("description", ""), "説明", limit=10000)
        color = _color(body.get("color", "#64748b"))
        project_id, created = new_id(), now_iso()
        with self.session(write=True) as conn:
            project_order = self._project_order(conn)
            conn.execute("INSERT INTO projects(id,name,description,color,archived,created_at) VALUES(?,?,?,?,0,?)",
                         (project_id, name, description, color, created))
            project_order.append(project_id)
            self._save_project_order(conn, project_order)
            return self._project(conn, project_id)

    def update_project(self, project_id: str, body: dict[str, Any]) -> dict[str, Any]:
        project_id = _id(project_id, "リストID")
        if project_id == UNASSIGNED_ID:
            raise AppError("「未分類」の名前変更・保管はできません。")
        if body.keys() - {"name", "description", "color", "archived"}:
            raise AppError("リストの更新内容に未対応の項目があります。")
        with self.session(write=True) as conn:
            old = self._project(conn, project_id)
            name = _text(body.get("name", old["name"]), "リスト名", limit=200, required=True)
            description = _text(body.get("description", old["description"]), "説明", limit=10000)
            color = _color(body.get("color", old["color"]))
            archived = body.get("archived", old["archived"])
            if not isinstance(archived, bool):
                raise AppError("「アーカイブ」は真偽値で指定してください。")
            conn.execute("UPDATE projects SET name=?,description=?,color=?,archived=? WHERE id=?",
                         (name, description, color, int(archived), project_id))
            return self._project(conn, project_id)

    def move_project(self, project_id: str, body: dict[str, Any]) -> dict[str, Any]:
        project_id = _id(project_id, "分類ID")
        if body.keys() - {"before_id"} or "before_id" not in body:
            raise AppError("分類の並べ替え内容が正しくありません。")
        before_id = body["before_id"]
        if before_id is not None:
            before_id = _id(before_id, "移動先の分類ID")
        with self.session(write=True) as conn:
            order = self._project_order(conn)
            if project_id not in order:
                raise AppError("リストが見つかりません。", 404)
            if before_id is not None and before_id not in order:
                raise AppError("移動先のリストが見つかりません。", 404)
            if project_id != UNASSIGNED_ID and self._project(conn, project_id)["archived"]:
                raise AppError("アーカイブ中の分類は並べ替えできません。")
            if before_id is not None and before_id != UNASSIGNED_ID and self._project(conn, before_id)["archived"]:
                raise AppError("アーカイブ中の分類を移動先には指定できません。")
            if before_id == project_id:
                return {"project_order": order}
            reordered = [item for item in order if item != project_id]
            index = len(reordered) if before_id is None else reordered.index(before_id)
            reordered.insert(index, project_id)
            if reordered != order:
                self._save_project_order(conn, reordered)
            return {"project_order": reordered}

    @staticmethod
    def _ensure_task_list(conn: sqlite3.Connection, project_id: str) -> None:
        # 既存のSQLite/JSON形式を維持し、未分類も同じ関連付けで保存する。
        if project_id == UNASSIGNED_ID:
            conn.execute("""INSERT OR IGNORE INTO projects(id,name,description,color,archived,created_at)
                            VALUES(?, '未分類', '', '#808080', 0, ?)""", (UNASSIGNED_ID, now_iso()))

    def create_task(self, body: dict[str, Any]) -> dict[str, Any]:
        project_id = _id(body.get("project_id") or UNASSIGNED_ID, "リストID")
        title = _text(body.get("title"), "タスク名", limit=300, required=True)
        description = _text(body.get("description", ""), "説明", limit=20000)
        status, priority = body.get("status", "todo"), body.get("priority", "normal")
        if status not in STATUS_LABELS:
            raise AppError("ステータスが正しくありません。")
        if priority not in ("normal", "high"):
            raise AppError("優先度が正しくありません。")
        due = _due_date(body.get("due_date", ""))
        task_id, timestamp = new_id(), now_iso()
        completed = timestamp if status == "done" else None
        with self.session(write=True) as conn:
            self._ensure_task_list(conn, project_id)
            sort_order = self._next_task_order(conn, project_id)
            try:
                conn.execute("""INSERT INTO tasks(id,project_id,title,description,status,priority,due_date,created_at,updated_at,completed_at)
                                VALUES(?,?,?,?,?,?,?,?,?,?)""",
                             (task_id, project_id, title, description, status, priority, due, timestamp, timestamp, completed))
                conn.execute("INSERT INTO task_order(task_id,sort_order) VALUES(?,?)", (task_id, sort_order))
            except sqlite3.IntegrityError as exc:
                if conn.execute("SELECT 1 FROM projects WHERE id=?", (project_id,)).fetchone() is None:
                    raise AppError("指定したリストが見つかりません。", 404) from exc
                raise AppError("タスクを保存できませんでした。入力内容を確認してください。") from exc
            conn.execute("INSERT INTO events(id,task_id,kind,body,created_at) VALUES(?,?,'created',?,?)",
                         (new_id(), task_id, "タスクを作成しました。", timestamp))
            return self._task(conn, task_id)

    def update_task(self, task_id: str, body: dict[str, Any]) -> dict[str, Any]:
        task_id = _id(task_id, "タスクID")
        allowed = {"project_id", "title", "description", "status", "priority", "due_date"}
        if body.keys() - allowed:
            raise AppError("タスクの更新内容に未対応の項目があります。")
        with self.session(write=True) as conn:
            old = self._task(conn, task_id)
            project_id = _id(body.get("project_id", old["project_id"]) or UNASSIGNED_ID, "リストID")
            self._ensure_task_list(conn, project_id)
            title = _text(body.get("title", old["title"]), "タスク名", limit=300, required=True)
            description = _text(body.get("description", old["description"]), "説明", limit=20000)
            status, priority = body.get("status", old["status"]), body.get("priority", old["priority"])
            if status not in STATUS_LABELS:
                raise AppError("ステータスが正しくありません。")
            if priority not in ("normal", "high"):
                raise AppError("優先度が正しくありません。")
            due = _due_date(body.get("due_date", old["due_date"]))
            timestamp = now_iso()
            sort_order = old["sort_order"]
            if project_id != old["project_id"]:
                sort_order = self._next_task_order(conn, project_id)
            completed = old["completed_at"]
            if old["status"] != "done" and status == "done":
                completed = timestamp
            elif old["status"] == "done" and status != "done":
                completed = None
            try:
                conn.execute("""UPDATE tasks SET project_id=?,title=?,description=?,status=?,priority=?,due_date=?,updated_at=?,completed_at=?
                                WHERE id=?""",
                             (project_id, title, description, status, priority, due, timestamp, completed, task_id))
                if project_id != old["project_id"]:
                    conn.execute("UPDATE task_order SET sort_order=? WHERE task_id=?", (sort_order, task_id))
            except sqlite3.IntegrityError as exc:
                if conn.execute("SELECT 1 FROM projects WHERE id=?", (project_id,)).fetchone() is None:
                    raise AppError("指定したリストが見つかりません。", 404) from exc
                raise AppError("タスクを更新できませんでした。入力内容を確認してください。") from exc
            if old["status"] != status:
                text = f"ステータスを「{STATUS_LABELS[old['status']]}」から「{STATUS_LABELS[status]}」に変更しました。"
                conn.execute("INSERT INTO events(id,task_id,kind,body,created_at) VALUES(?,?,'status',?,?)",
                             (new_id(), task_id, text, timestamp))
            return self._task(conn, task_id)

    def move_task(self, task_id: str, body: dict[str, Any]) -> dict[str, Any]:
        task_id = _id(task_id, "タスクID")
        if body.keys() - {"project_id", "before_id"} or "project_id" not in body or "before_id" not in body:
            raise AppError("タスクの移動先が正しくありません。")
        project_id = _id(body["project_id"], "リストID")
        before_id = None if body["before_id"] is None else _id(body["before_id"], "移動先タスクID")
        with self.session(write=True) as conn:
            task = self._task(conn, task_id)
            if task["status"] == "done":
                raise AppError("完了したタスクは移動できません。", 409)
            self._ensure_task_list(conn, project_id)
            target_project = self._project(conn, project_id)
            if target_project["archived"]:
                raise AppError("アーカイブ済みのリストには移動できません。", 409)
            if before_id == task_id:
                raise AppError("移動先の位置が正しくありません。")
            if before_id is not None:
                before = conn.execute("SELECT id,project_id,status FROM tasks WHERE id=?", (before_id,)).fetchone()
                if before is None:
                    raise AppError("移動先のタスクが見つかりません。", 404)
                if before["project_id"] != project_id or before["status"] == "done":
                    raise AppError("移動先の位置が正しくありません。")

            source_ids = self._ordered_task_ids(conn, task["project_id"])
            destination_ids = source_ids if project_id == task["project_id"] else self._ordered_task_ids(conn, project_id)
            original_ids = list(source_ids)
            source_ids.remove(task_id)
            destination_ids = [item for item in destination_ids if item != task_id]
            index = len(destination_ids) if before_id is None else destination_ids.index(before_id)
            destination_ids.insert(index, task_id)

            if project_id == task["project_id"]:
                if destination_ids == original_ids:
                    return self._task(conn, task_id)
                self._write_task_order(conn, destination_ids)
            else:
                source_project = self._project(conn, task["project_id"])
                timestamp = now_iso()
                conn.execute("UPDATE tasks SET project_id=?,updated_at=? WHERE id=?",
                             (project_id, timestamp, task_id))
                self._write_task_order(conn, source_ids)
                self._write_task_order(conn, destination_ids)
                event_text = f"分類を「{source_project['name']}」から「{target_project['name']}」へ移動しました。"
                conn.execute("INSERT INTO events(id,task_id,kind,body,created_at) VALUES(?,?,'moved',?,?)",
                             (new_id(), task_id, event_text, timestamp))
            return self._task(conn, task_id)

    def _prune_deleted_task_snapshots_locked(self, now: float | None = None) -> None:
        now = time.monotonic() if now is None else now
        current_path = str(self.path)
        for token, snapshot in list(self._deleted_task_snapshots.items()):
            if snapshot["expires_at"] <= now or snapshot["path"] != current_path:
                self._deleted_task_snapshots.pop(token, None)

    def _remember_deleted_task_locked(self, snapshot: dict[str, Any]) -> str:
        self._prune_deleted_task_snapshots_locked()
        token = secrets.token_urlsafe(32)
        snapshot["path"] = str(self.path)
        snapshot["expires_at"] = time.monotonic() + DELETED_TASK_UNDO_TTL_SECONDS
        self._deleted_task_snapshots[token] = snapshot
        while len(self._deleted_task_snapshots) > MAX_DELETED_TASK_UNDO_SNAPSHOTS:
            self._deleted_task_snapshots.pop(next(iter(self._deleted_task_snapshots)))
        return token

    def delete_task(self, task_id: str) -> dict[str, str]:
        task_id = _id(task_id, "タスクID")
        with self.lock:
            with self.session(write=True) as conn:
                task_row = conn.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
                if task_row is None:
                    raise AppError("タスクが見つかりません。", 404)
                task = _dict(task_row)
                order_row = conn.execute("SELECT sort_order FROM task_order WHERE task_id=?", (task_id,)).fetchone()
                if order_row is None:
                    raise AppError("タスクの並び順を確認できません。", 409)
                task["sort_order"] = int(order_row["sort_order"])
                project_row = conn.execute("SELECT archived FROM projects WHERE id=?", (task["project_id"],)).fetchone()
                if project_row is None:
                    raise AppError("タスクの分類が見つかりません。", 409)
                project_order = [
                    {"id": row["id"], "sort_order": int(row["sort_order"])}
                    for row in conn.execute("""SELECT t.id, COALESCE(o.sort_order,0) AS sort_order
                        FROM tasks t LEFT JOIN task_order o ON o.task_id=t.id
                        WHERE t.project_id=?
                        ORDER BY COALESCE(o.sort_order,0), t.created_at DESC, t.id""",
                                            (task["project_id"],))
                ]
                snapshot = {
                    "task": task,
                    "project_archived": bool(project_row["archived"]),
                    "project_order": project_order,
                    "comments": [_dict(row) for row in conn.execute(
                        "SELECT * FROM comments WHERE task_id=? ORDER BY created_at,id", (task_id,))],
                    "links": [_dict(row) for row in conn.execute(
                        "SELECT * FROM links WHERE task_id=? ORDER BY created_at,id", (task_id,))],
                    "events": [_dict(row) for row in conn.execute(
                        "SELECT * FROM events WHERE task_id=? ORDER BY created_at,id", (task_id,))],
                }
                conn.execute("DELETE FROM comments WHERE task_id=?", (task_id,))
                conn.execute("DELETE FROM links WHERE task_id=?", (task_id,))
                conn.execute("DELETE FROM events WHERE task_id=?", (task_id,))
                conn.execute("DELETE FROM task_order WHERE task_id=?", (task_id,))
                conn.execute("DELETE FROM tasks WHERE id=?", (task_id,))
            undo_token = self._remember_deleted_task_locked(snapshot)
        return {"task_id": task_id, "title": task["title"], "undo_token": undo_token}

    def restore_deleted_task(self, body: dict[str, Any]) -> dict[str, Any]:
        if body.keys() - {"undo_token"} or "undo_token" not in body:
            raise AppError("削除取り消しの内容が正しくありません。")
        token = _text(body["undo_token"], "取り消しトークン", limit=200, required=True)
        with self.lock:
            self._prune_deleted_task_snapshots_locked()
            snapshot = self._deleted_task_snapshots.get(token)
            if snapshot is None:
                raise AppError("削除取り消しの期限が過ぎたか、すでに使用されています。", 409)
            if snapshot["path"] != str(self.path):
                self._deleted_task_snapshots.pop(token, None)
                raise AppError("保存先が変わったため、削除を取り消せません。", 409)

            task = snapshot["task"]
            try:
                with self.session(write=True) as conn:
                    if conn.execute("SELECT 1 FROM tasks WHERE id=?", (task["id"],)).fetchone():
                        raise AppError("同じIDのタスクが存在するため、削除を取り消せません。", 409)
                    project = conn.execute("SELECT archived FROM projects WHERE id=?", (task["project_id"],)).fetchone()
                    if project is None:
                        raise AppError("元の分類が見つからないため、削除を取り消せません。", 409)
                    if bool(project["archived"]) != snapshot["project_archived"]:
                        raise AppError("分類の保管状態が変わったため、削除を取り消せません。", 409)

                    current_order = [
                        {"id": row["id"], "sort_order": int(row["sort_order"])}
                        for row in conn.execute("""SELECT t.id, COALESCE(o.sort_order,0) AS sort_order
                            FROM tasks t LEFT JOIN task_order o ON o.task_id=t.id
                            WHERE t.project_id=?
                            ORDER BY COALESCE(o.sort_order,0), t.created_at DESC, t.id""",
                                                (task["project_id"],))
                    ]
                    expected_order = [row for row in snapshot["project_order"] if row["id"] != task["id"]]
                    if current_order != expected_order:
                        raise AppError("同じ分類のタスク順が変わったため、削除を取り消せません。", 409)

                    for table, rows in (("comments", snapshot["comments"]),
                                        ("links", snapshot["links"]),
                                        ("events", snapshot["events"])):
                        for row in rows:
                            if conn.execute(f"SELECT 1 FROM {table} WHERE id=?", (row["id"],)).fetchone():
                                raise AppError("関連データのIDが重複するため、削除を取り消せません。", 409)

                    columns = ("id", "project_id", "title", "description", "status", "priority",
                               "due_date", "created_at", "updated_at", "completed_at")
                    conn.execute("INSERT INTO tasks(id,project_id,title,description,status,priority,due_date,created_at,updated_at,completed_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                                 tuple(task[column] for column in columns))
                    conn.execute("INSERT INTO task_order(task_id,sort_order) VALUES(?,?)",
                                 (task["id"], task["sort_order"]))
                    conn.executemany("INSERT INTO comments(id,task_id,body,created_at) VALUES(?,?,?,?)",
                                     ((row["id"], row["task_id"], row["body"], row["created_at"])
                                      for row in snapshot["comments"]))
                    conn.executemany("INSERT INTO links(id,project_id,task_id,label,target,kind,created_at) VALUES(?,?,?,?,?,?,?)",
                                     ((row["id"], row["project_id"], row["task_id"], row["label"],
                                       row["target"], row["kind"], row["created_at"])
                                      for row in snapshot["links"]))
                    conn.executemany("INSERT INTO events(id,task_id,kind,body,created_at) VALUES(?,?,?,?,?)",
                                     ((row["id"], row["task_id"], row["kind"], row["body"], row["created_at"])
                                      for row in snapshot["events"]))
                    restored = self._task(conn, task["id"])
            except sqlite3.IntegrityError as exc:
                raise AppError("関連データが変更されたため、削除を取り消せません。", 409) from exc
            self._deleted_task_snapshots.pop(token, None)
            return restored

    def create_comment(self, body: dict[str, Any]) -> dict[str, Any]:
        task_id = _id(body.get("task_id"), "タスクID")
        text = _text(body.get("body"), "コメント", limit=10000, required=True)
        comment_id, timestamp = new_id(), now_iso()
        with self.session(write=True) as conn:
            if conn.execute("SELECT 1 FROM tasks WHERE id=?", (task_id,)).fetchone() is None:
                raise AppError("タスクが見つかりません。", 404)
            conn.execute("INSERT INTO comments(id,task_id,body,created_at) VALUES(?,?,?,?)",
                         (comment_id, task_id, text, timestamp))
            return _dict(conn.execute("SELECT * FROM comments WHERE id=?", (comment_id,)).fetchone())

    def create_link(self, body: dict[str, Any]) -> dict[str, Any]:
        task_id, project_id = body.get("task_id"), body.get("project_id")
        has_task, has_project = isinstance(task_id, str) and bool(task_id), isinstance(project_id, str) and bool(project_id)
        if has_task == has_project:
            raise AppError("タスクIDまたはリストIDのどちらか一方を指定してください。")
        task_id = _id(task_id, "タスクID") if has_task else None
        project_id = _id(project_id, "リストID") if has_project else None
        label = _text(body.get("label"), "リンク名", limit=200, required=True)
        target = normalize_link_target(_text(body.get("target"), "リンク先", limit=4000, required=True))
        kind = body.get("kind")
        if kind not in ("url", "file", "folder"):
            raise AppError("リンクの種類が正しくありません。")
        if urllib.parse.urlsplit(target).scheme.lower() in ("http", "https"):
            kind = "url"
        elif kind != "url":
            if Path(target).is_dir():
                kind = "folder"
            elif Path(target).is_file():
                kind = "file"
        _validate_link_target(kind, target, check_exists=False)
        link_id, timestamp = new_id(), now_iso()
        with self.session(write=True) as conn:
            if task_id and conn.execute("SELECT 1 FROM tasks WHERE id=?", (task_id,)).fetchone() is None:
                raise AppError("タスクが見つかりません。", 404)
            if project_id == UNASSIGNED_ID:
                self._ensure_task_list(conn, project_id)
            if project_id and conn.execute("SELECT 1 FROM projects WHERE id=?", (project_id,)).fetchone() is None:
                raise AppError("リストが見つかりません。", 404)
            conn.execute("INSERT INTO links(id,project_id,task_id,label,target,kind,created_at) VALUES(?,?,?,?,?,?,?)",
                         (link_id, project_id, task_id, label, target, kind, timestamp))
            return _dict(conn.execute("SELECT * FROM links WHERE id=?", (link_id,)).fetchone())

    def delete_link(self, link_id: str) -> None:
        with self.session(write=True) as conn:
            result = conn.execute("DELETE FROM links WHERE id=?", (_id(link_id, "リンクID"),))
            if not result.rowcount:
                raise AppError("リンクが見つかりません。", 404)

    def get_link(self, link_id: str) -> dict[str, Any]:
        with self.session() as conn:
            row = conn.execute("SELECT * FROM links WHERE id=?", (_id(link_id, "リンクID"),)).fetchone()
            if row is None:
                raise AppError("リンクが見つかりません。", 404)
            return _dict(row)

    def export_data(self) -> dict[str, Any]:
        state = self.get_state()
        if state["storage"]["recovery"]:
            raise AppError("保存先データベースを開いてからエクスポートしてください。", 409)
        return {"format": APP_FORMAT, "version": APP_VERSION,
                **{key: state[key] for key in ("projects", "tasks", "comments", "links", "events", "demo", "ui_settings")}}

    def _backup_locked(self) -> Path:
        backup_dir = self.path.parent / "backups"
        backup: Path | None = None
        try:
            backup_dir.mkdir(parents=True, exist_ok=True)
            backup = backup_dir / f"{self.path.stem}_{dt.datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:8]}.sqlite3"
            source = None
            target = None
            try:
                source = sqlite3.connect(self.path.resolve().as_uri() + "?mode=ro", uri=True, timeout=10)
                target = sqlite3.connect(backup, timeout=10)
                source.backup(target)
            finally:
                if target is not None:
                    target.close()
                if source is not None:
                    source.close()
            return backup
        except (OSError, sqlite3.DatabaseError) as exc:
            if backup is not None:
                with contextlib.suppress(OSError):
                    backup.unlink()
            raise AppError("バックアップを作成できませんでした。インポートを中止しました。", 500) from exc

    def backup(self) -> Path:
        with self.lock:
            if self.recovery:
                raise AppError("保存先データベースを開いてからバックアップしてください。", 409)
            return self._backup_locked()

    def import_data(self, value: dict[str, Any]) -> dict[str, Any]:
        if value.get("format") != APP_FORMAT or value.get("version") != APP_VERSION:
            raise AppError("このJSONの形式またはバージョンに対応していません。")
        rows = _validate_import(value)
        with self.lock:
            if self.recovery:
                raise AppError("保存先データベースを開いてからインポートしてください。", 409)
            backup = self._backup_locked()
            conn = self._connect(write=True)
            try:
                for table in ("comments", "links", "events", "tasks", "projects"):
                    conn.execute(f"DELETE FROM {table}")
                for r in rows["projects"]:
                    conn.execute("INSERT INTO projects(id,name,description,color,archived,created_at) VALUES(?,?,?,?,?,?)",
                                 (r["id"], r["name"], r["description"], r["color"], int(r["archived"]), r["created_at"]))
                for r in rows["tasks"]:
                    keys = ("id", "project_id", "title", "description", "status", "priority", "due_date", "created_at", "updated_at", "completed_at")
                    conn.execute("INSERT INTO tasks(id,project_id,title,description,status,priority,due_date,created_at,updated_at,completed_at) VALUES(?,?,?,?,?,?,?,?,?,?)", tuple(r[k] for k in keys))
                    conn.execute("INSERT INTO task_order(task_id,sort_order) VALUES(?,?)", (r["id"], r["sort_order"]))
                for r in rows["comments"]:
                    conn.execute("INSERT INTO comments VALUES(?,?,?,?)", tuple(r[k] for k in ("id", "task_id", "body", "created_at")))
                for r in rows["links"]:
                    conn.execute("INSERT INTO links VALUES(?,?,?,?,?,?,?)", tuple(r[k] for k in ("id", "project_id", "task_id", "label", "target", "kind", "created_at")))
                for r in rows["events"]:
                    conn.execute("INSERT INTO events VALUES(?,?,?,?,?)", tuple(r[k] for k in ("id", "task_id", "kind", "body", "created_at")))
                conn.execute("""INSERT INTO app_meta(key,value) VALUES('collapsed_projects',?)
                                ON CONFLICT(key) DO UPDATE SET value=excluded.value""",
                             (json.dumps(rows["ui_settings"]["collapsed_projects"], ensure_ascii=False),))
                self._save_project_order(conn, rows["ui_settings"]["project_order"])
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()
            self._deleted_task_snapshots.clear()
        return self.get_state()

    def switch_storage(self, raw_path: Any, action: Any) -> dict[str, Any]:
        if self.demo:
            raise AppError("デモ用データベースの保存先は変更できません。", 409)
        if action not in ("open", "create"):
            raise AppError("操作はopenまたはcreateで指定してください。")
        raw_path = _text(raw_path, "保存先", limit=4000, required=True)
        path = Path(raw_path).expanduser()
        if not path.is_absolute() and not PureWindowsPath(raw_path).is_absolute():
            raise AppError("保存先には絶対パスを指定してください。")
        path = path.resolve()
        with self.lock:
            created = False
            if action == "open":
                validate_database(path)
                try:
                    _ensure_task_order_schema(path)
                except sqlite3.DatabaseError as exc:
                    raise AppError("タスクの並び順を保存する準備ができません。保存先を確認してください。", 409) from exc
            else:
                if path.exists():
                    raise AppError("同じ名前のファイルがすでにあります。既存ファイルは上書きしません。別の名前を指定してください。", 409)
                if not path.parent.is_dir():
                    raise AppError("保存先のフォルダーが見つかりません。")
                try:
                    with path.open("xb"):
                        pass
                    created = True
                    initialize_database(path)
                    validate_database(path)
                except FileExistsError as exc:
                    raise AppError("同じ名前のファイルがすでにあります。既存ファイルは上書きしません。別の名前を指定してください。", 409) from exc
                except (OSError, AppError, sqlite3.DatabaseError):
                    if created:
                        with contextlib.suppress(OSError):
                            path.unlink()
                    raise
            try:
                _write_settings(path)
            except OSError as exc:
                raise AppError("保存先設定を書き込めません。アプリのフォルダーへのアクセス権を確認してください。", 500) from exc
            self.path, self.recovery, self.startup_error = path, False, None
            self._deleted_task_snapshots.clear()
        return self.get_state()

    def seed_demo(self) -> None:
        projects = [
            ("A社 設備更新", "受変電設備の更新計画と現地調査を管理します。", "#2563eb"),
            ("B社 図面改訂", "配管系統図と機器配置図の改訂。", "#0f766e"),
            ("社内・その他", "社内作業、定例、共有タスクをまとめます。", "#7c3aed"),
        ]
        titles = ["現地調査の日程を確定する", "既設盤の写真を整理する", "見積条件を協力会社へ送る",
                  "配管ルートの変更点を確認する", "改訂図面のチェックを依頼する", "機器表を更新する",
                  "月次の進捗をまとめる", "議事録を共有する", "来週の作業予定を確認する"]
        statuses = ["doing", "todo", "waiting", "done", "todo", "doing", "done", "waiting", "todo"]
        with self.session(write=True) as conn:
            project_ids = []
            for name, description, color in projects:
                pid = new_id()
                project_ids.append(pid)
                conn.execute("INSERT INTO projects VALUES(?,?,?,?,0,?)", (pid, name, description, color, now_iso()))
            task_ids = []
            for i, title in enumerate(titles):
                tid = new_id()
                task_ids.append(tid)
                created = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=i % 6)).isoformat(timespec="seconds").replace("+00:00", "Z")
                status = statuses[i]
                due = (dt.date.today() + dt.timedelta(days=i - 3)).isoformat() if i not in (2, 7) else ""
                pid = project_ids[0 if i < 3 else 1 if i < 6 else 2]
                sort_order = sum(1 for earlier in range(i) if project_ids[0 if earlier < 3 else 1 if earlier < 6 else 2] == pid)
                conn.execute("INSERT INTO tasks(id,project_id,title,description,status,priority,due_date,created_at,updated_at,completed_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                             (tid, pid, title, f"{title}。関係者へ共有し、完了後に記録を残します。", status,
                              "high" if i in (0, 3, 6) else "normal", due, created, created, created if status == "done" else None))
                conn.execute("INSERT INTO task_order(task_id,sort_order) VALUES(?,?)", (tid, sort_order))
                conn.execute("INSERT INTO events VALUES(?,?,?,?,?)", (new_id(), tid, "created", "タスクを作成しました。", created))
                if i in (0, 4, 6):
                    conn.execute("INSERT INTO comments VALUES(?,?,?,?)",
                                 (new_id(), tid, "担当者と期限を確認しました。次回の打ち合わせで状況を共有します。", created))
            conn.execute("INSERT INTO links VALUES(?, ?, NULL, ?, ?, 'url', ?)",
                         (new_id(), project_ids[0], "設備更新の参考資料", "https://www.meti.go.jp/", now_iso()))
            conn.execute("INSERT INTO links VALUES(?, NULL, ?, ?, ?, 'folder', ?)",
                         (new_id(), task_ids[-1], "共有フォルダー", str(APP_DIR), now_iso()))


def _validate_import(value: dict[str, Any]) -> dict[str, Any]:
    fields = ("projects", "tasks", "comments", "links", "events")
    for field in fields:
        if not isinstance(value.get(field), list) or len(value[field]) > 100000:
            raise AppError(f"JSONの{field}項目が正しくありません。")
    if "demo" in value and not isinstance(value["demo"], bool):
        raise AppError("JSONのdemo項目が正しくありません。")
    result: dict[str, Any] = {name: [] for name in fields}
    seen: dict[str, set[str]] = {name: set() for name in fields}

    def ident(group: str, row: Any) -> str:
        if not isinstance(row, dict):
            raise AppError("JSON内のデータ形式が正しくありません。")
        item_id = _id(row.get("id"))
        if item_id in seen[group]:
            raise AppError("JSONに重複したIDがあります。")
        seen[group].add(item_id)
        return item_id

    for r in value["projects"]:
        item = {"id": ident("projects", r), "name": _text(r.get("name"), "リスト名", limit=200, required=True),
                "description": _text(r.get("description", ""), "説明", limit=10000),
                "color": _color(r.get("color", "#64748b")), "archived": r.get("archived"),
                "created_at": _timestamp(r.get("created_at"), "作成日時")}
        if not isinstance(item["archived"], bool):
            raise AppError("JSONのアーカイブ項目が正しくありません。")
        result["projects"].append(item)
    pids = {r["id"] for r in result["projects"]}

    fallback_orders: dict[str, int] = {}
    for r in value["tasks"]:
        item = {"id": ident("tasks", r), "project_id": _id(r.get("project_id"), "リストID"),
                "title": _text(r.get("title"), "タスク名", limit=300, required=True),
                "description": _text(r.get("description", ""), "説明", limit=20000),
                "status": r.get("status"), "priority": r.get("priority"),
                "due_date": _due_date(r.get("due_date", "")),
                "created_at": _timestamp(r.get("created_at"), "作成日時"),
                "updated_at": _timestamp(r.get("updated_at"), "更新日時"), "completed_at": r.get("completed_at")}
        fallback_order = fallback_orders.get(item["project_id"], 0)
        sort_order = r.get("sort_order", fallback_order)
        if type(sort_order) is not int or sort_order < 0:
            raise AppError("JSONのタスクのsort_orderが正しくありません。")
        item["sort_order"] = sort_order
        fallback_orders[item["project_id"]] = fallback_order + 1
        if item["project_id"] not in pids:
            raise AppError("JSONのタスクが存在しないリストを参照しています。")
        if item["status"] not in STATUS_LABELS or item["priority"] not in ("normal", "high"):
            raise AppError("JSONのタスクのステータスまたは優先度が正しくありません。")
        if item["completed_at"] is not None:
            item["completed_at"] = _timestamp(item["completed_at"], "完了日時")
        result["tasks"].append(item)
    indexed_tasks: dict[str, list[tuple[int, int, dict[str, Any]]]] = {}
    for index, item in enumerate(result["tasks"]):
        indexed_tasks.setdefault(item["project_id"], []).append((item["sort_order"], index, item))
    for group in indexed_tasks.values():
        for normalized_order, (_, _, item) in enumerate(sorted(group, key=lambda entry: (entry[0], entry[1]))):
            item["sort_order"] = normalized_order
    tids = {r["id"] for r in result["tasks"]}

    for r in value["comments"]:
        item = {"id": ident("comments", r), "task_id": _id(r.get("task_id"), "タスクID"),
                "body": _text(r.get("body"), "コメント", limit=10000, required=True),
                "created_at": _timestamp(r.get("created_at"), "作成日時")}
        if item["task_id"] not in tids:
            raise AppError("JSONのコメントが存在しないタスクを参照しています。")
        result["comments"].append(item)
    for r in value["links"]:
        if not isinstance(r, dict):
            raise AppError("JSON内のデータ形式が正しくありません。")
        task_id = _id(r["task_id"], "タスクID") if r.get("task_id") is not None else None
        project_id = _id(r["project_id"], "リストID") if r.get("project_id") is not None else None
        if (task_id is None) == (project_id is None):
            raise AppError("JSONのリンクはリストまたはタスクのどちらか一方に関連付けてください。")
        if task_id is not None and task_id not in tids:
            raise AppError("JSONのリンクが存在しないタスクを参照しています。")
        if project_id is not None and project_id not in pids:
            raise AppError("JSONのリンクが存在しないリストを参照しています。")
        item = {"id": ident("links", r), "project_id": project_id, "task_id": task_id,
                "label": _text(r.get("label"), "リンク名", limit=200, required=True),
                "target": _text(r.get("target"), "リンク先", limit=4000, required=True),
                "kind": r.get("kind"), "created_at": _timestamp(r.get("created_at"), "作成日時")}
        if item["kind"] not in ("url", "file", "folder"):
            raise AppError("JSONのリンク種別が正しくありません。")
        _validate_link_target(item["kind"], item["target"], check_exists=False)
        result["links"].append(item)
    for r in value["events"]:
        item = {"id": ident("events", r), "task_id": _id(r.get("task_id"), "タスクID"),
                "kind": _text(r.get("kind"), "イベント種別", limit=100, required=True),
                "body": _text(r.get("body"), "イベント内容", limit=10000, required=True),
                "created_at": _timestamp(r.get("created_at"), "作成日時")}
        if item["task_id"] not in tids:
            raise AppError("JSONの履歴が存在しないタスクを参照しています。")
        result["events"].append(item)
    ui_settings = value.get("ui_settings", {})
    if not isinstance(ui_settings, dict) or ui_settings.keys() - {"collapsed_projects", "project_order"}:
        raise AppError("JSONの画面設定が正しくありません。")
    collapsed_projects = StoreManager._collapsed_projects(ui_settings.get("collapsed_projects", []))
    if any(project_id not in pids and project_id != UNASSIGNED_ID for project_id in collapsed_projects):
        raise AppError("JSONの画面設定が存在しないリストを参照しています。")
    default_order = [UNASSIGNED_ID, *(item["id"] for item in result["projects"]
                                     if item["id"] != UNASSIGNED_ID)]
    known_projects = pids | {UNASSIGNED_ID}
    if "project_order" in ui_settings:
        raw_order = ui_settings["project_order"]
        if not isinstance(raw_order, list) or len(raw_order) > 100000:
            raise AppError("JSONのproject_orderは分類IDの一覧で指定してください。")
        project_order: list[str] = []
        seen_order: set[str] = set()
        for item in raw_order:
            project_id = _id(item, "分類ID")
            if project_id not in known_projects:
                raise AppError("JSONの並び順が存在しない分類を参照しています。")
            if project_id in seen_order:
                raise AppError("JSONの並び順に重複した分類があります。")
            seen_order.add(project_id)
            project_order.append(project_id)
        project_order.extend(item for item in default_order if item not in seen_order)
    else:
        project_order = default_order
    result["ui_settings"] = {"collapsed_projects": collapsed_projects,
                             "project_order": project_order}
    return result


class AppHTTPServer(http.server.ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, address: tuple[str, int], store: StoreManager, token: str):
        self.store, self.token = store, token
        super().__init__(address, RequestHandler)


class RequestHandler(http.server.BaseHTTPRequestHandler):
    server: AppHTTPServer
    protocol_version = "HTTP/1.1"
    server_version = "ToDoTaskManager/1"
    sys_version = ""

    def log_message(self, fmt: str, *args: Any) -> None:
        return

    def _send(self, status: int, body: bytes = b"", content_type: str = "application/json; charset=utf-8",
              headers: dict[str, str] | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        if body and self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, status: int, value: Any, headers: dict[str, str] | None = None) -> None:
        self._send(status, json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), headers=headers)

    def _error(self, exc: AppError) -> None:
        headers = None
        if self.command in {"POST", "PATCH", "DELETE"}:
            # Some rejected requests have not consumed their body yet; do not parse it as the next request.
            self.close_connection = True
            headers = {"Connection": "close"}
        self._json(exc.status, {"error": exc.message}, headers)

    @property
    def origin(self) -> str:
        return f"http://127.0.0.1:{self.server.server_port}"

    def _guard_host(self) -> None:
        if self.client_address[0] not in ("127.0.0.1", "::1"):
            raise AppError("このサーバーにはローカル端末からのみ接続できます。", 403)
        if self.headers.get("Host") != f"127.0.0.1:{self.server.server_port}":
            raise AppError("接続先が正しくありません。", 403)

    def _has_cookie(self) -> bool:
        for part in self.headers.get("Cookie", "").split(";"):
            key, sep, value = part.strip().partition("=")
            if sep and key == COOKIE_NAME and secrets.compare_digest(value, self.server.token):
                return True
        return False

    def _authorize(self, mutation: bool = False) -> None:
        self._guard_host()
        if not self._has_cookie():
            raise AppError("セッションが切れました。アプリを再読み込みしてください。", 401)
        if mutation:
            if self.headers.get("Origin") != self.origin:
                raise AppError("別のサイトからの更新要求は受け付けません。", 403)
            site = self.headers.get("Sec-Fetch-Site")
            if site and site != "same-origin":
                raise AppError("別のサイトからの更新要求は受け付けません。", 403)

    def _body(self) -> dict[str, Any]:
        if self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower() != "application/json":
            raise AppError("Content-Typeはapplication/jsonを指定してください。", 415)
        try:
            size = int(self.headers.get("Content-Length", "-1"))
        except ValueError as exc:
            raise AppError("リクエストの長さが正しくありません。") from exc
        if size < 0 or size > MAX_BODY_BYTES:
            raise AppError("リクエストのサイズが上限を超えています。", 413)
        return _json_object(self.rfile.read(size))

    def do_GET(self) -> None:
        try:
            self._guard_host()
            parsed = urllib.parse.urlsplit(self.path)
            if parsed.path == "/" and not self._has_cookie():
                token = urllib.parse.parse_qs(parsed.query).get("token", [""])[0]
                if secrets.compare_digest(token, self.server.token):
                    self._send(302, headers={"Location": "/", "Set-Cookie": f"{COOKIE_NAME}={self.server.token}; HttpOnly; SameSite=Strict; Path=/"})
                    return
                raise AppError("起動URLから画面を開いてください。", 401)
            self._authorize()
            if parsed.path == "/api/state":
                self._json(200, self.server.store.get_state())
            elif parsed.path == "/api/export":
                value = self.server.store.export_data()
                name = f"tasks_export_{dt.datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
                self._json(200, value, {"Content-Disposition": f'attachment; filename="{name}"'})
            else:
                self._static(parsed.path)
        except AppError as exc:
            self._error(exc)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception:
            self._json(500, {"error": "サーバー内部でエラーが発生しました。"})

    def do_POST(self) -> None:
        self._mutate("POST")

    def do_PATCH(self) -> None:
        self._mutate("PATCH")

    def do_DELETE(self) -> None:
        self._mutate("DELETE")

    def _mutate(self, method: str) -> None:
        try:
            self._authorize(mutation=True)
            path = urllib.parse.urlsplit(self.path).path
            body = {} if method == "DELETE" else self._body()
            store = self.server.store
            if method == "POST" and path == "/api/projects":
                self._json(201, store.create_project(body))
            elif method == "POST" and (m := re.fullmatch(r"/api/projects/([^/]+)/move", path)):
                self._json(200, store.move_project(urllib.parse.unquote(m.group(1)), body))
            elif method == "PATCH" and (m := re.fullmatch(r"/api/projects/([^/]+)", path)):
                self._json(200, store.update_project(urllib.parse.unquote(m.group(1)), body))
            elif method == "POST" and path == "/api/tasks":
                self._json(201, store.create_task(body))
            elif method == "DELETE" and (m := re.fullmatch(r"/api/tasks/([^/]+)", path)):
                self._json(200, store.delete_task(urllib.parse.unquote(m.group(1))))
            elif method == "POST" and path == "/api/tasks/restore-deleted":
                self._json(200, store.restore_deleted_task(body))
            elif method == "POST" and (m := re.fullmatch(r"/api/tasks/([^/]+)/move", path)):
                self._json(200, store.move_task(urllib.parse.unquote(m.group(1)), body))
            elif method == "PATCH" and (m := re.fullmatch(r"/api/tasks/([^/]+)", path)):
                self._json(200, store.update_task(urllib.parse.unquote(m.group(1)), body))
            elif method == "POST" and path == "/api/ui-settings":
                self._json(200, {"ui_settings": store.update_ui_settings(body)})
            elif method == "POST" and path == "/api/comments":
                self._json(201, store.create_comment(body))
            elif method == "POST" and path == "/api/links":
                self._json(201, store.create_link(body))
            elif method == "DELETE" and (m := re.fullmatch(r"/api/links/([^/]+)", path)):
                store.delete_link(urllib.parse.unquote(m.group(1)))
                self._json(200, {"ok": True})
            elif method == "POST" and path == "/api/open":
                self._open_link(body)
            elif method == "POST" and path == "/api/storage":
                self._json(200, store.switch_storage(body.get("path"), body.get("action")))
            elif method == "POST" and path == "/api/backup":
                self._json(200, {"filename": str(store.backup())})
            elif method == "POST" and path == "/api/import":
                self._json(200, store.import_data(body))
            else:
                raise AppError("APIが見つかりません。", 404)
        except AppError as exc:
            self._error(exc)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except sqlite3.DatabaseError:
            self._json(500, {"error": "データベース処理に失敗しました。"})
        except Exception:
            self._json(500, {"error": "サーバー内部でエラーが発生しました。"})

    def _open_link(self, body: dict[str, Any]) -> None:
        link = self.server.store.get_link(_id(body.get("id"), "リンクID"))
        _validate_link_target(link["kind"], link["target"], check_exists=True)
        try:
            if link["kind"] == "url":
                opened = webbrowser.open(link["target"], new=2, autoraise=True)
            elif os.name == "nt":
                os.startfile(link["target"])  # type: ignore[attr-defined]
                opened = True
            else:
                opened = webbrowser.open(Path(link["target"]).resolve().as_uri(), new=2)
            if not opened:
                raise AppError("リンク先を既定のアプリで開けませんでした。", 500)
        except AppError:
            raise
        except OSError as exc:
            raise AppError("リンク先を既定のアプリで開けませんでした。", 500) from exc
        self._json(200, {"ok": True})

    def _static(self, path: str) -> None:
        files = {"/": "index.html", "/index.html": "index.html", "/app.js": "app.js", "/calendar.js": "calendar.js",
                 "/select.js": "select.js", "/links.js": "links.js",
                 "/notebook.css": "notebook.css", "/desktop.js": "desktop.js", "/reorder.js": "reorder.js",
                 "/styles.css": "styles.css", "/web/index.html": "index.html"}
        filename = files.get(path)
        if not filename:
            raise AppError("ページまたはファイルが見つかりません。", 404)
        try:
            body = (ASSET_DIR / filename).read_bytes()
        except OSError as exc:
            raise AppError("画面ファイルが見つかりません。webフォルダーを確認してください。", 404) from exc
        content_type = mimetypes.guess_type(filename)[0] or "application/octet-stream"
        if content_type.startswith("text/") or content_type == "application/javascript":
            content_type += "; charset=utf-8"
        self._send(200, body, content_type)


def start_server(store: StoreManager, port: int) -> tuple[AppHTTPServer, str]:
    token = secrets.token_urlsafe(32)
    server = AppHTTPServer(("127.0.0.1", port), store, token)
    url = f"http://127.0.0.1:{server.server_port}/?token={urllib.parse.quote(token)}"
    thread = threading.Thread(target=server.serve_forever, name="task-manager-http", daemon=True)
    thread.start()
    print(f"画面URL: {url}", flush=True)
    if store.startup_error:
        print(f"保存先の確認が必要です: {store.startup_error}", flush=True)
    return server, url


def run_app(server: AppHTTPServer, url: str, *, no_window: bool, browser: bool) -> int:
    if no_window or browser:
        if browser and not no_window:
            webbrowser.open(url, new=2)
        try:
            threading.Event().wait()
        except KeyboardInterrupt:
            pass
        finally:
            server.shutdown()
            server.server_close()
        return 0
    try:
        from PySide6.QtCore import QObject, Qt, QUrl, Signal, Slot
        from PySide6.QtGui import QFont, QFontMetrics, QIcon
        from PySide6.QtWebChannel import QWebChannel
        from PySide6.QtWebEngineCore import QWebEnginePage
        from PySide6.QtWebEngineWidgets import QWebEngineView
        from PySide6.QtWidgets import QApplication, QFileDialog, QMainWindow
        from native_drop import LocalFileDropFilter
    except ImportError:
        server.shutdown()
        server.server_close()
        with contextlib.suppress(OSError):
            (APP_DIR / "startup-error.log").write_text(traceback.format_exc(), encoding="utf-8")
        print("QtWebEngineを読み込めません。既定ブラウザーで起動するには --browser を指定してください。", file=sys.stderr)
        return 2

    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setApplicationName("ToDoTaskManager")

    class MainWindow(QMainWindow):
        initial_fit_done = False

        def resizeEvent(self, event: Any) -> None:
            if self.isVisible() and event.spontaneous():
                self.initial_fit_done = True
            super().resizeEvent(event)

        def closeEvent(self, event: Any) -> None:
            event.accept()
            app.quit()

    class NativeBridge(QObject):
        themeChanged = Signal(str)
        filesDropped = Signal(str)
        localDragChanged = Signal(bool)
        detailClosed = Signal(str)

        def __init__(self, parent: QMainWindow):
            super().__init__(parent)
            self.window = parent

        @Slot(result=str)
        def getTheme(self) -> str:
            return server.store.theme

        @Slot(str)
        def openTaskDetail(self, task_id: str) -> None:
            open_task_detail(task_id)

        @Slot(int, result=int)
        def fitInitialHeight(self, content_height: int) -> int:
            if not self.window.initial_fit_done:
                self.window.initial_fit_done = True
                area = self.window.screen().availableGeometry()
                limit = max(self.window.minimumHeight(), int(area.height() * .8))
                height = max(self.window.minimumHeight(), min(content_height, limit))
                self.window.resize(self.window.width(), height)
                frame = self.window.frameGeometry()
                if frame.bottom() > area.bottom():
                    self.window.move(self.window.x(), max(area.top(), area.bottom() - frame.height() + 1))
            return self.window.height()

        @Slot(result=str)
        def chooseFile(self) -> str:
            return QFileDialog.getOpenFileName(self.window, "ファイルを選択")[0]

        @Slot(result=str)
        def chooseFolder(self) -> str:
            return QFileDialog.getExistingDirectory(self.window, "フォルダーを選択")

        @Slot(str, result=str)
        def chooseDatabase(self, action: str) -> str:
            if action == "open":
                return QFileDialog.getOpenFileName(self.window, "データベースを開く", str(server.store.path.parent),
                                                   "データベース (*.sqlite3 *.db);;すべてのファイル (*)")[0]
            if action == "create":
                path = QFileDialog.getSaveFileName(self.window, "新しいデータベースを作成",
                                                   str(server.store.path.parent / "tasks.sqlite3"),
                                                   "データベース (*.sqlite3 *.db)")[0]
                if path and Path(path).suffix.lower() not in (".sqlite3", ".db"):
                    path += ".sqlite3"
                return path
            return ""

    class LocalPage(QWebEnginePage):
        def acceptNavigationRequest(self, url: QUrl, nav_type: Any, is_main_frame: bool) -> bool:
            if url.scheme() == "http" and url.host() == "127.0.0.1" and url.port() == server.server_port:
                return True
            if url.scheme() == "blob" and url.toString().startswith(f"blob:http://127.0.0.1:{server.server_port}/"):
                return True
            if url.scheme() in ("http", "https"):
                webbrowser.open(url.toString(), new=2)
            return False

    # 未送信コメントは従来の行内詳細と同じく、アプリ実行中だけ保持する。
    comment_drafts: dict[tuple[str, str], str] = {}
    detail_window = None

    class DetailBridge(NativeBridge):
        closeRequested = Signal()

        @Slot(result=str)
        def getCommentDraft(self) -> str:
            return comment_drafts.get((self.window.store_path, self.window.task_id), "")

        @Slot(str)
        def finishDetailClose(self, comment: str) -> None:
            key = (self.window.store_path, self.window.task_id)
            if comment:
                comment_drafts[key] = comment
            else:
                comment_drafts.pop(key, None)
            self.window.can_close = True
            self.window.close()

        @Slot(str, str)
        def finishTaskDelete(self, deleted_task: str, comment: str) -> None:
            self.window.deleted_task = deleted_task
            self.finishDetailClose(comment)

        @Slot(int, result=int)
        def fitDetailHeight(self, content_height: int) -> int:
            target = self.window
            if not target.isMaximized():
                area = target.screen().availableGeometry()
                frame_height = max(0, target.frameGeometry().height() - target.height())
                limit = max(target.minimumHeight(), area.height() - frame_height - 16)
                height = max(target.minimumHeight(), min(content_height, limit))
                if target.height() != height:
                    target.resize(target.width(), height)
                frame = target.frameGeometry()
                x = max(area.left(), min(frame.x(), area.right() - frame.width() + 1))
                y = max(area.top(), min(frame.y(), area.bottom() - frame.height() + 1))
                if (x, y) != (frame.x(), frame.y()):
                    target.move(x, y)
            return target.height()

    class DetailWindow(QMainWindow):
        def __init__(self, parent: QMainWindow, task_id: str):
            super().__init__(parent, Qt.WindowType.Dialog)
            self.task_id = task_id
            self.store_path = str(server.store.path)
            self.can_close = False
            self.deleted_task = ""
            self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
            self.setWindowModality(Qt.WindowModality.WindowModal)
            self.setWindowTitle("タスクの詳細")
            self.setWindowIcon(parent.windowIcon())
            area = parent.screen().availableGeometry()
            self.setMinimumSize(min(420, area.width()), min(300, area.height()))
            self.resize(min(540, area.width()), min(700, area.height() - 48))
            self.move(max(area.left(), min(parent.x(), area.right() - self.width())),
                      max(area.top(), min(parent.y(), area.bottom() - self.height() - 32)))
            self.web_view = QWebEngineView(self)
            self.web_view.setPage(LocalPage(view.page().profile(), self.web_view))
            self.channel = QWebChannel(self.web_view.page())
            self.bridge = DetailBridge(self)
            self.channel.registerObject("nativeBridge", self.bridge)
            self.web_view.page().setWebChannel(self.channel)
            self.web_view.setAcceptDrops(True)
            self.drop_filter = LocalFileDropFilter(self.web_view, self.bridge)
            app.installEventFilter(self.drop_filter)
            self.setCentralWidget(self.web_view)
            self.web_view.load(QUrl(f"http://127.0.0.1:{server.server_port}/#detail={urllib.parse.quote(task_id)}"))

        def closeEvent(self, event: Any) -> None:
            nonlocal detail_window
            if not self.can_close:
                event.ignore()
                self.web_view.page().runJavaScript(
                    "typeof requestDetailClose === 'function' && typeof native !== 'undefined' && !!native",
                    self.request_close)
                return
            app.removeEventFilter(self.drop_filter)
            detail_window = None
            bridge.detailClosed.emit(self.deleted_task)
            event.accept()

        def request_close(self, ready: bool) -> None:
            if ready:
                self.bridge.closeRequested.emit()
            else:
                # 読み込み失敗時も閉じられるようにする。
                self.can_close = True
                self.close()

    def open_task_detail(task_id: str) -> None:
        nonlocal detail_window
        if detail_window is None:
            detail_window = DetailWindow(window, task_id)
        detail_window.show()
        detail_window.raise_()
        detail_window.activateWindow()

    window = MainWindow()
    window.setWindowTitle("ToDoTaskManager")
    area = window.screen().availableGeometry()
    window.setMinimumSize(min(320, area.width()), min(300, area.height()))
    try:
        state = server.store.get_state()
    except AppError:
        state = {"projects": [], "tasks": [], "ui_settings": {}}
    projects = [p for p in state["projects"] if not p["archived"] and p["id"] != UNASSIGNED_ID]
    project_ids = {p["id"] for p in projects} | {UNASSIGNED_ID}
    collapsed = set(state.get("ui_settings", {}).get("collapsed_projects", []))
    tasks = [t for t in state["tasks"] if t["status"] != "done" and t["project_id"] in project_ids - collapsed]
    font = QFont("Yu Gothic UI")
    font.setPixelSize(13)
    metrics = QFontMetrics(font)
    text_width = max([metrics.horizontalAdvance(t["title"]) for t in tasks]
                     + [metrics.horizontalAdvance(p["name"]) for p in projects] + [0])
    width = min(max(360, text_width + 140), 520, max(320, int(area.width() * .85)))
    estimated_height = 150 + len(project_ids) * 50 + len(project_ids - collapsed) * 34 + len(tasks) * 40
    height = min(max(300, estimated_height), max(300, int(area.height() * .8)))
    window.resize(width, height)
    window.move(area.center().x() - width // 2, area.center().y() - height // 2)
    view = QWebEngineView(window)
    view.setPage(LocalPage(view))
    channel = QWebChannel(view.page())
    bridge = NativeBridge(window)
    view.setAcceptDrops(True)
    drop_filter = LocalFileDropFilter(view, bridge)
    app.installEventFilter(drop_filter)
    channel.registerObject("nativeBridge", bridge)
    view.page().setWebChannel(channel)

    def sync_system_theme(scheme: Any = None) -> None:
        if scheme == Qt.ColorScheme.Dark:
            theme = "dark"
        elif scheme == Qt.ColorScheme.Light:
            theme = "light"
        else:
            theme = _system_theme()
        server.store.theme = theme
        server.store.qt_theme_source = True
        bridge.themeChanged.emit(theme)
        if detail_window is not None:
            detail_window.bridge.themeChanged.emit(theme)

    app.styleHints().colorSchemeChanged.connect(sync_system_theme)
    sync_system_theme(app.styleHints().colorScheme())

    def download_requested(download: Any) -> None:
        suggested = download.suggestedFileName()
        filename, _ = QFileDialog.getSaveFileName(window, "ファイルを保存", str(Path.home() / suggested), "すべてのファイル (*)")
        if filename:
            download.setDownloadDirectory(str(Path(filename).parent))
            download.setDownloadFileName(Path(filename).name)
            download.accept()
        else:
            download.cancel()

    view.page().profile().downloadRequested.connect(download_requested)
    window.setCentralWidget(view)
    icon_path = ASSET_DIR.parent / "assets" / "icon.svg"
    if icon_path.is_file():
        window.setWindowIcon(QIcon(str(icon_path)))
    view.load(QUrl(url))
    window.show()
    try:
        return app.exec()
    finally:
        server.shutdown()
        server.server_close()


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="ToDoTaskManagerをローカルで起動します。")
    parser.add_argument("--port", type=int, default=0, help="HTTPポート番号（既定は自動割り当て）")
    parser.add_argument("--db", metavar="PATH", help="起動時に使うSQLiteデータベース")
    parser.add_argument("--demo", action="store_true", help="通常データと別のデモ用データベースを開く")
    parser.add_argument("--no-window", action="store_true", help="GUIなしでHTTPサーバーだけ起動する")
    parser.add_argument("--browser", action="store_true", help="Qtの代わりに既定ブラウザーで画面を開く")
    args = parser.parse_args(argv)
    if not 0 <= args.port <= 65535:
        parser.error("--portは0から65535で指定してください。")
    if args.demo and args.db:
        parser.error("--demoと--dbは同時に指定できません。")
    return args


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    store = StoreManager.from_args(args.db, args.demo)
    server, url = start_server(store, args.port)
    return run_app(server, url, no_window=args.no_window, browser=args.browser)


if __name__ == "__main__":
    raise SystemExit(main())

"""C++ API と Python 版を一時 DB で比較する。--driver に ttm-api-check.exe を指定する。"""

import argparse
from contextlib import closing
import json
import queue
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app


def python_request(store, method, path, body):
    """RequestHandler と同じ操作を HTTP を介さずに呼び出す。"""
    try:
        if method == "GET" and path == "/api/state":
            return 200, store.get_state()
        if method == "GET" and path == "/api/export":
            return 200, store.export_data()
        routes = {
            ("POST", "/api/projects"): (201, store.create_project),
            ("POST", "/api/tasks"): (201, store.create_task),
            ("POST", "/api/comments"): (201, store.create_comment),
            ("POST", "/api/links"): (201, store.create_link),
            ("POST", "/api/tasks/restore-deleted"): (200, store.restore_deleted_task),
            ("POST", "/api/ui-settings"): (200, lambda b: {"ui_settings": store.update_ui_settings(b)}),
            ("POST", "/api/import"): (200, store.import_data),
            ("POST", "/api/storage"): (200, lambda b: store.switch_storage(b.get("path"), b.get("action"))),
        }
        if (method, path) in routes:
            status, operation = routes[method, path]
            return status, operation(body)
        if method == "POST" and path == "/api/backup":
            return 200, {"filename": str(store.backup())}
        patterns = (
            ("PATCH", r"/api/projects/([^/]+)", store.update_project),
            ("POST", r"/api/projects/([^/]+)/move", store.move_project),
            ("PATCH", r"/api/tasks/([^/]+)", store.update_task),
            ("POST", r"/api/tasks/([^/]+)/move", store.move_task),
            ("DELETE", r"/api/tasks/([^/]+)", store.delete_task),
            ("DELETE", r"/api/links/([^/]+)", store.delete_link),
        )
        for verb, pattern, operation in patterns:
            match = re.fullmatch(pattern, path)
            if verb == method and match:
                result = operation(match[1]) if method == "DELETE" else operation(match[1], body)
                return 200, {"ok": True} if path.startswith("/api/links/") else result
        return 404, {"error": "APIが見つかりません。"}
    except app.AppError as exc:
        return exc.status, {"error": exc.message}


class Driver:
    def __init__(self, executable, app_dir, db=None, *, legacy_dir=None):
        self.stderr = tempfile.TemporaryFile(mode="w+b")
        command = [str(executable), "--app-dir", str(app_dir)]
        if legacy_dir is not None:
            command.extend(("--legacy-dir", str(legacy_dir)))
        if db is not None:
            command.extend(("--db", str(db)))
        self.process = subprocess.Popen(
            command,
            cwd=app_dir, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.stderr,
            text=True, encoding="utf-8", bufsize=1,
        )
        self.lines = queue.Queue()
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        try:
            for line in self.process.stdout:
                self.lines.put(line)
        finally:
            self.lines.put(None)

    def request(self, method, path, body):
        message = {"method": method, "path": path, "body": body}
        self.process.stdin.write(json.dumps(message, ensure_ascii=False) + "\n")
        self.process.stdin.flush()
        try:
            line = self.lines.get(timeout=20)
        except queue.Empty as exc:
            raise AssertionError(f"C++ 応答がタイムアウトしました。{message}") from exc
        if line is None:
            self.stderr.seek(0)
            raise AssertionError(f"C++ ドライバーが終了しました。{self.stderr.read().decode('utf-8', 'replace')}")
        response = json.loads(line)
        return response["status"], response["body"]

    def close(self):
        self.process.stdin.close()
        try:
            self.process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait()
        self.process.stdout.close()
        self.stderr.close()


class CompatibilityTests(unittest.TestCase):
    driver_path = None

    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="ttm-api-")
        self.addCleanup(temp.cleanup)
        # Windows CI can supply TEMP with an 8.3 short directory name.
        self.root = Path(temp.name).resolve(strict=True)
        self.py_dir, self.cpp_dir = self.root / "python", self.root / "cpp"
        self.py_dir.mkdir()
        self.cpp_dir.mkdir()
        self.py_db, self.cpp_db = self.py_dir / "tasks.sqlite3", self.cpp_dir / "tasks.sqlite3"
        app.initialize_database(self.py_db)
        shutil.copy2(self.py_db, self.cpp_db)
        settings = patch.object(app, "SETTINGS_PATH", self.py_dir / "settings.json")
        settings.start()
        self.addCleanup(settings.stop)
        self.refs = [{}, {}]
        self.driver = None
        self.start()
        self.addCleanup(self.stop)

    def start(self):
        self.store = app.StoreManager(self.py_db)
        self.driver = Driver(self.driver_path, self.cpp_dir, self.cpp_db)

    def stop(self):
        if self.driver:
            self.driver.close()
            self.driver = None

    def expand(self, value, side):
        if isinstance(value, str):
            return value.format_map(self.refs[side])
        if isinstance(value, list):
            return [self.expand(item, side) for item in value]
        if isinstance(value, dict):
            return {key: self.expand(item, side) for key, item in value.items()}
        return value

    def normalize(self, value, side, key=""):
        if isinstance(value, str):
            for name, actual in self.refs[side].items():
                if value == actual:
                    return f"@{name}"
            if key in ("created_at", "updated_at", "completed_at"):
                return "timestamp"
            return value
        if isinstance(value, list):
            items = [self.normalize(item, side) for item in value]
            if key in ("projects", "tasks", "comments", "links", "events"):
                return sorted(items, key=lambda item: json.dumps(item, sort_keys=True, ensure_ascii=False))
            return items
        if isinstance(value, dict):
            result = {}
            is_event = "kind" in value and "body" in value and "task_id" in value
            for name, item in value.items():
                if name == "theme" or (is_event and name == "id"):
                    continue
                if name == "storage" and isinstance(item, dict):
                    result[name] = {k: v for k, v in item.items() if k not in ("path", "can_copy_to_profile")}
                elif name == "filename":
                    result[name] = "backup"
                else:
                    result[name] = self.normalize(item, side, name)
            return result
        return value

    def call(self, method, path, body=None, *, save=None, token=False, status=200, other_body=None):
        bodies = [body or {}, (body if other_body is None else other_body) or {}]
        paths = [self.expand(path, side) for side in range(2)]
        bodies = [self.expand(bodies[side], side) for side in range(2)]
        responses = [python_request(self.store, method, paths[0], bodies[0]),
                     self.driver.request(method, paths[1], bodies[1])]
        self.assertEqual([response[0] for response in responses], [status, status],
                         f"{method} {path}: {responses}")
        values = [response[1] for response in responses]
        if save:
            field = "undo_token" if token else "id"
            for side in range(2):
                self.refs[side][save] = values[side][field]
        self.assertEqual(self.normalize(values[0], 0), self.normalize(values[1], 1),
                         f"{method} {path}")
        return values

    def test_quick_add_choices_and_storage_guard(self):
        def request(method, path, body=None):
            return self.driver.request(method, path, body or {})

        _, first = request("POST", "/api/projects", {"name": "設備"})
        _, second = request("POST", "/api/projects", {"name": "総務"})
        self.assertEqual(request("POST", f"/api/projects/{second['id']}/move",
                                 {"before_id": first["id"]})[0], 200)
        status, choices = request("GET", "/api/quick-tasks")
        self.assertEqual(status, 200)
        path = choices["storage"]["path"]
        self.assertFalse(choices["storage"]["recovery"])
        self.assertEqual(choices["ui_settings"]["project_order"],
                         ["__unassigned__", second["id"], first["id"]])
        for project in (second["id"], "__unassigned__"):
            status, task = request("POST", "/api/quick-tasks",
                                   {"title": "追加", "project_id": project, "expected_storage_path": path})
            self.assertEqual(status, 201)
            self.assertEqual(task["project_id"], project)
        self.assertEqual(request("PATCH", f"/api/projects/{first['id']}", {"archived": True})[0], 200)
        _, choices = request("GET", "/api/quick-tasks")
        self.assertTrue(next(p for p in choices["projects"] if p["id"] == first["id"])["archived"])
        for project, expected_path in ((first["id"], path), (second["id"], path + ".old")):
            status, _ = request("POST", "/api/quick-tasks",
                                {"title": "追加しない", "project_id": project, "expected_storage_path": expected_path})
            self.assertEqual(status, 409)
        _, state = request("GET", "/api/state")
        self.assertEqual(len(state["tasks"]), 2)

    def test_order_archive_delete_undo(self):
        self.call("POST", "/api/projects", {"name": "設備"}, save="p", status=201)
        self.call("POST", "/api/projects", {"name": "総務"}, save="q", status=201)
        for name in ("a", "b", "c"):
            self.call("POST", "/api/tasks", {"project_id": "{p}", "title": name}, save=name, status=201)
        self.call("POST", "/api/projects/{q}/move", {"before_id": "{p}"})
        self.call("POST", "/api/ui-settings", {"collapsed_projects": ["{p}"]})
        self.call("POST", "/api/tasks/{c}/move", {"project_id": "{p}", "before_id": "{b}"})
        self.call("POST", "/api/tasks/{b}/move", {"project_id": "{q}", "before_id": None})
        self.call("PATCH", "/api/projects/{q}", {"archived": True})
        self.call("POST", "/api/tasks/{a}/move", {"project_id": "{q}", "before_id": None}, status=409)
        self.call("PATCH", "/api/tasks/{a}", {"status": "done"})
        self.call("POST", "/api/tasks/{a}/move", {"project_id": "{p}", "before_id": None}, status=409)
        self.call("POST", "/api/comments", {"task_id": "{a}", "body": "引き継ぎ"}, save="comment", status=201)
        linked = self.root / "保持する資料.txt"
        linked.write_text("資料", encoding="utf-8")
        self.call("POST", "/api/links", {"task_id": "{a}", "label": "資料", "target": str(linked), "kind": "file"},
                  save="link", status=201)
        self.call("DELETE", "/api/tasks/{a}", save="undo", token=True)
        self.call("GET", "/api/state")
        self.assertTrue(linked.is_file())
        self.call("POST", "/api/tasks/restore-deleted", {"undo_token": "{undo}"})
        self.call("POST", "/api/tasks/restore-deleted", {"undo_token": "{undo}"}, status=409)
        self.call("DELETE", "/api/tasks/{c}", save="undo_c", token=True)
        self.call("PATCH", "/api/projects/{p}", {"archived": True})
        self.call("POST", "/api/tasks/restore-deleted", {"undo_token": "{undo_c}"}, status=409)
        self.call("PATCH", "/api/projects/{p}", {"archived": False})
        self.call("POST", "/api/tasks/restore-deleted", {"undo_token": "{undo_c}"})
        self.call("DELETE", "/api/tasks/{c}", save="conflict", token=True)
        self.call("POST", "/api/tasks", {"project_id": "{p}", "title": "追加", "due_date": "2026-12-25"},
                  save="added", status=201)
        self.call("POST", "/api/tasks/restore-deleted", {"undo_token": "{conflict}"}, status=409)
        self.call("DELETE", "/api/links/{link}")
        self.assertTrue(linked.is_file())
        self.stop()
        self.start()
        self.call("GET", "/api/state")

    def test_import_backup_switch_and_failed_writes(self):
        self.call("POST", "/api/tasks", {"title": "元タスク"}, save="task", status=201)
        exported = self.call("GET", "/api/export")
        self.call("POST", "/api/comments", {"task_id": "{task}", "body": "追加"}, save="comment", status=201)
        before = self.call("GET", "/api/state")
        untrusted = self.root / "既存ファイル.db"
        untrusted.write_text("保持", encoding="utf-8")
        self.call("POST", "/api/storage", {"action": "create", "path": str(untrusted)}, status=409)
        self.call("POST", "/api/storage", {"action": "open", "path": str(untrusted)}, status=400)
        self.assertEqual(untrusted.read_text(encoding="utf-8"), "保持")
        self.call("PATCH", "/api/tasks/{task}", {"due_date": "2026-02-30"}, status=400)
        self.call("POST", "/api/tasks", {"project_id": "missing", "title": "失敗"}, status=404)
        self.call("POST", "/api/links", {"task_id": "{task}", "label": "実行形式", "target": "C:\\temp\\test.exe", "kind": "file"}, status=400)
        self.assertEqual(before, self.call("GET", "/api/state"))
        for result in self.call("POST", "/api/backup"):
            with closing(sqlite3.connect(Path(result["filename"]).as_uri() + "?mode=ro", uri=True)) as conn:
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM comments").fetchone()[0], 1)
        invalid = [dict(value, tasks=[dict(value["tasks"][0], project_id="missing")]) for value in exported]
        self.call("POST", "/api/import", invalid[0], other_body=invalid[1], status=400)
        after = self.call("GET", "/api/state")
        self.assertEqual(before, after)
        self.call("POST", "/api/import", exported[0], other_body=exported[1])
        for directory in (self.py_dir, self.cpp_dir):
            backups = list((directory / "backups").glob("*.sqlite3"))
            self.assertTrue(backups, directory)
            for backup in backups:
                with closing(sqlite3.connect(backup)) as conn:
                    self.assertEqual(conn.execute("PRAGMA integrity_check").fetchone()[0], "ok")
                    self.assertEqual(conn.execute("SELECT COUNT(*) FROM comments").fetchone()[0], 1)
        self.call("DELETE", "/api/tasks/{task}", save="undo", token=True)
        new_paths = [str(directory / "new.sqlite3") for directory in (self.py_dir, self.cpp_dir)]
        self.call("POST", "/api/storage", {"action": "create", "path": new_paths[0]},
                  other_body={"action": "create", "path": new_paths[1]})
        self.py_db, self.cpp_db = map(Path, new_paths)
        self.call("POST", "/api/tasks/restore-deleted", {"undo_token": "{undo}"}, status=409)
        self.call("POST", "/api/storage", {"action": "create", "path": new_paths[0]},
                  other_body={"action": "create", "path": new_paths[1]}, status=409)
        self.call("POST", "/api/storage", {"action": "open", "path": str(self.py_dir / "tasks.sqlite3")},
                  other_body={"action": "open", "path": str(self.cpp_dir / "tasks.sqlite3")})
        self.py_db, self.cpp_db = self.py_dir / "tasks.sqlite3", self.cpp_dir / "tasks.sqlite3"
        self.call("GET", "/api/state")

    def test_legacy_sqlite_and_json(self):
        self.stop()
        for path in (self.py_db, self.cpp_db):
            with closing(sqlite3.connect(path)) as conn, conn:
                conn.execute("DROP TABLE task_order")
                conn.execute("INSERT INTO projects VALUES(?,?,?,?,?,?)", ("legacy", "旧分類", "", "#64748b", 0, "2026-01-01T00:00:00Z"))
                for task_id, due in (("late", "2026-02-20"), ("early", "2026-02-10")):
                    conn.execute("INSERT INTO tasks VALUES(?,?,?,?,?,?,?,?,?,?)",
                                 (task_id, "legacy", task_id, "", "todo", "normal", due,
                                  "2026-01-01T00:00:00Z", "2026-01-01T00:00:00Z", None))
        self.start()
        state = self.call("GET", "/api/state")
        for value in state:
            self.assertEqual([t["id"] for t in sorted(value["tasks"], key=lambda t: t["sort_order"])], ["early", "late"])
        exported = self.call("GET", "/api/export")
        for value in exported:
            value.pop("ui_settings")
            value["tasks"].reverse()
            for task in value["tasks"]:
                task.pop("sort_order")
        self.call("POST", "/api/import", exported[0], other_body=exported[1])
        self.stop()
        self.start()
        self.call("GET", "/api/state")

    def test_missing_saved_file_uses_recovery_without_creating_default(self):
        self.stop()
        for directory in (self.py_dir, self.cpp_dir):
            (directory / "settings.json").write_text(
                json.dumps({"storage_path": str(directory / "移動済み.sqlite3")}), encoding="utf-8",
            )
        with patch.object(app, "DEFAULT_DB_PATH", self.py_dir / "data" / "tasks.sqlite3"):
            self.store = app.StoreManager.from_args(None, False)
        self.driver = Driver(self.driver_path, self.cpp_dir, None)
        states = self.call("GET", "/api/state")
        for directory, state in zip((self.py_dir, self.cpp_dir), states, strict=True):
            self.assertTrue(state["storage"]["recovery"])
            self.assertEqual(Path(state["storage"]["path"]), directory / "移動済み.sqlite3")
            self.assertFalse((directory / "data" / "tasks.sqlite3").exists())
        self.call("POST", "/api/backup", status=409)
        states = self.call("POST", "/api/storage", {"action": "open", "path": str(self.py_db)},
                           other_body={"action": "open", "path": str(self.cpp_db)})
        self.assertTrue(all(not state["storage"]["recovery"] for state in states))

    def test_link_wrappers_file_url_folder_and_web_url(self):
        self.call("POST", "/api/tasks", {"title": "資料の確認"}, save="task", status=201)
        file = self.root / "日本語 資料.txt"
        file.write_text("資料", encoding="utf-8")
        for index, target in enumerate((f'"{file}"', f'“{file}”', f'<"{file}">', file.as_uri())):
            rows = self.call("POST", "/api/links",
                             {"task_id": "{task}", "label": "資料", "kind": "file", "target": target},
                             save=f"link{index}", status=201)
            self.assertTrue(all(row["kind"] == "file" and row["target"] == str(file) for row in rows))
        rows = self.call("POST", "/api/links",
                         {"task_id": "{task}", "label": "フォルダー", "kind": "file", "target": f"<{self.root}>"},
                         save="folder", status=201)
        self.assertTrue(all(row["kind"] == "folder" for row in rows))
        rows = self.call("POST", "/api/links",
                         {"task_id": "{task}", "label": "Web", "kind": "file", "target": "<https://example.com/a>"},
                         save="web", status=201)
        self.assertTrue(all(row["kind"] == "url" for row in rows))

    def test_python_can_read_and_write_cpp_database(self):
        self.call("POST", "/api/projects", {"name": "相互運用"}, save="project", status=201)
        self.call("POST", "/api/tasks", {"project_id": "{project}", "title": "共有"}, save="task", status=201)
        external = app.StoreManager(self.cpp_db)
        py_comment = self.store.create_comment({"task_id": self.refs[0]["task"], "body": "Python から更新"})
        cpp_comment = external.create_comment({"task_id": self.refs[1]["task"], "body": "Python から更新"})
        self.refs[0]["comment"] = py_comment["id"]
        self.refs[1]["comment"] = cpp_comment["id"]
        states = self.call("GET", "/api/state")
        self.assertEqual(self.normalize(external.get_state(), 1), self.normalize(states[1], 1))


class ProfileMigrationTests(unittest.TestCase):
    driver_path = None

    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="ttm-profile-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve(strict=True)
        self.legacy = self.root / "旧版"
        self.profile = self.root / "AppData"
        self.other_install = self.root / "新しい展開先"
        for folder in (self.legacy, self.profile, self.other_install):
            folder.mkdir()

    def state(self, legacy_dir):
        with closing(Driver(self.driver_path, self.profile, legacy_dir=legacy_dir)) as driver:
            status, state = driver.request("GET", "/api/state", {})
        self.assertEqual(status, 200)
        return state

    def test_portable_database_with_wal_migrates_once_across_installs(self):
        with closing(Driver(self.driver_path, self.legacy)) as driver:
            status, state = driver.request("GET", "/api/state", {})
        self.assertEqual(status, 200)
        original = Path(state["storage"]["path"])
        with closing(sqlite3.connect(original)) as connection:
            connection.execute("PRAGMA journal_mode=WAL")
            connection.execute("BEGIN")
            connection.execute("SELECT count(*) FROM tasks").fetchone()
            with closing(Driver(self.driver_path, self.legacy)) as driver:
                status, task = driver.request("POST", "/api/tasks", {"title": "移行するタスク"})
                self.assertEqual(status, 201)
            self.assertGreater(original.with_name(original.name + "-wal").stat().st_size, 0)
            migrated = self.state(self.legacy)
            self.assertFalse(migrated["storage"]["recovery"])
            self.assertEqual(migrated["storage"]["path"], str(self.profile / "data" / "tasks.sqlite3"))
            self.assertEqual([row["id"] for row in migrated["tasks"]], [task["id"]])
        with closing(Driver(self.driver_path, self.profile, legacy_dir=self.other_install)) as driver:
            status, added = driver.request("POST", "/api/tasks", {"title": "クイック追加と同じ経路"})
            self.assertEqual(status, 201)
        self.assertEqual({row["id"] for row in self.state(self.other_install)["tasks"]}, {task["id"], added["id"]})
        with closing(Driver(self.driver_path, self.legacy)) as driver:
            _, state = driver.request("GET", "/api/state", {})
        self.assertEqual([row["id"] for row in state["tasks"]], [task["id"]])

    def test_copy_from_separate_install_keeps_both_databases(self):
        with closing(Driver(self.driver_path, self.legacy)) as driver:
            _, legacy_state = driver.request("GET", "/api/state", {})
            source = Path(legacy_state["storage"]["path"])
            status, task = driver.request("POST", "/api/tasks", {"title": "旧版のタスク"})
            self.assertEqual(status, 201)
        with closing(Driver(self.driver_path, self.profile, legacy_dir=self.other_install)) as driver:
            _, initial_state = driver.request("GET", "/api/state", {})
            original_default = Path(initial_state["storage"]["path"])
            status, _ = driver.request("POST", "/api/storage", {"action": "copy-to-profile", "path": str(source)})
            self.assertEqual(status, 200)
        state = self.state(self.other_install)
        copied = Path(state["storage"]["path"])
        self.assertEqual(copied.parent, self.profile / "data")
        self.assertNotEqual(copied, original_default)
        self.assertEqual([row["id"] for row in state["tasks"]], [task["id"]])
        self.assertTrue(original_default.is_file())
        self.assertTrue(source.is_file())

    def test_interrupted_portable_migration_retries_from_saved_source(self):
        original = self.legacy / "data" / "tasks.sqlite3"
        with closing(Driver(self.driver_path, self.legacy)) as driver:
            status, task = driver.request("POST", "/api/tasks", {"title": "再試行するタスク"})
            self.assertEqual(status, 201)
        (self.profile / "settings.json").write_text(json.dumps({
            "storage_path": str(original), "pending_portable_migration": True,
        }), encoding="utf-8")
        # Model an earlier attempt that had published a database but not its settings.
        default = self.profile / "data" / "tasks.sqlite3"
        default.parent.mkdir()
        app.initialize_database(default)
        state = self.state(self.other_install)
        self.assertFalse(state["storage"]["recovery"])
        self.assertEqual([row["id"] for row in state["tasks"]], [task["id"]])
        self.assertNotEqual(Path(state["storage"]["path"]), default)
        self.assertTrue(default.is_file())
        self.assertTrue(original.is_file())
        self.assertNotIn("pending_portable_migration", json.loads((self.profile / "settings.json").read_text(encoding="utf-8")))

    def test_missing_remembered_database_opens_recovery(self):
        settings = self.legacy / "settings.json"
        missing = self.legacy / "選択済み.sqlite3"
        settings.write_text(json.dumps({"storage_path": str(missing)}), encoding="utf-8")
        state = self.state(self.legacy)
        self.assertTrue(state["storage"]["recovery"])
        self.assertFalse((self.profile / "data" / "tasks.sqlite3").exists())
        self.assertTrue(self.state(self.other_install)["storage"]["recovery"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--driver", type=Path, required=True)
    args, remaining = parser.parse_known_args()
    CompatibilityTests.driver_path = ProfileMigrationTests.driver_path = args.driver.resolve(strict=True)
    unittest.main(argv=[sys.argv[0], *remaining])

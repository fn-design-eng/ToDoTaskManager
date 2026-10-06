import http.client
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

import app


class StoreManagerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.db = self.root / "tasks.sqlite3"
        app.initialize_database(self.db)
        self.store = app.StoreManager(self.db)

    def tearDown(self):
        self.temp.cleanup()

    def test_reopen_keeps_task_history_comments_and_links(self):
        project = self.store.create_project({"name": "設備更新", "description": "", "color": "#28735e"})
        task = self.store.create_task({
            "project_id": project["id"], "title": "現地調査", "description": "",
            "status": "todo", "priority": "high", "due_date": "",
        })
        comment = self.store.create_comment({"task_id": task["id"], "body": "写真を確認"})
        link = self.store.create_link({
            "task_id": task["id"], "label": "参考ページ",
            "target": "https://example.com/reference", "kind": "url",
        })

        completed = self.store.update_task(task["id"], {"status": "done"})
        self.assertIsNotNone(completed["completed_at"])
        reopened = self.store.update_task(task["id"], {"status": "todo"})
        self.assertIsNone(reopened["completed_at"])

        reopened_store = app.StoreManager(self.db)
        state = reopened_store.get_state()
        self.assertEqual(state["comments"][0]["id"], comment["id"])
        self.assertEqual(state["links"][0]["id"], link["id"])
        self.assertEqual(state["tasks"][0]["status"], "todo")
        self.assertEqual([event["kind"] for event in state["events"]].count("status"), 2)

    def test_backup_import_validation_and_storage_switch(self):
        project = self.store.create_project({"name": "元データ", "description": "", "color": "#28735e"})
        task = self.store.create_task({
            "project_id": project["id"], "title": "確認", "description": "",
            "status": "todo", "priority": "normal", "due_date": "",
        })
        exported = self.store.export_data()

        target = self.root / "restored.sqlite3"
        app.initialize_database(target)
        restored = app.StoreManager(target)
        imported = restored.import_data(exported)
        self.assertEqual(imported["tasks"][0]["id"], task["id"])
        backups = list((self.root / "backups").glob("restored_*.sqlite3"))
        self.assertEqual(len(backups), 1)
        app.validate_database(backups[0])

        invalid = dict(exported)
        invalid["tasks"] = [{"id": "orphan", "project_id": "missing"}]
        with self.assertRaises(app.AppError):
            restored.import_data(invalid)
        self.assertEqual(len(restored.get_state()["tasks"]), 1)

        settings = self.root / "settings.json"
        with patch.object(app, "SETTINGS_PATH", settings):
            untrusted = self.root / "other.db"
            untrusted.write_text("keep this file", encoding="utf-8")
            with self.assertRaises(app.AppError):
                restored.switch_storage(untrusted, "open")
            with self.assertRaises(app.AppError):
                restored.switch_storage(untrusted, "create")
            self.assertEqual(untrusted.read_text(encoding="utf-8"), "keep this file")
            new_path = self.root / "fresh.sqlite3"
            state = restored.switch_storage(str(new_path), "create")
            self.assertEqual(Path(state["storage"]["path"]), new_path.resolve())
            self.assertFalse(state["storage"]["recovery"])
            self.assertEqual(json.loads(settings.read_text(encoding="utf-8"))["storage_path"], str(new_path.resolve()))

    def test_demo_seed_is_separate_and_has_sample_history(self):
        demo_path = self.root / "demo.sqlite3"
        app.initialize_database(demo_path)
        demo = app.StoreManager(demo_path, demo=True)
        demo.seed_demo()
        state = demo.get_state()
        self.assertEqual(len(state["projects"]), 3)
        self.assertEqual(len(state["tasks"]), 9)
        self.assertGreaterEqual(len(state["comments"]), 2)
        self.assertTrue(state["demo"])
        self.assertEqual(state["tasks"][0]["status"], "doing")

    def test_unassigned_task_and_existing_data_format(self):
        task = self.store.create_task({"title": "共通タスク"})
        self.assertEqual(task["project_id"], app.UNASSIGNED_ID)
        project = self.store.create_project({"name": "庶務"})
        moved = self.store.update_task(task["id"], {"project_id": project["id"], "due_date": "2026-10-20"})
        self.assertEqual(moved["project_id"], project["id"])
        returned = self.store.update_task(task["id"], {"project_id": "", "title": "更新したタスク"})
        self.assertEqual(returned["project_id"], app.UNASSIGNED_ID)
        self.assertEqual(returned["due_date"], "2026-10-20")
        with self.assertRaises(app.AppError):
            self.store.update_project(app.UNASSIGNED_ID, {"archived": True})
        exported = self.store.export_data()
        self.assertEqual(exported["version"], 1)
        target = self.root / "imported.sqlite3"
        app.initialize_database(target)
        restored = app.StoreManager(target)
        restored.import_data(exported)
        self.assertEqual(restored.get_state()["tasks"][0], returned)
        self.assertEqual(len(restored.get_state()["projects"]), 2)

    def test_http_session_and_same_origin_guard(self):
        token = "test-session-token"
        server = app.AppHTTPServer(("127.0.0.1", 0), self.store, token)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=3)
        try:
            connection.request("GET", "/api/state")
            response = connection.getresponse()
            self.assertEqual(response.status, 401)
            response.read()

            connection.request("GET", "/?token=" + token)
            bootstrap = connection.getresponse()
            self.assertEqual(bootstrap.status, 302)
            cookie = bootstrap.getheader("Set-Cookie").split(";", 1)[0]
            bootstrap.read()

            connection.request("POST", "/api/projects", body=json.dumps({
                "name": "CSRF拒否", "description": "", "color": "#28735e",
            }), headers={"Cookie": cookie, "Content-Type": "application/json"})
            response = connection.getresponse()
            self.assertEqual(response.status, 403)
            response.read()

            connection.request("POST", "/api/projects", body=json.dumps({
                "name": "案件", "description": "", "color": "#28735e",
            }), headers={"Cookie": cookie, "Content-Type": "application/json",
                         "Origin": f"http://127.0.0.1:{server.server_port}"})
            response = connection.getresponse()
            response_body = response.read()
            self.assertEqual(response.status, 201, response_body.decode("utf-8"))

            connection.request("GET", "/api/state", headers={"Host": "evil.test", "Cookie": cookie})
            response = connection.getresponse()
            self.assertEqual(response.status, 403)
            response.read()
        finally:
            connection.close()
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

    def test_theme_comes_from_system_mode_not_saved_preference(self):
        settings = self.root / "settings.json"
        settings.write_text(json.dumps({
            "storage_path": str(self.db), "theme": "light",
        }), encoding="utf-8")
        with patch.object(app, "SETTINGS_PATH", settings), patch.object(app, "_system_theme", return_value="dark"):
            loaded = app.StoreManager.from_args(None, False)
            self.assertEqual(loaded.get_state()["theme"], "dark")

    def test_pasted_link_wrappers_and_file_urls(self):
        task = self.store.create_task({"title": "資料確認"})
        file = self.root / "日本語 資料.txt"
        file.write_text("test", encoding="utf-8")
        for target in (f'"{file}"', f'“{file}”', f'”{file}”', f'<{file}>', f' <"{file}"> ', file.as_uri()):
            with self.subTest(target=target):
                link = self.store.create_link({"task_id": task["id"], "target": target, "label": "資料", "kind": "file"})
                self.assertEqual(link["target"], str(file))
                app._validate_link_target(link["kind"], link["target"], check_exists=True)
        folder = self.store.create_link({"task_id": task["id"], "target": f'<{self.root}>', "label": "フォルダー", "kind": "file"})
        self.assertEqual(folder["kind"], "folder")
        url = self.store.create_link({"task_id": task["id"], "target": '<https://example.com/a>', "label": "Web", "kind": "file"})
        self.assertEqual(url["kind"], "url")
        with self.assertRaises(app.AppError):
            self.store.create_link({"task_id": task["id"], "target": '"C:\\test.exe"', "label": "実行ファイル", "kind": "file"})


if __name__ == "__main__":
    unittest.main()

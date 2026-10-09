import http.client
import json
import sqlite3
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

    def test_task_order_move_reopen_and_completed_task_rejection(self):
        first_project = self.store.create_project({"name": "一課"})
        second_project = self.store.create_project({"name": "二課"})
        first = self.store.create_task({"project_id": first_project["id"], "title": "先頭"})
        second = self.store.create_task({"project_id": first_project["id"], "title": "中間"})
        third = self.store.create_task({"project_id": first_project["id"], "title": "末尾"})
        self.assertEqual([task["sort_order"] for task in (first, second, third)], [0, 1, 2])

        moved = self.store.move_task(third["id"], {"project_id": first_project["id"], "before_id": second["id"]})
        self.assertEqual(moved["sort_order"], 1)
        self.assertEqual([task["id"] for task in sorted(self.store.get_state()["tasks"], key=lambda item: item["sort_order"])
                          if task["project_id"] == first_project["id"]],
                         [first["id"], third["id"], second["id"]])
        unchanged = self.store.move_task(third["id"], {"project_id": first_project["id"], "before_id": second["id"]})
        self.assertEqual(unchanged["sort_order"], 1)

        moved = self.store.move_task(second["id"], {"project_id": second_project["id"], "before_id": None})
        self.assertEqual(moved["project_id"], second_project["id"])
        self.assertEqual(moved["sort_order"], 0)
        reopened = app.StoreManager(self.db)
        self.assertEqual([task["id"] for task in sorted(reopened.get_state()["tasks"], key=lambda item: item["sort_order"])
                          if task["project_id"] == first_project["id"]],
                         [first["id"], third["id"]])

        completed = reopened.update_task(third["id"], {"status": "done"})
        self.assertIsNotNone(completed["completed_at"])
        before = [(task["id"], task["project_id"], task["sort_order"]) for task in reopened.get_state()["tasks"]]
        with self.assertRaises(app.AppError):
            reopened.move_task(third["id"], {"project_id": second_project["id"], "before_id": None})
        self.assertEqual([(task["id"], task["project_id"], task["sort_order"])
                          for task in reopened.get_state()["tasks"]], before)
        reopened.update_task(third["id"], {"status": "todo"})
        reopened.move_task(third["id"], {"project_id": second_project["id"], "before_id": None})
        self.assertEqual(next(task for task in reopened.get_state()["tasks"] if task["id"] == third["id"])["project_id"],
                         second_project["id"])

    def test_delete_task_undo_restores_children_and_original_order(self):
        project = self.store.create_project({"name": "削除確認"})
        first = self.store.create_task({"project_id": project["id"], "title": "先頭"})
        task = self.store.create_task({"project_id": project["id"], "title": "削除対象"})
        last = self.store.create_task({"project_id": project["id"], "title": "末尾"})
        comment = self.store.create_comment({"task_id": task["id"], "body": "引き継ぎ事項"})
        linked_file = self.root / "保持する資料.txt"
        linked_file.write_text("資料", encoding="utf-8")
        link = self.store.create_link({
            "task_id": task["id"], "label": "資料", "target": str(linked_file), "kind": "file",
        })
        task = self.store.update_task(task["id"], {"status": "done"})
        original_events = sorted((event for event in self.store.get_state()["events"]
                                  if event["task_id"] == task["id"]), key=lambda item: item["id"])

        deleted = self.store.delete_task(task["id"])
        self.assertEqual(set(deleted), {"task_id", "title", "undo_token"})
        self.assertEqual((deleted["task_id"], deleted["title"]), (task["id"], task["title"]))
        state = self.store.get_state()
        self.assertNotIn(task["id"], {item["id"] for item in state["tasks"]})
        self.assertFalse(any(item["task_id"] == task["id"] for item in state["comments"] + state["links"] + state["events"]))
        self.assertTrue(linked_file.exists())

        restored = self.store.restore_deleted_task({"undo_token": deleted["undo_token"]})
        self.assertEqual(restored, task)
        state = self.store.get_state()
        self.assertEqual([item["id"] for item in sorted(
            (item for item in state["tasks"] if item["project_id"] == project["id"]),
            key=lambda item: item["sort_order"])], [first["id"], task["id"], last["id"]])
        self.assertIn(comment["id"], {item["id"] for item in state["comments"]})
        self.assertIn(link["id"], {item["id"] for item in state["links"]})
        self.assertEqual(sorted((event for event in state["events"] if event["task_id"] == task["id"]),
                                key=lambda item: item["id"]), original_events)
        with self.assertRaises(app.AppError):
            self.store.restore_deleted_task({"undo_token": deleted["undo_token"]})

    def test_delete_task_undo_rejects_order_conflict_and_other_database(self):
        project = self.store.create_project({"name": "競合確認"})
        task = self.store.create_task({"project_id": project["id"], "title": "元タスク"})
        self.store.create_comment({"task_id": task["id"], "body": "復元対象"})
        deleted = self.store.delete_task(task["id"])

        other_db = self.root / "other.sqlite3"
        app.initialize_database(other_db)
        other_store = app.StoreManager(other_db)
        with self.assertRaises(app.AppError):
            other_store.restore_deleted_task({"undo_token": deleted["undo_token"]})

        self.store.create_task({"project_id": project["id"], "title": "後から追加"})
        with self.assertRaises(app.AppError) as caught:
            self.store.restore_deleted_task({"undo_token": deleted["undo_token"]})
        self.assertEqual(caught.exception.status, 409)
        self.assertNotIn(task["id"], {item["id"] for item in self.store.get_state()["tasks"]})
        self.assertFalse(any(item["task_id"] == task["id"] for item in self.store.get_state()["comments"]))

    def test_delete_task_undo_is_invalidated_by_storage_switch_and_json_import(self):
        task = self.store.create_task({"title": "保存先切替"})
        token = self.store.delete_task(task["id"])["undo_token"]
        switched_db = self.root / "switched.sqlite3"
        app.initialize_database(switched_db)
        with patch.object(app, "SETTINGS_PATH", self.root / "settings.json"):
            self.store.switch_storage(str(switched_db), "open")
        with self.assertRaises(app.AppError):
            self.store.restore_deleted_task({"undo_token": token})

        imported_task = self.store.create_task({"title": "JSON復元"})
        imported_token = self.store.delete_task(imported_task["id"])["undo_token"]
        exported = self.store.export_data()
        self.store.import_data(exported)
        with self.assertRaises(app.AppError):
            self.store.restore_deleted_task({"undo_token": imported_token})

    def test_delete_task_undo_rejects_changed_or_missing_classification(self):
        project = self.store.create_project({"name": "分類状態確認"})
        task = self.store.create_task({"project_id": project["id"], "title": "保管状態"})
        deleted = self.store.delete_task(task["id"])
        self.store.update_project(project["id"], {"archived": True})
        with self.assertRaises(app.AppError) as caught:
            self.store.restore_deleted_task({"undo_token": deleted["undo_token"]})
        self.assertEqual(caught.exception.status, 409)
        self.assertNotIn(task["id"], {item["id"] for item in self.store.get_state()["tasks"]})
        self.store.update_project(project["id"], {"archived": False})
        self.assertEqual(self.store.restore_deleted_task({"undo_token": deleted["undo_token"]})["id"], task["id"])

        vanished_project = self.store.create_project({"name": "消失分類"})
        vanished_task = self.store.create_task({"project_id": vanished_project["id"], "title": "元分類なし"})
        vanished_token = self.store.delete_task(vanished_task["id"])["undo_token"]
        conn = sqlite3.connect(self.db)
        try:
            conn.execute("DELETE FROM projects WHERE id=?", (vanished_project["id"],))
            conn.commit()
        finally:
            conn.close()
        with self.assertRaises(app.AppError) as caught:
            self.store.restore_deleted_task({"undo_token": vanished_token})
        self.assertEqual(caught.exception.status, 409)
        self.assertNotIn(vanished_task["id"], {item["id"] for item in self.store.get_state()["tasks"]})

    def test_legacy_database_and_json_keep_task_order_compatibility(self):
        legacy_db = self.root / "legacy.sqlite3"
        app.initialize_database(legacy_db)
        project_id = "legacy-project"
        timestamp = "2026-10-01T00:00:00Z"
        with sqlite3.connect(legacy_db) as conn:
            conn.execute("DROP TABLE task_order")
            conn.execute("INSERT INTO projects(id,name,description,color,archived,created_at) VALUES(?,?,?,?,0,?)",
                         (project_id, "旧リスト", "", "#64748b", timestamp))
            conn.execute("""INSERT INTO tasks(id,project_id,title,description,status,priority,due_date,created_at,updated_at,completed_at)
                            VALUES(?,?,?,?,?,?,?,?,?,?)""",
                         ("later", project_id, "期限後", "", "todo", "normal", "2026-10-20", timestamp, timestamp, None))
            conn.execute("""INSERT INTO tasks(id,project_id,title,description,status,priority,due_date,created_at,updated_at,completed_at)
                            VALUES(?,?,?,?,?,?,?,?,?,?)""",
                         ("earlier", project_id, "期限前", "", "todo", "normal", "2026-10-10", timestamp, timestamp, None))
        conn.close()
        legacy_store = app.StoreManager(legacy_db)
        self.assertEqual([task["id"] for task in legacy_store.get_state()["tasks"]], ["earlier", "later"])
        with sqlite3.connect(legacy_db) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM task_order").fetchone()[0], 2)
        conn.close()

        old_json = legacy_store.export_data()
        old_json.pop("ui_settings")
        old_json["tasks"].reverse()
        for task in old_json["tasks"]:
            task.pop("sort_order")
        target_db = self.root / "legacy-json.sqlite3"
        app.initialize_database(target_db)
        restored = app.StoreManager(target_db)
        imported = restored.import_data(old_json)
        self.assertEqual([task["id"] for task in sorted(imported["tasks"], key=lambda item: item["sort_order"])],
                         ["later", "earlier"])
        self.assertEqual(imported["ui_settings"]["collapsed_projects"], [])

    def test_invalid_task_move_preserves_both_classification_orders(self):
        source = self.store.create_project({"name": "元分類"})
        target = self.store.create_project({"name": "移動先"})
        first = self.store.create_task({"project_id": source["id"], "title": "一つ目"})
        second = self.store.create_task({"project_id": source["id"], "title": "二つ目"})
        target_task = self.store.create_task({"project_id": target["id"], "title": "移動先のタスク"})
        before = [(task["id"], task["project_id"], task["sort_order"]) for task in self.store.get_state()["tasks"]]

        with self.assertRaises(app.AppError):
            self.store.move_task(first["id"], {"project_id": target["id"], "before_id": second["id"]})
        with self.assertRaises(app.AppError):
            self.store.move_task(first["id"], {"project_id": target["id"], "before_id": "unknown"})
        self.store.update_project(target["id"], {"archived": True})
        with self.assertRaises(app.AppError):
            self.store.move_task(first["id"], {"project_id": target["id"], "before_id": None})
        after = [(task["id"], task["project_id"], task["sort_order"]) for task in self.store.get_state()["tasks"]]
        self.assertEqual(after, before)
        self.assertEqual(target_task["project_id"], target["id"])

    def test_collapsed_classifications_persist_and_reject_invalid_type(self):
        project = self.store.create_project({"name": "折りたたみ"})
        self.store.update_ui_settings({"collapsed_projects": [project["id"]]})
        reopened = app.StoreManager(self.db)
        self.assertEqual(reopened.get_state()["ui_settings"]["collapsed_projects"], [project["id"]])
        with self.assertRaises(app.AppError):
            reopened.update_ui_settings({"collapsed_projects": project["id"]})
        self.assertEqual(reopened.get_state()["ui_settings"]["collapsed_projects"], [project["id"]])

    def test_project_order_move_persistence_validation_and_json_compatibility(self):
        first = self.store.create_project({"name": "A"})
        second = self.store.create_project({"name": "B"})
        third = self.store.create_project({"name": "C"})
        default_order = [app.UNASSIGNED_ID, first["id"], second["id"], third["id"]]
        self.assertEqual(self.store.get_state()["ui_settings"]["project_order"], default_order)

        reordered = self.store.move_project(app.UNASSIGNED_ID, {"before_id": second["id"]})["project_order"]
        reordered = self.store.move_project(third["id"], {"before_id": first["id"]})["project_order"]
        expected_order = [third["id"], first["id"], app.UNASSIGNED_ID, second["id"]]
        self.assertEqual(reordered, expected_order)
        self.assertEqual(self.store.move_project(third["id"], {"before_id": third["id"]})["project_order"],
                         expected_order)

        fourth = self.store.create_project({"name": "D"})
        expected_order.append(fourth["id"])
        self.store.update_ui_settings({"collapsed_projects": [second["id"]]})
        reopened = app.StoreManager(self.db)
        self.assertEqual(reopened.get_state()["ui_settings"]["project_order"], expected_order)
        self.assertEqual(reopened.get_state()["ui_settings"]["collapsed_projects"], [second["id"]])

        before_invalid_moves = reopened.get_state()["ui_settings"]["project_order"]
        with self.assertRaises(app.AppError):
            reopened.move_project(first["id"], {"before_id": "unknown"})
        with self.assertRaises(app.AppError):
            reopened.move_project("unknown", {"before_id": None})
        reopened.update_project(second["id"], {"archived": True})
        with self.assertRaises(app.AppError):
            reopened.move_project(second["id"], {"before_id": None})
        with self.assertRaises(app.AppError):
            reopened.move_project(first["id"], {"before_id": second["id"]})
        self.assertEqual(reopened.get_state()["ui_settings"]["project_order"], before_invalid_moves)
        reopened.update_project(second["id"], {"archived": False})
        self.assertEqual(reopened.get_state()["ui_settings"]["project_order"], before_invalid_moves)

        exported = reopened.export_data()
        self.assertEqual(exported["ui_settings"]["project_order"], expected_order)
        target_path = self.root / "project-order-import.sqlite3"
        app.initialize_database(target_path)
        imported = app.StoreManager(target_path).import_data(exported)
        self.assertEqual(imported["ui_settings"]["project_order"], expected_order)

        legacy_json = dict(exported)
        legacy_json["ui_settings"] = {"collapsed_projects": []}
        legacy_path = self.root / "project-order-legacy-import.sqlite3"
        app.initialize_database(legacy_path)
        legacy_imported = app.StoreManager(legacy_path).import_data(legacy_json)
        legacy_default = [app.UNASSIGNED_ID, *(project["id"] for project in legacy_json["projects"]
                                               if project["id"] != app.UNASSIGNED_ID)]
        self.assertEqual(legacy_imported["ui_settings"]["project_order"], legacy_default)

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
            created_project = json.loads(response_body)
            first = self.store.create_task({"project_id": created_project["id"], "title": "HTTP一"})
            second = self.store.create_task({"project_id": created_project["id"], "title": "HTTP二"})

            move_body = json.dumps({"project_id": created_project["id"], "before_id": first["id"]})
            connection.request("POST", f"/api/tasks/{second['id']}/move", body=move_body,
                               headers={"Cookie": cookie, "Content-Type": "application/json",
                                        "Origin": f"http://127.0.0.1:{server.server_port}"})
            response = connection.getresponse()
            moved_body = response.read()
            self.assertEqual(response.status, 200, moved_body.decode("utf-8"))
            self.assertEqual(json.loads(moved_body)["sort_order"], 0)

            settings_body = json.dumps({"collapsed_projects": [created_project["id"]]})
            connection.request("POST", "/api/ui-settings", body=settings_body,
                               headers={"Cookie": cookie, "Content-Type": "application/json",
                                        "Origin": f"http://127.0.0.1:{server.server_port}"})
            response = connection.getresponse()
            settings_result = json.loads(response.read())
            self.assertEqual(response.status, 200)
            self.assertEqual(settings_result["ui_settings"]["collapsed_projects"], [created_project["id"]])

            second_project = self.store.create_project({"name": "HTTP並べ替え"})
            project_move_body = json.dumps({"before_id": created_project["id"]})
            connection.request("POST", f"/api/projects/{second_project['id']}/move", body=project_move_body,
                               headers={"Cookie": cookie, "Content-Type": "application/json",
                                        "Origin": f"http://127.0.0.1:{server.server_port}"})
            response = connection.getresponse()
            project_move_result = json.loads(response.read())
            self.assertEqual(response.status, 200)
            self.assertEqual(project_move_result["project_order"][0], app.UNASSIGNED_ID)
            self.assertEqual(project_move_result["project_order"][1], second_project["id"])

            connection.request("DELETE", f"/api/tasks/{second['id']}", headers={
                "Cookie": cookie, "Origin": f"http://127.0.0.1:{server.server_port}",
            })
            response = connection.getresponse()
            deleted_body = response.read()
            self.assertEqual(response.status, 200, deleted_body.decode("utf-8"))
            deleted_task = json.loads(deleted_body)
            self.assertEqual(deleted_task["task_id"], second["id"])
            connection.request("POST", "/api/tasks/restore-deleted",
                               body=json.dumps({"undo_token": deleted_task["undo_token"]}),
                               headers={"Cookie": cookie, "Content-Type": "application/json",
                                        "Origin": f"http://127.0.0.1:{server.server_port}"})
            response = connection.getresponse()
            restored_body = response.read()
            self.assertEqual(response.status, 200, restored_body.decode("utf-8"))
            self.assertEqual(json.loads(restored_body)["id"], second["id"])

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

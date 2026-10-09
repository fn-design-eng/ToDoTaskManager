"""詳細画面からのタスク削除、Undo、再起動後の状態を短く確認します。"""
import argparse
import json
import os
from pathlib import Path
import socket
import sys
import tempfile

from PySide6.QtCore import QCoreApplication

from check_detail_window import (
    assert_panel_on_screen,
    wait_detail_closed,
    wait_for_detail,
    wait_for_fit,
    window_size,
)
from check_notebook_ui import launch, stop, task_selector

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import app as backend


def page_origin(browser):
    origin = browser.js("location.origin")
    assert origin.startswith("http://127.0.0.1:"), origin
    return origin


def related_state_expression(task_id, project_id):
    task_id_json = json.dumps(task_id)
    project_id_json = json.dumps(project_id)
    return (
        "(async()=>{const state=await(await fetch('/api/state')).json();"
        f"const task=state.tasks.find(item=>item.id==={task_id_json});"
        "const byId=key=>state[key].filter(item=>item.task_id===" + task_id_json + ")"
        ".sort((a,b)=>a.id.localeCompare(b.id));"
        "const order=state.tasks.filter(item=>item.project_id===" + project_id_json + ")"
        ".sort((a,b)=>(a.sort_order??0)-(b.sort_order??0)||a.id.localeCompare(b.id)).map(item=>item.id);"
        "return {task:task||null,comments:byId('comments'),links:byId('links'),events:byId('events'),order};})()"
    )


def expected_related_state(state, task_id, project_id):
    task = next(item for item in state["tasks"] if item["id"] == task_id)
    by_id = lambda key: sorted((item for item in state[key] if item.get("task_id") == task_id),
                               key=lambda item: item["id"])
    order = [item["id"] for item in sorted(
        (item for item in state["tasks"] if item["project_id"] == project_id),
        key=lambda item: (item.get("sort_order", 0), item["id"]))]
    return {"task": task, "comments": by_id("comments"), "links": by_id("links"),
            "events": by_id("events"), "order": order}


def install_delete_capture(browser, task_id):
    path = "/api/tasks/" + task_id
    browser.js(
        "(()=>{const original=window.fetch.bind(window);window.__deleteApiResult=null;"
        "window.fetch=async(...args)=>{const input=args[0],init=args[1]||{};"
        "const method=(init.method||(input instanceof Request?input.method:'GET')).toUpperCase();"
        "const url=new URL(typeof input==='string'?input:input.url,location.href).pathname;"
        "const response=await original(...args);"
        f"if(method==='DELETE'&&url==={json.dumps(path)}){{window.__deleteApiResult={{status:response.status,body:await response.clone().json()}};"
        "await new Promise(resolve=>setTimeout(resolve,500));}return response;};return true;})()"
    )


def install_restore_capture(browser):
    browser.js(
        "(()=>{const original=window.fetch.bind(window);window.__restoreApiResult=null;"
        "window.fetch=async(...args)=>{const input=args[0],init=args[1]||{};"
        "const url=new URL(typeof input==='string'?input:input.url,location.href).pathname;"
        "const response=await original(...args);"
        "if(url==='/api/tasks/restore-deleted')window.__restoreApiResult={status:response.status,"
        "request:JSON.parse(init.body||'{}'),body:await response.clone().json()};"
        "return response;};return true;})()"
    )


def delete_button_state(browser):
    return browser.js("""(()=>{
      const button=document.querySelector('#detail-panel [data-action="delete-task"]');
      if(!button)return null;
      const rect=button.getBoundingClientRect();
      const actions=[...document.querySelectorAll('#detail-panel button[data-action]')];
      return {visible:!!(rect.width&&rect.height&&getComputedStyle(button).visibility!=='hidden'),
        onScreen:rect.top>=-2&&rect.bottom<=innerHeight+2,
        lastAction:actions.at(-1)===button,rect:{top:rect.top,bottom:rect.bottom},
        text:button.textContent.trim()};
    })()""")


def save_failure(main_browser, detail_browser, screenshot_dir, error):
    screenshot_dir.mkdir(parents=True, exist_ok=True)
    report = {"error": repr(error)}
    for label, browser in (("main", main_browser), ("detail", detail_browser)):
        if browser is not None:
            try:
                browser.capture(screenshot_dir / f"failure-{label}.png")
                report[f"{label}_url"] = browser.js("location.href")
            except Exception as diagnostic_error:
                report[f"{label}_diagnostic_error"] = repr(diagnostic_error)
    (screenshot_dir / "failure-diagnostic.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print("UI_FAILURE_DIAGNOSTIC:")
    print(json.dumps(report, ensure_ascii=False, indent=2))


def main():
    parser = argparse.ArgumentParser(description="タスク削除とUndoをQt WebEngineで確認します。")
    parser.add_argument("--exe", type=Path, help="確認するパッケージ済みEXE。省略時は現在のPythonで起動")
    parser.add_argument("--screenshots", type=Path, default=ROOT / "tmp" / "ui-0.2.4")
    args = parser.parse_args()

    qt = QCoreApplication([])
    with tempfile.TemporaryDirectory(prefix="ttm-delete-task-") as temporary:
        temporary_path = Path(temporary)
        database = temporary_path / "delete-task-test.sqlite3"
        local_file = temporary_path / "関連ファイル.txt"
        local_file.write_text("削除スモーク用。タスク削除後も残す。", encoding="utf-8")

        backend.initialize_database(database)
        store = backend.StoreManager(database)
        project = store.create_project({"name": "削除とUndoの確認", "description": "UIスモーク用"})
        deleted_task = store.create_task({
            "project_id": project["id"], "title": "削除して取り消すタスク",
            "description": "関連データの復元を確認する", "status": "todo", "priority": "normal",
        })
        remaining_task = store.create_task({
            "project_id": project["id"], "title": "削除後も残すタスク",
            "description": "", "status": "todo", "priority": "normal",
        })
        store.create_comment({"task_id": deleted_task["id"], "body": "Undoで戻すコメント"})
        store.create_link({"task_id": deleted_task["id"], "label": "ローカル資料",
                           "target": str(local_file), "kind": "file"})
        store.update_task(deleted_task["id"], {"status": "doing"})
        store.update_task(deleted_task["id"], {"status": "todo"})
        initial_state = store.get_state()
        expected = expected_related_state(initial_state, deleted_task["id"], project["id"])
        assert len(expected["comments"]) == 1 and len(expected["links"]) == 1
        assert len(expected["events"]) >= 3, expected["events"]
        assert expected["order"] == [deleted_task["id"], remaining_task["id"]], expected["order"]

        with socket.socket() as reservation:
            reservation.bind(("127.0.0.1", 0))
            debug_port = reservation.getsockname()[1]
        env = dict(os.environ, QT_QPA_PLATFORM="offscreen",
                   QTWEBENGINE_CHROMIUM_FLAGS="--disable-gpu",
                   QTWEBENGINE_REMOTE_DEBUGGING=f"127.0.0.1:{debug_port}")
        command = [str(args.exe.resolve())] if args.exe else [sys.executable, str(ROOT / "app.py")]
        process, main_browser = launch(command, database, debug_port, env)
        detail_browser = None
        try:
            main_browser.until("typeof initialWindowFitted!=='undefined' && initialWindowFitted===true",
                               "Main window should finish its initial fit before measuring its size")
            main_size = window_size(main_browser)
            origin = page_origin(main_browser)
            task_id, survivor_id = deleted_task["id"], remaining_task["id"]
            main_browser.click(f'{task_selector(task_id)} [data-action="toggle-detail"]')
            detail_browser = wait_for_detail(debug_port, task_id, origin)
            state = wait_for_fit(detail_browser, task_id)
            assert_panel_on_screen(state)
            assert window_size(main_browser) == main_size, "Opening details should not resize the main window"

            delete_selector = '#detail-panel [data-action="delete-task"]'
            detail_browser.until(f"!!document.querySelector({json.dumps(delete_selector)})",
                                 "Delete action should be available in task details")
            button_state = delete_button_state(detail_browser)
            assert button_state and button_state["visible"] and button_state["onScreen"] and button_state["lastAction"], button_state
            detail_browser.js("nativeTheme='light';applyTheme('light')")
            detail_browser.capture(args.screenshots / "light.png")
            detail_browser.js("nativeTheme='dark';applyTheme('dark')")
            detail_browser.capture(args.screenshots / "dark.png")
            detail_browser.js("nativeTheme='light';applyTheme('light')")

            # 空の未保存タイトルがあっても削除処理が保存バリデーションで止まらないことを確認する。
            title_selector = '#detail-form textarea[name="title"]'
            detail_browser.click(title_selector)
            detail_browser.key("a", 65, 2)
            detail_browser.key("Backspace", 8)
            assert detail_browser.js(f"document.querySelector({json.dumps(title_selector)})?.value") == ""
            button_state = delete_button_state(detail_browser)
            assert button_state and button_state["onScreen"], button_state
            install_delete_capture(detail_browser, task_id)
            detail_browser.click(delete_selector)
            detail_browser.until("!!window.__deleteApiResult", "Delete API response should be captured")
            delete_result = detail_browser.js("window.__deleteApiResult")
            assert delete_result["status"] == 200 and delete_result["body"]["task_id"] == task_id, delete_result
            assert delete_result["body"]["title"] == deleted_task["title"]
            assert delete_result["body"]["undo_token"], delete_result
            wait_detail_closed(debug_port, task_id)
            detail_browser.socket.close()
            detail_browser = None

            main_browser.until(
                "document.body.innerText.includes('削除しました') && !!document.querySelector('.toast-action') && "
                "document.querySelector('.toast-action').textContent.trim()==='取り消す'",
                "Deletion toast and its Undo action should appear")
            main_browser.until(f"!document.querySelector({json.dumps(task_selector(task_id))})",
                               "Deleted task should disappear from the main list")
            main_browser.until(
                f"(async()=>{{const s=await(await fetch('/api/state')).json();return !s.tasks.some(t=>t.id==={json.dumps(task_id)})&&s.tasks.some(t=>t.id==={json.dumps(survivor_id)});}})()",
                "Only the selected task should be removed")
            assert window_size(main_browser) == main_size, "Deleting details should preserve the main window size"
            assert local_file.is_file(), "Deleting a task must leave its local link target untouched"

            install_restore_capture(main_browser)
            main_browser.click(".toast-action")
            main_browser.until("!!window.__restoreApiResult", "Restore API response should be captured")
            restore_result = main_browser.js("window.__restoreApiResult")
            assert restore_result["status"] == 200, restore_result
            assert restore_result["request"].get("undo_token") == delete_result["body"]["undo_token"], restore_result
            assert restore_result["body"].get("id") == task_id, restore_result
            main_browser.until(f"!!document.querySelector({json.dumps(task_selector(task_id))})",
                               "Undo should restore the task to the main list")
            main_browser.until(
                "(async()=>{const s=await(await fetch('/api/state')).json();"
                f"return s.tasks.some(t=>t.id==={json.dumps(task_id)});}})()",
                "Restored task should be present in API state")
            restored = main_browser.js(related_state_expression(task_id, project["id"]))
            assert restored == expected, {"expected": expected, "restored": restored}
            assert window_size(main_browser) == main_size, "Undo should preserve the main window size"
            assert local_file.is_file(), "Undo should not alter the local link target"

            main_browser.click(f'{task_selector(task_id)} [data-action="toggle-detail"]')
            detail_browser = wait_for_detail(debug_port, task_id, origin)
            wait_for_fit(detail_browser, task_id)
            install_delete_capture(detail_browser, task_id)
            detail_browser.click(delete_selector)
            detail_browser.until("!!window.__deleteApiResult", "Second Delete API response should be captured")
            second_delete = detail_browser.js("window.__deleteApiResult")
            assert second_delete["status"] == 200 and second_delete["body"]["task_id"] == task_id, second_delete
            wait_detail_closed(debug_port, task_id)
            detail_browser.socket.close()
            detail_browser = None
            main_browser.until(f"!document.querySelector({json.dumps(task_selector(task_id))})",
                               "Second deletion should remove the task")
            assert window_size(main_browser) == main_size, "Deleting again should preserve the main window size"
            assert local_file.is_file(), "Deleting again must leave the linked file untouched"

            stop(process, main_browser)
            process, main_browser = launch(command, database, debug_port, env)
            main_browser.until("typeof initialWindowFitted!=='undefined' && initialWindowFitted===true",
                               "Main window should finish fitting after restart")
            main_browser.until(
                f"(async()=>{{const s=await(await fetch('/api/state')).json();return !s.tasks.some(t=>t.id==={json.dumps(task_id)})&&s.tasks.some(t=>t.id==={json.dumps(survivor_id)});}})()",
                "Second deletion should persist across restart while the other task remains")
            # 起動時のサイズは残ったタスク件数に合わせて再計算される。
            assert local_file.is_file(), "Task deletion must never remove a linked local file"
            print("UI_PASS: delete API, detail close, toast Undo with comments/links/events/order restored, repeated delete persistence, main size, local file retention, light/dark captures")
        except Exception as error:
            save_failure(main_browser, detail_browser, args.screenshots, error)
            raise
        finally:
            if detail_browser is not None:
                detail_browser.socket.close()
            stop(process, main_browser)


if __name__ == "__main__":
    main()

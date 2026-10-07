"""分類ノート画面の主要操作をQt WebEngine上で短く確認します。"""
import argparse
import base64
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

from PySide6.QtCore import QCoreApplication, QEventLoop, QTimer, QUrl
from PySide6.QtWebSockets import QWebSocket

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import app as backend


def pause(ms=80):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


class Browser:
    """check_ui.pyと同じQt WebEngine DevTools接続を使います。"""

    def __init__(self, url):
        self.socket = QWebSocket()
        self.messages = {}
        self.sequence = 0
        self.last_drag = None
        self.socket.textMessageReceived.connect(self.receive)
        ready = []
        self.socket.connected.connect(lambda: ready.append(True))
        self.socket.open(QUrl(url))
        end = time.monotonic() + 5
        while not ready and time.monotonic() < end:
            pause()
        assert ready, "DevTools connection failed"

    def receive(self, raw):
        message = json.loads(raw)
        if "id" in message:
            self.messages[message["id"]] = message

    def call(self, method, **params):
        self.sequence += 1
        number = self.sequence
        self.socket.sendTextMessage(json.dumps({"id": number, "method": method, "params": params}))
        end = time.monotonic() + 8
        while number not in self.messages and time.monotonic() < end:
            pause(10)
        assert number in self.messages, f"DevTools command timed out: {method}"
        message = self.messages.pop(number)
        assert "error" not in message, message
        return message.get("result", {})

    def js(self, expression):
        result = self.call("Runtime.evaluate", expression=expression, returnByValue=True, awaitPromise=True)
        assert "exceptionDetails" not in result, result
        return result.get("result", {}).get("value")

    def until(self, expression, message=None):
        end = time.monotonic() + 10
        while time.monotonic() < end:
            if self.js(expression):
                return
            pause()
        raise AssertionError(message or expression)

    def click(self, selector):
        point = self.js(
            "(()=>{const e=document.querySelector(%s);if(!e)throw new Error('Missing '+%s);"
            "e.scrollIntoView({block:'nearest'});const r=e.getBoundingClientRect();"
            "return {x:r.x+r.width/2,y:r.y+r.height/2};})()"
            % (json.dumps(selector), json.dumps(selector))
        )
        self.call("Input.dispatchMouseEvent", type="mousePressed", button="left", clickCount=1, **point)
        self.call("Input.dispatchMouseEvent", type="mouseReleased", button="left", clickCount=1, **point)
        pause()

    def key(self, key, code, modifiers=0):
        self.call("Input.dispatchKeyEvent", type="keyDown", key=key, windowsVirtualKeyCode=code,
                  nativeVirtualKeyCode=code, modifiers=modifiers, text="\r" if key == "Enter" else "")
        self.call("Input.dispatchKeyEvent", type="keyUp", key=key, windowsVirtualKeyCode=code,
                  nativeVirtualKeyCode=code, modifiers=modifiers)
        pause(40)

    def type(self, selector, text):
        self.click(selector)
        self.key("a", 65, 2)
        self.call("Input.insertText", text=text)

    def drag(self, source_selector, target_selector, *, before=False):
        """HTML5 dragを使わず、CDPの実ポインター移動でドラッグします。"""
        points = self.js(
            "(()=>{const s=document.querySelector(%s),t=document.querySelector(%s);"
            "if(!s||!t)throw new Error('Missing drag target');s.scrollIntoView({block:'nearest'});"
            "const a=s.getBoundingClientRect(),b=t.getBoundingClientRect(),m=document.querySelector('#main').getBoundingClientRect();"
            "const sx=a.x+a.width/2,sy=a.y+a.height/2,tx=b.x+b.width*(%s),ty=b.y+(%s);"
            "const describe=e=>e&&{tag:e.tagName,className:String(e.className||''),taskId:e.closest('.task-row')?.dataset.taskId,"
            "dragTask:e.closest('[data-drag-task]')?.dataset.dragTask,projectId:e.closest('.project-group')?.dataset.projectId};"
            "const inMain=(x,y)=>x>=m.left&&x<=m.right&&y>=m.top&&y<=m.bottom;"
            "return {sx,sy,tx,ty,sourceRect:{x:a.x,y:a.y,width:a.width,height:a.height},"
            "targetRect:{x:b.x,y:b.y,width:b.width,height:b.height},mainRect:{x:m.x,y:m.y,width:m.width,height:m.height},"
            "sourceInMain:inMain(sx,sy),targetInMain:inMain(tx,ty),sourceHit:describe(document.elementFromPoint(sx,sy)),"
            "targetHit:describe(document.elementFromPoint(tx,ty))};})()"
            % (json.dumps(source_selector), json.dumps(target_selector),
               "0.65" if not before else "0.45", "Math.min(4,b.height/2)" if before else "b.height/2")
        )
        self.last_drag = {"source_selector": source_selector, "target_selector": target_selector,
                          "points": points, "events": [], "pointer_trace": []}
        self.js("(()=>{const types=['pointerdown','pointermove','pointerup','pointercancel'];"
                 "if(window.__notebookSmokePointerListener)for(const type of types)document.removeEventListener(type,window.__notebookSmokePointerListener,true);"
                 "window.__notebookSmokePointerTrace=[];window.__notebookSmokePointerListener=e=>{"
                 "const target=e.target;window.__notebookSmokePointerTrace.push({type:e.type,pointerId:e.pointerId,"
                 "button:e.button,buttons:e.buttons,x:e.clientX,y:e.clientY,taskId:target.closest('.task-row')?.dataset.taskId,"
                 "dragTask:target.closest('[data-drag-task]')?.dataset.dragTask,projectId:target.closest('.project-group')?.dataset.projectId});};"
                 "for(const type of types)document.addEventListener(type,window.__notebookSmokePointerListener,true);})()")
        assert points["sourceInMain"] and points["targetInMain"], (
            "Drag source/target must remain in the visible main area after scrolling: "
            f"source={points['sourceInMain']}, target={points['targetInMain']}"
        )
        self.last_drag["events"].append({"type": "mousePressed", "x": points["sx"], "y": points["sy"],
                                         "button": "left", "buttons": 1})
        self.call("Input.dispatchMouseEvent", type="mousePressed", x=points["sx"], y=points["sy"],
                  button="left", buttons=1, clickCount=1)
        distance = max(abs(points["tx"] - points["sx"]), abs(points["ty"] - points["sy"]))
        steps = max(8, min(24, int(distance / 28)))
        for step in range(1, steps + 1):
            ratio = step / steps
            point = {"x": points["sx"] + (points["tx"] - points["sx"]) * ratio,
                     "y": points["sy"] + (points["ty"] - points["sy"]) * ratio}
            self.last_drag["events"].append({"type": "mouseMoved", **point,
                                             "button": "left", "buttons": 1})
            self.call("Input.dispatchMouseEvent", type="mouseMoved",
                      **point, button="left", buttons=1)
            pause(12)
        self.last_drag["release_hit"] = self.js(
            "(()=>{const e=document.elementFromPoint(%s,%s);return e&&{tag:e.tagName,className:String(e.className||''),"
            "taskId:e.closest('.task-row')?.dataset.taskId,dragTask:e.closest('[data-drag-task]')?.dataset.dragTask,"
            "projectId:e.closest('.project-group')?.dataset.projectId};})()"
            % (points["tx"], points["ty"])
        )
        self.last_drag["pointer_trace"] = self.js("window.__notebookSmokePointerTrace||[]") or []
        self.last_drag["events"].append({"type": "mouseReleased", "x": points["tx"], "y": points["ty"],
                                         "button": "left", "buttons": 0})
        self.call("Input.dispatchMouseEvent", type="mouseReleased", x=points["tx"], y=points["ty"],
                  button="left", buttons=0, clickCount=1)
        pause(150)
        self.last_drag["pointer_trace"] = self.js("window.__notebookSmokePointerTrace||[]") or []

    def api_state(self):
        return self.js("(async()=>await (await fetch('/api/state')).json())()")

    def capture(self, path):
        pause(250)
        result = self.call("Page.captureScreenshot", format="png", captureBeyondViewport=False)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(base64.b64decode(result["data"]))


def task_selector(task_id):
    return f'.task-row[data-task-id={json.dumps(task_id)}]'


def project_selector(project_id):
    return f'.project-group[data-project-id={json.dumps(project_id)}]'


def state_expression(task_id, predicate):
    return ("(async()=>{const state=await (await fetch('/api/state')).json();"
            f"const task=state.tasks.find(item=>item.id==={json.dumps(task_id)});"
            f"return Boolean(task&&({predicate}));}})()")


def first_task_expression(project_id, task_id):
    return ("(async()=>{const state=await (await fetch('/api/state')).json();"
            f"const tasks=state.tasks.filter(item=>item.project_id==={json.dumps(project_id)}&&item.status!=='done');"
            "tasks.sort((a,b)=>(a.sort_order??0)-(b.sort_order??0)||a.created_at.localeCompare(b.created_at)||a.id.localeCompare(b.id));"
            f"return tasks[0]?.id==={json.dumps(task_id)};}})()")


def launch(command, database, port, env):
    process = subprocess.Popen(command + ["--db", str(database)], cwd=ROOT, env=env,
                               creationflags=subprocess.CREATE_NO_WINDOW,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        targets = []
        end = time.monotonic() + 25
        while not targets and time.monotonic() < end:
            assert process.poll() is None, "App exited during startup"
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/json", timeout=.3) as response:
                    targets = [target for target in json.load(response) if target.get("type") == "page"]
            except OSError:
                pause(100)
        assert targets, "DevTools page did not start"
        browser = Browser(targets[0]["webSocketDebuggerUrl"])
        browser.until("typeof native !== 'undefined' && !!native && !!document.querySelector('#primary-nav') && "
                      "!!document.querySelector('.project-group') && Array.isArray(data.tasks) && data.tasks.length>0 && "
                      "typeof moveTask==='function' && getComputedStyle(document.querySelector('.drag-handle')).touchAction==='none'",
                      "Notebook UI did not load")
        return process, browser
    except Exception:
        stop(process, None)
        raise


def stop(process, browser):
    if browser:
        browser.socket.close()
    if process and process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def save_failure_diagnostic(browser, error, screenshot_dir):
    screenshot = screenshot_dir / "failure.png"
    report_path = screenshot_dir / "failure-diagnostic.json"
    report = {"error": repr(error), "last_drag": browser.last_drag, "screenshot": str(screenshot.resolve())}
    try:
        report["api_state"] = browser.api_state()
    except Exception as diagnostic_error:
        report["api_state_error"] = repr(diagnostic_error)
    try:
        trace = browser.js("window.__notebookSmokePointerTrace||[]") or []
        report["pointer_trace"] = trace
        if browser.last_drag is not None:
            browser.last_drag["pointer_trace"] = trace
            report["last_drag"] = browser.last_drag
    except Exception as diagnostic_error:
        report["pointer_trace_error"] = repr(diagnostic_error)
    try:
        browser.capture(screenshot)
    except Exception as diagnostic_error:
        report["screenshot_error"] = repr(diagnostic_error)
    screenshot_dir.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print("UI_FAILURE_DIAGNOSTIC:")
    print(json.dumps(report, ensure_ascii=False, indent=2))


def main():
    parser = argparse.ArgumentParser(description="分類ノート画面の主要操作をQt WebEngineで確認します。")
    parser.add_argument("--exe", type=Path, help="確認するパッケージ済みEXE。省略時は現在のPythonで起動")
    parser.add_argument("--screenshots", type=Path, default=ROOT / "tmp" / "ui-0.2.0")
    args = parser.parse_args()

    qt = QCoreApplication([])
    with tempfile.TemporaryDirectory(prefix="ttm-notebook-ui-") as temporary:
        database = Path(temporary) / "notebook-test.sqlite3"
        backend.initialize_database(database)
        store = backend.StoreManager(database)
        empty_project = store.create_project({"name": "空分類の確認", "description": "UIスモーク用"})
        # 作成日時の秒精度や名前順に左右されず、空分類を画面上部に置く。
        with store.session(write=True) as connection:
            connection.execute("UPDATE projects SET created_at='2000-01-01T00:00:00Z' WHERE id=?",
                               (empty_project["id"],))
        store.seed_demo()
        initial = store.get_state()
        project_ids = [project["id"] for project in initial["projects"]]
        tasks_by_project = {}
        for task in initial["tasks"]:
            if task["status"] != "done":
                tasks_by_project.setdefault(task["project_id"], []).append(task)
        for project_tasks in tasks_by_project.values():
            project_tasks.sort(key=lambda task: task["sort_order"])
        source_project = next(pid for pid in project_ids if len(tasks_by_project.get(pid, [])) >= 2)
        original_task_ids = [task["id"] for task in tasks_by_project[source_project]]
        empty_project_id = empty_project["id"]
        assert not tasks_by_project.get(empty_project_id), "Expected an empty project"

        with socket.socket() as reservation:
            reservation.bind(("127.0.0.1", 0))
            port = reservation.getsockname()[1]
        env = dict(os.environ, QT_QPA_PLATFORM="offscreen", QTWEBENGINE_CHROMIUM_FLAGS="--disable-gpu",
                   QTWEBENGINE_REMOTE_DEBUGGING=f"127.0.0.1:{port}")
        command = [str(args.exe.resolve())] if args.exe else [sys.executable, str(ROOT / "app.py")]
        process, browser = launch(command, database, port, env)
        try:
            expected_ids = json.dumps(project_ids, ensure_ascii=False)
            browser.until(
                f"(()=>{{const ids={expected_ids};const groups=[...document.querySelectorAll('.project-group[data-project-id]')];"
                "return ids.every(id=>groups.some(group=>group.dataset.projectId===id));})()",
                "Every project group should be present in the all view")

            source_group = project_selector(source_project)
            add_input = f'{source_group} form.quick-task-add[data-project-id={json.dumps(source_project)}] input[name="title"]'
            browser.type(add_input, "UIスモーク追加")
            before_count = len(original_task_ids)
            browser.key("Enter", 13)
            browser.until(
                f"document.querySelectorAll({json.dumps(source_group + ' .task-row')}).length==={before_count + 1}",
                "Enter should append a task to its project")
            new_id = browser.js(
                "(async()=>{const state=await (await fetch('/api/state')).json();"
                "return state.tasks.find(task=>task.title==='UIスモーク追加')?.id;})()"
            )
            assert new_id, "The added task has no inline title control"

            inline = f'input.task-inline-title[data-inline-title={json.dumps(new_id)}]'
            browser.until(f"!!document.querySelector({json.dumps(inline)})", "Inline title input did not render")
            browser.type(inline, "UIスモーク編集")
            browser.key("Tab", 9)
            browser.until(state_expression(new_id, "task.title==='UIスモーク編集'"),
                          "Inline title should save when focus leaves the input")

            details = f'{task_selector(new_id)} [data-action="toggle-detail"]'
            browser.click(details)
            browser.type('#detail-form [name="description"]', 'メモの保存確認')
            browser.click('#detail-form button[type="submit"]')
            browser.until(state_expression(new_id, "task.description==='メモの保存確認'"))
            browser.click(details)

            first_row = f'{source_group} .task-row'
            browser.drag(f'{task_selector(new_id)} .drag-handle', first_row, before=True)
            browser.until(first_task_expression(source_project, new_id),
                          "Pointer drag should save the task at the top of its project order")
            browser.until(
                f"document.querySelector({json.dumps(source_group + ' .task-list > .task-item > .task-row')})?.dataset.taskId==={json.dumps(new_id)}",
                "Pointer drag should reorder a task within its project")

            empty_header = f'{project_selector(empty_project_id)} .group-header'
            browser.drag(f'{task_selector(new_id)} .drag-handle', empty_header)
            browser.until(state_expression(new_id, f"task.project_id==={json.dumps(empty_project_id)}"),
                          "Pointer drag should move a task into an empty project")
            toggle = f'{project_selector(empty_project_id)} button[data-action="toggle-group"][data-id={json.dumps(empty_project_id)}]'
            browser.click(toggle)
            browser.until(f"document.querySelector({json.dumps(project_selector(empty_project_id) + ' .group-body')}).hidden",
                          "Project group should collapse")

            moved_task_id = original_task_ids[0]
            browser.drag(f'{task_selector(moved_task_id)} .drag-handle', toggle)
            browser.until(state_expression(moved_task_id, f"task.project_id==={json.dumps(empty_project_id)}"),
                          "Pointer drag should move a task into a collapsed project")
            browser.until(f"document.querySelector({json.dumps(project_selector(empty_project_id) + ' .group-body')}).hidden",
                          "Dropping into a collapsed group should leave it collapsed")

            browser.js("nativeTheme='light';applyTheme('light')")
            browser.capture(args.screenshots / "light.png")
            browser.js("nativeTheme='dark';applyTheme('dark')")
            browser.capture(args.screenshots / "dark.png")

            stop(process, browser)
            process, browser = launch(command, database, port, env)
            browser.until(
                f"document.querySelector({json.dumps(project_selector(empty_project_id) + ' .group-body')}).hidden",
                "Collapsed project state should restore after application restart")
            browser.until(state_expression(new_id, f"task.project_id==={json.dumps(empty_project_id)}"),
                          "The task in the empty project should remain after restart")
            browser.until(state_expression(moved_task_id, f"task.project_id==={json.dumps(empty_project_id)}"),
                          "The task moved into the collapsed project should remain after restart")
            assert browser.js(f"projectTasks({json.dumps(empty_project_id)}).map(t=>t.id)") == [new_id, moved_task_id], "Saved order should restore"

            complete_id = original_task_ids[1]
            browser.click(f'{task_selector(complete_id)} button[data-action="complete"][data-id={json.dumps(complete_id)}]')
            browser.until(f"!document.querySelector({json.dumps(task_selector(complete_id))})",
                          "Completed task should leave the active list")
            browser.click('#primary-nav [data-view="history"]')
            history_row = f'.history-row[data-task-id={json.dumps(complete_id)}]'
            browser.until(f"!!document.querySelector({json.dumps(history_row)})",
                          "Completed task should appear in history")
            browser.click(f'{history_row} button[data-action="restore"][data-id={json.dumps(complete_id)}]')
            browser.until(f"!document.querySelector({json.dumps(history_row)})",
                          "Restored task should leave history")
            browser.click('#primary-nav [data-view="all"]')
            browser.until(f"!!document.querySelector({json.dumps(task_selector(complete_id))})",
                          "Restored task should return to the active list")
            print("UI_PASS: inline add/edit, pointer reorder and project moves, collapse restart, completion/history/restore, light/dark captures")
        except Exception as error:
            save_failure_diagnostic(browser, error, args.screenshots)
            raise
        finally:
            stop(process, browser)


if __name__ == "__main__":
    main()

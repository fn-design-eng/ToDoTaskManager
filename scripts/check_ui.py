"""Qt WebEngineの実クリック・キー入力による編集回帰確認。利用者データは使用しない。"""
import argparse
import base64
from contextlib import closing
import json
import os
from pathlib import Path
import socket
import sqlite3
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
    def __init__(self, url):
        self.socket = QWebSocket()
        self.messages = {}
        self.sequence = 0
        self.socket.textMessageReceived.connect(self.receive)
        ready = []
        self.socket.connected.connect(lambda: ready.append(True))
        self.socket.open(QUrl(url))
        end = time.monotonic() + 5
        while not ready and time.monotonic() < end:
            pause()
        assert ready, "DevTools connection failed"

    def receive(self, raw):
        msg = json.loads(raw)
        if "id" in msg:
            self.messages[msg["id"]] = msg

    def call(self, method, **params):
        self.sequence += 1
        number = self.sequence
        self.socket.sendTextMessage(json.dumps({"id": number, "method": method, "params": params}))
        end = time.monotonic() + 8
        while number not in self.messages and time.monotonic() < end:
            pause(10)
        msg = self.messages.pop(number)
        assert "error" not in msg, msg
        return msg.get("result", {})

    def js(self, expression):
        result = self.call("Runtime.evaluate", expression=expression, returnByValue=True, awaitPromise=True)
        assert "exceptionDetails" not in result, result
        return result.get("result", {}).get("value")

    def until(self, expression):
        end = time.monotonic() + 8
        while time.monotonic() < end:
            if self.js(expression):
                return
            pause()
        raise AssertionError(expression)

    def click(self, selector, *, right=False):
        point = self.js("""(()=>{let e=document.querySelector(%s);if(e.matches('select'))e=document.querySelector('[data-select-for="'+e.id+'"]');e.scrollIntoView({block:'nearest'});
            const r=e.getBoundingClientRect();return {x:r.x+(%s?r.width-12:r.width/2),y:r.y+r.height/2};})()"""
                        % (json.dumps(selector), "true" if right else "false"))
        self.call("Input.dispatchMouseEvent", type="mousePressed", button="left", clickCount=1, **point)
        self.call("Input.dispatchMouseEvent", type="mouseReleased", button="left", clickCount=1, **point)
        pause()

    def key(self, key, code, modifiers=0):
        self.call("Input.dispatchKeyEvent", type="keyDown", key=key, windowsVirtualKeyCode=code,
                  nativeVirtualKeyCode=code, modifiers=modifiers, text="\r" if key == "Enter" else "")
        self.call("Input.dispatchKeyEvent", type="keyUp", key=key, windowsVirtualKeyCode=code,
                  nativeVirtualKeyCode=code, modifiers=modifiers)
        pause(30)

    def type(self, selector, text):
        self.click(selector)
        self.key("a", 65, 2)
        self.call("Input.insertText", text=text)

    def capture(self, path):
        pause(350)  # 配色の150msトランジション後に撮影する。
        result = self.call("Page.captureScreenshot", format="png", captureBeyondViewport=False)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(base64.b64decode(result["data"]))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path)
    parser.add_argument("--repro", action="store_true")
    parser.add_argument("--screenshots", type=Path, default=ROOT / "tmp" / "ui-0.1.2")
    args = parser.parse_args()
    qt = QCoreApplication([])
    with tempfile.TemporaryDirectory(prefix="ttm-ui-") as temporary:
        database = Path(temporary) / "test.sqlite3"
        backend.initialize_database(database)
        store = backend.StoreManager(database)
        store.seed_demo()
        with socket.socket() as reservation:
            reservation.bind(("127.0.0.1", 0))
            port = reservation.getsockname()[1]
        env = dict(os.environ, QT_QPA_PLATFORM="offscreen", QTWEBENGINE_CHROMIUM_FLAGS="--disable-gpu",
                   QTWEBENGINE_REMOTE_DEBUGGING=f"127.0.0.1:{port}")
        command = [str(args.exe.resolve())] if args.exe else [sys.executable, str(ROOT / "app.py")]
        process = subprocess.Popen(command + ["--db", str(database)], cwd=ROOT, env=env,
                                   creationflags=subprocess.CREATE_NO_WINDOW,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        browser = None
        try:
            targets = []
            end = time.monotonic() + 20
            while not targets and time.monotonic() < end:
                assert process.poll() is None, "App exited"
                try:
                    with urllib.request.urlopen(f"http://127.0.0.1:{port}/json", timeout=.3) as response:
                        targets = [t for t in json.load(response) if t.get("type") == "page"]
                except OSError:
                    pause(100)
            browser = Browser(targets[0]["webSocketDebuggerUrl"])
            browser.until("typeof native !== 'undefined' && !!native && !!document.querySelector('.task-row')")
            browser.click(".task-row")
            task_id = browser.js("ui.selected")
            browser.js("window.originalForm=document.querySelector('#detail-form')")
            browser.click(".detail-title")
            retained = browser.js("window.originalForm===document.querySelector('#detail-form')")
            focused = browser.js("document.activeElement.matches('.detail-title')")
            if args.repro:
                print(json.dumps({"formRetainedAfterClick": retained, "titleFocused": focused}))
                assert not retained and not focused, "Expected v0.1.0 click regression"
                return
            assert retained and focused, "Click destroyed the edit form"
            browser.type(".detail-title", "確認事項を更新")
            browser.type('#detail-form [name="description"]', "編集したメモ")
            for selector, value in [("#detail-status", "waiting"), ("#detail-priority", "high"),
                                    ("#detail-project", "__unassigned__")]:
                browser.click(selector)
                browser.key("Home" if selector == "#detail-project" else "End", 36 if selector == "#detail-project" else 35)
                browser.key("Enter", 13)
                assert browser.js(f"document.querySelector('{selector}').value") == value
                assert browser.js("window.originalForm===document.querySelector('#detail-form')")
            old_due = browser.js("document.querySelector('#detail-date').value")
            # カレンダーを実クリックで開き、キーで日付を選択。値の直接代入は行わない。
            browser.click('[data-date-picker="detail-date"]')
            browser.until("!!document.querySelector('.date-picker:popover-open')")
            browser.capture(args.screenshots / "calendar-open.png")
            browser.key("ArrowRight", 39)
            browser.key("Enter", 13)
            due = browser.js("document.querySelector('#detail-date').value")
            assert due and due != old_due and browser.js("window.originalForm===document.querySelector('#detail-form')"), (old_due, due)
            browser.click('.detail-actions button[type="submit"]')
            browser.until("document.querySelector('.detail-actions button[type=submit]').disabled && !busy")
            with closing(sqlite3.connect(database)) as connection:
                row = connection.execute("SELECT title,description,status,priority,due_date,project_id FROM tasks WHERE id=?", (task_id,)).fetchone()
            assert row == ("確認事項を更新", "編集したメモ", "waiting", "high", due, "__unassigned__"), row
            browser.type('#comment-form textarea', "コメントの入力確認")
            browser.click('#comment-form button')
            browser.until("document.querySelector('.comment-list').textContent.includes('コメントの入力確認')")
            # OS設定は変更せず、配色通知の受信後と同じ画面を確認。
            for theme in ("light", "dark"):
                browser.js(f"nativeTheme='{theme}';applyTheme('{theme}');document.querySelector('#toast-root').replaceChildren()")
                browser.capture(args.screenshots / f"{theme}.png")
            # 同じプルダウンを繰り返し開閉しても、フォームを作り直さない。
            browser.js("window.originalForm=document.querySelector('#detail-form')")
            for _ in range(3):
                browser.click('#detail-status')
                browser.key('Enter', 13)
                assert browser.js("window.originalForm===document.querySelector('#detail-form')")
            browser.click('.detail-header [data-action="complete"]')
            browser.until("document.querySelector('#detail-panel').hidden")
            browser.click('[data-view="history"]')
            browser.click(f'.history-row[data-task-id="{task_id}"]')
            browser.click('.detail-header [data-action="restore"]')
            browser.until("document.querySelector('#detail-panel').hidden")
            browser.click('[data-view="all"]')
            browser.click('.quick-add')
            browser.js("window.newTaskForm=document.querySelector('.dialog-form')")
            for selector in ('#new-project', '#new-status'):
                for _ in range(3):
                    browser.click(selector)
                    assert browser.js("document.querySelectorAll('.select-menu:popover-open').length") == 1
                    browser.key('End', 35)
                    browser.key('Enter', 13)
                    assert browser.js("window.newTaskForm===document.querySelector('.dialog-form')")
            browser.click('#new-project')
            browser.key('Home', 36)
            browser.key('Enter', 13)
            for theme in ('light', 'dark'):
                browser.js(f"nativeTheme='{theme}';applyTheme('{theme}')")
                browser.click('#new-status')
                browser.capture(args.screenshots / f'new-task-options-{theme}.png')
                browser.key('Escape', 27)
                assert browser.js("!!document.querySelector('#new-title')")
            assert browser.js("[...document.querySelectorAll('select')].every(e=>!e.getClientRects().length)")
            assert browser.js("document.querySelector('#new-project').value") == "__unassigned__"
            browser.type('#new-title', "共通タスク")
            browser.click('[data-date-picker="new-date"]')
            browser.until("!!document.querySelector('.date-picker:popover-open')")
            browser.click('.calendar-actions [data-date]:first-child')
            new_due = browser.js("document.querySelector('#new-date').value")
            assert new_due == browser.js('today()')
            browser.click('#modal-root button[type="submit"]')
            browser.until("!document.querySelector('#modal-root dialog') && !busy")
            with closing(sqlite3.connect(database)) as connection:
                assert connection.execute("SELECT project_id,due_date,status FROM tasks WHERE title='共通タスク'").fetchone() == ("__unassigned__", new_due, 'waiting')
            # Qtのドロップ通知を受ける処理から保存まで確認。Qt MIMEイベントは別テストで確認。
            local_file=Path(temporary)/'日本語 資料.txt'
            local_file.write_text('test',encoding='utf-8')
            payload=[{'target':str(local_file),'kind':'file'},{'target':temporary,'kind':'folder'}]
            browser.js(f"acceptLocalLinks({json.dumps(payload)})")
            browser.until("document.querySelectorAll('.resource-card').length===2")
            browser.click('[data-action="new-link"]')
            browser.type('#link-target',f'<"{local_file}">')
            browser.click('#link-label')
            assert browser.js("document.querySelector('#link-target').value")==str(local_file)
            browser.click('#modal-root button[type="submit"]')
            browser.until("!document.querySelector('#modal-root dialog') && !busy")
            with closing(sqlite3.connect(database)) as connection:
                assert connection.execute('SELECT COUNT(*) FROM links WHERE target=?',(str(local_file),)).fetchone()[0]==2
            print("UI_PASS: edit/save, new task list/status menus, light/dark, drop-link receiver, quoted path save, completion/reopen")
        finally:
            if browser:
                browser.socket.close()
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


if __name__ == "__main__":
    main()

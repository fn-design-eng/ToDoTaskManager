"""詳細を別ウィンドウで表示する動作を確認します。"""
import argparse
import json
import os
from pathlib import Path
import socket
import sys
import tempfile
import time
import urllib.parse
import urllib.request

from PySide6.QtCore import QCoreApplication

from check_notebook_ui import Browser, launch, pause, stop

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import app as backend


def page_targets(debug_port):
    with urllib.request.urlopen(f"http://127.0.0.1:{debug_port}/json", timeout=.5) as response:
        return [target for target in json.load(response) if target.get("type") == "page"]


def is_detail_target(target, task_id):
    fragment = urllib.parse.unquote(urllib.parse.urlsplit(target.get("url", "")).fragment)
    return fragment == f"detail={task_id}"


def wait_for_detail(debug_port, task_id, origin):
    end = time.monotonic() + 15
    while time.monotonic() < end:
        for target in page_targets(debug_port):
            if is_detail_target(target, task_id):
                assert target["url"].startswith(origin + "/"), target["url"]
                browser = Browser(target["webSocketDebuggerUrl"])
                browser.until(
                    f"typeof detailWindowMode!=='undefined' && detailWindowMode===true && "
                    f"typeof ui!=='undefined' && ui.selected==={json.dumps(task_id)} && "
                    "!!document.querySelector('#detail-form')",
                    "Dedicated detail page did not become ready",
                )
                return browser
        pause(100)
    raise AssertionError(f"Dedicated detail page did not appear for task {task_id}")


def wait_detail_closed(debug_port, task_id):
    end = time.monotonic() + 12
    while time.monotonic() < end:
        if not any(is_detail_target(target, task_id) for target in page_targets(debug_port)):
            return
        pause(100)
    raise AssertionError(f"Dedicated detail page did not close for task {task_id}")


def detail_geometry_expression():
    return """(()=>{
      const panel=document.querySelector('#detail-panel');
      const scroll=document.querySelector('.detail-scroll');
      const footer=document.querySelector('.detail-footer');
      const main=document.querySelector('#main');
      const panelRect=panel?.getBoundingClientRect();
      const footerRect=footer?.getBoundingClientRect();
      const mainRect=main?.getBoundingClientRect();
      const documentHeight=Math.max(document.documentElement.scrollHeight,document.body.scrollHeight);
      return {
        mode:typeof detailWindowMode!=='undefined'&&detailWindowMode===true,
        fitted:typeof detailWindowFitted!=='undefined'&&detailWindowFitted===true,
        selected:typeof ui!=='undefined'?ui.selected:null,
        hasForm:!!document.querySelector('#detail-form'),
        hasTitle:!!document.querySelector('#detail-form textarea[name="title"]'),
        hasDescription:!!document.querySelector('#detail-form textarea[name="description"]'),
        optionsOpen:!!document.querySelector('.task-options')?.open,
        viewport:{width:innerWidth,height:innerHeight,outerWidth,outerHeight,screenHeight:screen.availHeight},
        panel:panelRect?{top:panelRect.top,bottom:panelRect.bottom,scrollHeight:panel.scrollHeight,clientHeight:panel.clientHeight}:null,
        main:mainRect?{top:mainRect.top,bottom:mainRect.bottom,scrollTop:main.scrollTop,
          scrollHeight:main.scrollHeight,clientHeight:main.clientHeight}:null,
        detailScroll:scroll?{scrollHeight:scroll.scrollHeight,clientHeight:scroll.clientHeight,
          overflows:scroll.scrollHeight>scroll.clientHeight+2}:null,
        footerBottom:footerRect?.bottom,
        documentHeight
      };
    })()"""


def wait_for_fit(browser, task_id):
    browser.until(
        f"typeof detailWindowMode!=='undefined' && detailWindowMode===true && "
        f"typeof ui!=='undefined' && ui.selected==={json.dumps(task_id)} && "
        "typeof detailWindowFitted!=='undefined' && detailWindowFitted===true && "
        "!!document.querySelector('#detail-form')",
        "Detail page did not finish fitting its content",
    )
    end = time.monotonic() + 6
    last_signature = None
    stable = 0
    state = None
    while time.monotonic() < end:
        state = browser.js(detail_geometry_expression())
        viewport = state["viewport"]
        signature = (viewport["width"], viewport["height"],
                     state["panel"]["bottom"] if state["panel"] else None,
                     state["detailScroll"]["scrollHeight"] if state["detailScroll"] else None)
        if state["fitted"] and signature == last_signature:
            stable += 1
            if stable >= 2:
                return state
        else:
            stable = 0
        last_signature = signature
        pause(120)
    raise AssertionError(f"Detail window geometry did not settle: {state}")


def assert_panel_on_screen(state):
    assert state["panel"] is not None and state["detailScroll"] is not None, state
    assert state["panel"]["top"] >= -2, state
    assert state["panel"]["bottom"] <= state["viewport"]["height"] + 2, state
    assert state["footerBottom"] is not None and state["footerBottom"] <= state["viewport"]["height"] + 2, state
    assert state["documentHeight"] <= state["viewport"]["height"] + 2, state
    assert state["viewport"]["height"] <= state["viewport"]["screenHeight"] + 2, state


def window_size(browser):
    return browser.js("({innerWidth,innerHeight,outerWidth,outerHeight})")


def state_description(task_id, description):
    return (
        "(async()=>{const state=await(await fetch('/api/state')).json();"
        f"const task=state.tasks.find(item=>item.id==={json.dumps(task_id)});"
        f"return Boolean(task&&task.description==={json.dumps(description)});}})()"
    )


def save_failure(browser, detail_browser, screenshots, error):
    screenshots.mkdir(parents=True, exist_ok=True)
    report = {"error": repr(error)}
    for label, candidate in (("main", browser), ("detail", detail_browser)):
        if candidate is None:
            continue
        try:
            candidate.capture(screenshots / f"failure-{label}.png")
            report[f"{label}_url"] = candidate.js("location.href")
        except Exception as diagnostic_error:
            report[f"{label}_diagnostic_error"] = repr(diagnostic_error)
    (screenshots / "failure-diagnostic.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print("UI_FAILURE_DIAGNOSTIC:")
    print(json.dumps(report, ensure_ascii=False, indent=2))


def main():
    parser = argparse.ArgumentParser(description="詳細別ウィンドウの表示と保存を確認します。")
    parser.add_argument("--exe", type=Path, help="確認するパッケージ済みEXE。省略時は現在のPythonで起動")
    parser.add_argument("--screenshots", type=Path, default=ROOT / "tmp" / "ui-0.2.3")
    args = parser.parse_args()

    qt = QCoreApplication([])
    with tempfile.TemporaryDirectory(prefix="ttm-detail-window-") as temporary:
        database = Path(temporary) / "detail-window-test.sqlite3"
        backend.initialize_database(database)
        store = backend.StoreManager(database)
        project = store.create_project({"name": "詳細窓確認", "description": "UIスモーク用"})
        task = store.create_task({
            "project_id": project["id"],
            "title": "詳細を別窓で確認する",
            "description": "短いメモ",
            "status": "todo",
            "priority": "normal",
        })

        with socket.socket() as reservation:
            reservation.bind(("127.0.0.1", 0))
            debug_port = reservation.getsockname()[1]
        env = dict(os.environ, QT_QPA_PLATFORM="offscreen",
                   QTWEBENGINE_CHROMIUM_FLAGS="--disable-gpu",
                   QTWEBENGINE_REMOTE_DEBUGGING=f"127.0.0.1:{debug_port}",
                   WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS=f"--remote-debugging-port={debug_port}")
        command = [str(args.exe.resolve())] if args.exe else [sys.executable, str(ROOT / "app.py")]
        process, main_browser = launch(command, database, debug_port, env)
        detail_browser = None
        try:
            main_browser.until(
                "typeof initialWindowFitted!=='undefined' && initialWindowFitted===true",
                "Main window should finish its initial fit before measuring its size",
            )
            task_id = task["id"]
            origin = main_browser.js("location.origin")
            assert (
                origin == "https://app.todo-task-manager.invalid" or origin.startswith("http://127.0.0.1:")
            ), origin
            main_size = window_size(main_browser)
            detail_toggle = f'{task_selector(task_id)} [data-action="toggle-detail"]'

            main_browser.click(detail_toggle)
            detail_browser = wait_for_detail(debug_port, task_id, origin)
            state = wait_for_fit(detail_browser, task_id)
            assert_panel_on_screen(state)
            assert state["viewport"]["width"] >= 420, state
            assert state["viewport"]["outerWidth"] <= 548, state
            assert state["hasTitle"] and state["hasDescription"], state
            assert not state["optionsOpen"], "Other task options should start collapsed"
            assert not state["detailScroll"]["overflows"], state
            assert window_size(main_browser) == main_size, "Opening details should not resize the main window"

            detail_browser.js("nativeTheme='light';applyTheme('light')")
            detail_browser.capture(args.screenshots / "light.png")
            detail_browser.js("nativeTheme='dark';applyTheme('dark')")
            detail_browser.capture(args.screenshots / "dark.png")
            detail_browser.js("nativeTheme='light';applyTheme('light')")

            detail_browser.click(".task-options summary")
            state = wait_for_fit(detail_browser, task_id)
            assert_panel_on_screen(state)
            if state["panel"]["scrollHeight"] <= state["viewport"]["height"] + 2:
                assert not state["detailScroll"]["overflows"], state
            detail_browser.click(".task-options summary")
            wait_for_fit(detail_browser, task_id)

            for tab in ("links", "activity", "comments"):
                detail_browser.click(f'.detail-tab[data-value="{tab}"]')
                state = wait_for_fit(detail_browser, task_id)
                assert_panel_on_screen(state)
                assert not state["detailScroll"]["overflows"], state

            assert not detail_browser.js("!!document.querySelector('#detail-panel [data-action=complete]')")
            assert detail_browser.js("document.querySelector('.detail-actions button[type=submit]').disabled")
            description = "保存操作で反映されるメモ"
            comment_draft = "未送信コメントの下書き"
            detail_browser.type('#detail-form textarea[name="description"]', description)
            detail_browser.type("#comment-form textarea[name='body']", comment_draft)
            detail_browser.click('.detail-actions button[type="submit"]')
            wait_detail_closed(debug_port, task_id)
            detail_browser.socket.close()
            detail_browser = None
            main_browser.until(
                f"data.tasks.find(item=>item.id==={json.dumps(task_id)})?.description==={json.dumps(description)}",
                "Closing details should refresh the task in the main page",
            )
            main_browser.until(state_description(task_id, description), "Saving details should persist the description")
            assert window_size(main_browser) == main_size, "Closing details should preserve the main window size"

            main_browser.click(detail_toggle)
            detail_browser = wait_for_detail(debug_port, task_id, origin)
            state = wait_for_fit(detail_browser, task_id)
            assert_panel_on_screen(state)
            detail_browser.until(
                f"document.querySelector('#comment-form textarea[name=body]')?.value==={json.dumps(comment_draft)}",
                "Unsent comment draft should return when reopening the same task",
            )
            for tab in ("links", "activity", "comments"):
                detail_browser.click(f'.detail-tab[data-value="{tab}"]')
                state = wait_for_fit(detail_browser, task_id)
                assert_panel_on_screen(state)
            assert detail_browser.js("document.querySelector('#comment-form textarea[name=body]')?.value") == comment_draft

            detail_browser.type('#detail-form textarea[name="description"]', "キャンセルする変更")
            detail_browser.click('.detail-actions [data-action="close-detail"]')
            wait_detail_closed(debug_port, task_id)
            detail_browser.socket.close()
            detail_browser = None
            main_browser.until(state_description(task_id, description), "Cancel should keep the saved description")

            main_browser.click(detail_toggle)
            detail_browser = wait_for_detail(debug_port, task_id, origin)
            assert detail_browser.js("document.querySelector('#comment-form textarea[name=body]').value") == comment_draft
            assert detail_browser.js("document.querySelector('#detail-form textarea[name=description]').value") == description

            long_comment = "長いコメントによる画面上限の確認用文章です。" * 190
            store.create_comment({"task_id": task_id, "body": long_comment})
            detail_browser.js("refresh()")
            state = wait_for_fit(detail_browser, task_id)
            assert state["main"] is not None, state
            assert state["main"]["top"] >= -2, state
            assert state["main"]["bottom"] <= state["viewport"]["height"] + 2, state
            assert state["viewport"]["height"] <= state["viewport"]["screenHeight"] + 2, state
            assert state["main"]["scrollHeight"] > state["main"]["clientHeight"] + 2, (
                "Long content should make the detail page's main region scrollable", state
            )
            bottom_state = detail_browser.js("""(()=>{
              const main=document.querySelector('#main');
              main.scrollTop=main.scrollHeight;
              const footer=document.querySelector('.detail-footer').getBoundingClientRect();
              const bounds=main.getBoundingClientRect();
              return {scrollTop:main.scrollTop,scrollHeight:main.scrollHeight,clientHeight:main.clientHeight,
                footerTop:footer.top,footerBottom:footer.bottom,mainTop:bounds.top,mainBottom:bounds.bottom};
            })()""")
            assert bottom_state["scrollTop"] + bottom_state["clientHeight"] >= bottom_state["scrollHeight"] - 2, bottom_state
            assert bottom_state["footerBottom"] <= bottom_state["mainBottom"] + 2, bottom_state

            detail_browser.type('#detail-form textarea[name="description"]', "Esc で取り消す変更")
            # The page can close on keydown, so there is no target for a keyup.
            detail_browser.call("Input.dispatchKeyEvent", type="keyDown", key="Escape",
                                code="Escape", windowsVirtualKeyCode=27)
            wait_detail_closed(debug_port, task_id)
            detail_browser.socket.close()
            detail_browser = None
            main_browser.until(state_description(task_id, description), "Escape should keep the saved description")
            main_browser.click(f'{task_selector(task_id)} button[data-action="complete"]')
            main_browser.until(
                f"!document.querySelector({json.dumps(task_selector(task_id))})",
                "Completed task should disappear from the main list",
            )
            assert window_size(main_browser) == main_size, "Completing details should preserve the main window size"
            print("UI_PASS: separate detail page, no-scroll fit, tab/options refit, save and close, cancel and Escape, comment draft restore, long-content fallback, list completion")
        except Exception as error:
            save_failure(main_browser, detail_browser, args.screenshots, error)
            raise
        finally:
            if detail_browser is not None:
                detail_browser.socket.close()
            stop(process, main_browser)


def task_selector(task_id):
    return f'.task-row[data-task-id={json.dumps(task_id)}]'


if __name__ == "__main__":
    main()

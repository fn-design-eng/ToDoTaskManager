"""小型の分類ノート画面をQt WebEngine上で短く確認します。"""
import argparse
import json
import os
from pathlib import Path
import socket
import sys
import tempfile

from PySide6.QtCore import QCoreApplication

# DevTools接続とCDPのポインター操作は既存スモークから共有します。
from check_notebook_ui import launch, pause, project_selector, stop

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import app as backend


def group_order_expression(expected_ids):
    expected = json.dumps(expected_ids, ensure_ascii=False)
    return (
        "(async()=>{const state=await (await fetch('/api/state')).json();"
        f"const expected={expected};"
        "const dom=[...document.querySelectorAll('.project-group[data-project-id]')].map(el=>el.dataset.projectId);"
        "return JSON.stringify(state.ui_settings.project_order)===JSON.stringify(expected) && "
        "JSON.stringify(activeProjects().map(project=>project.id))===JSON.stringify(expected) && "
        "JSON.stringify(dom)===JSON.stringify(expected);})()"
    )


def assert_no_horizontal_overflow(browser, context, minimum=360):
    measurements = browser.js(
        "(()=>{const main=document.querySelector('#main');const shell=document.querySelector('.app-shell');"
        "return {width:innerWidth,height:innerHeight,documentWidth:document.documentElement.scrollWidth,"
        "bodyWidth:document.body.scrollWidth,mainWidth:main?.clientWidth,mainScrollWidth:main?.scrollWidth,"
        "shellWidth:shell?.getBoundingClientRect().width};})()"
    )
    assert minimum <= measurements["width"] <= 520, (
        f"{context}: innerWidth should be {minimum}-520, got {measurements['width']}"
    )
    assert measurements["documentWidth"] <= measurements["width"] + 1, (
        f"{context}: document overflows horizontally: {measurements}"
    )
    assert measurements["bodyWidth"] <= measurements["width"] + 1, (
        f"{context}: body overflows horizontally: {measurements}"
    )
    assert measurements["mainScrollWidth"] <= measurements["mainWidth"] + 1, (
        f"{context}: main content overflows horizontally: {measurements}"
    )
    assert measurements["shellWidth"] <= measurements["width"] + 1, (
        f"{context}: app shell overflows horizontally: {measurements}"
    )
    return measurements


def assert_group_color(browser, project_id, color):
    selector = project_selector(project_id)
    value = browser.js(
        "(()=>{const group=document.querySelector(%s);const header=group?.querySelector('.group-header');"
        "return {variable:group?.style.getPropertyValue('--project-color').trim(),"
        "border:header?getComputedStyle(header).borderLeftColor:null};})()" % json.dumps(selector)
    )
    expected_rgb = "rgb(%s, %s, %s)" % tuple(int(color[index:index + 2], 16) for index in (1, 3, 5))
    assert value["variable"].lower() == color.lower(), (
        f"Group {project_id} should expose --project-color={color}: {value}"
    )
    assert value["border"] == expected_rgb, (
        f"Group {project_id} header border should be {expected_rgb}: {value}"
    )


def assert_same_size(browser, expected, context):
    actual = browser.js("({width:innerWidth,height:innerHeight})")
    assert actual == expected, f"{context}: window size changed from {expected} to {actual}"


def main():
    parser = argparse.ArgumentParser(description="分類ノートの小型画面をQt WebEngineで確認します。")
    parser.add_argument("--exe", type=Path, help="確認するパッケージ済みEXE。省略時は現在のPythonで起動")
    parser.add_argument("--screenshots", type=Path, default=ROOT / "tmp" / "ui-0.2.2")
    args = parser.parse_args()

    qt = QCoreApplication([])
    with tempfile.TemporaryDirectory(prefix="ttm-compact-ui-") as temporary:
        database = Path(temporary) / "compact-test.sqlite3"
        backend.initialize_database(database)
        store = backend.StoreManager(database)
        general = store.create_project({"name": "庶務", "description": "UIスモーク用", "color": "#557bbb"})
        case_a = store.create_project({"name": "案件A", "description": "UIスモーク用", "color": "#bb7276"})
        general_tasks = [
            store.create_task({"project_id": general["id"], "title": "庶務タスク1"}),
            store.create_task({"project_id": general["id"], "title": "庶務タスク2"}),
        ]
        case_task = store.create_task({"project_id": case_a["id"], "title": "案件Aタスク1"})

        with socket.socket() as reservation:
            reservation.bind(("127.0.0.1", 0))
            port = reservation.getsockname()[1]
        env = dict(os.environ, QT_QPA_PLATFORM="offscreen", QTWEBENGINE_CHROMIUM_FLAGS="--disable-gpu",
                   QTWEBENGINE_REMOTE_DEBUGGING=f"127.0.0.1:{port}")
        command = [str(args.exe.resolve())] if args.exe else [sys.executable, str(ROOT / "app.py")]
        process, browser = launch(command, database, port, env)
        try:
            browser.until("initialWindowFitted===true", "Initial native window fit did not finish")
            pause(180)
            first_size = assert_no_horizontal_overflow(browser, "first launch")

            initial_order = [backend.UNASSIGNED_ID, general["id"], case_a["id"]]
            browser.until(group_order_expression(initial_order), "Initial project order did not match the fixture")
            assert_group_color(browser, general["id"], "#557bbb")
            assert_group_color(browser, case_a["id"], "#bb7276")

            # 実ポインターを分類のドラッグハンドルから未分類グループ上端へ動かします。
            source = (f'{project_selector(general["id"])} '
                     f'button.project-drag-handle[data-drag-project={json.dumps(general["id"])}]')
            browser.drag(source, project_selector(backend.UNASSIGNED_ID), before=True)
            moved_order = [general["id"], backend.UNASSIGNED_ID, case_a["id"]]
            browser.until(group_order_expression(moved_order), "Project pointer drag did not save the new order")

            # 完了チェックはホバーしても印を持たず、クリックは1回で完了します。
            task_selector = f'.task-row[data-task-id={json.dumps(general_tasks[0]["id"])}] .complete-button'
            point = browser.js(
                "(()=>{const button=document.querySelector(%s);if(!button)throw new Error('Missing complete button');"
                "const rect=button.getBoundingClientRect();return {x:rect.x+rect.width/2,y:rect.y+rect.height/2};})()"
                % json.dumps(task_selector)
            )
            browser.call("Input.dispatchMouseEvent", type="mouseMoved", **point)
            pause(100)
            hover = browser.js(
                "(()=>{const button=document.querySelector(%s);const pseudo=[getComputedStyle(button,'::before').content,"
                "getComputedStyle(button,'::after').content];return {hover:button.matches(':hover'),"
                "svg:!!button.querySelector('svg'),pseudo,backgroundImage:getComputedStyle(button).backgroundImage};})()"
                % json.dumps(task_selector)
            )
            assert hover["hover"], f"Complete button should be hovered during the mark check: {hover}"
            assert not hover["svg"], f"Complete button should not contain an SVG mark: {hover}"
            assert all(value in ("none", "normal", '""', "") for value in hover["pseudo"]), (
                f"Complete button should not show a hover mark: {hover}"
            )
            assert hover["backgroundImage"] == "none", f"Complete button should not paint a hover mark: {hover}"

            browser.click('.toast-close')
            browser.call("Input.dispatchMouseEvent", type="mouseMoved", x=0, y=0)
            for theme in ("light", "dark"):
                browser.js(f"nativeTheme={json.dumps(theme)};applyTheme({json.dumps(theme)})")
                browser.until(f"document.documentElement.dataset.theme==={json.dumps(theme)}",
                              f"{theme} theme did not apply")
                assert_same_size(browser, {"width": first_size["width"], "height": first_size["height"]},
                                 f"{theme} theme")
                browser.capture(args.screenshots / f"{theme}.png")

            # 最小幅の描画だけ追加確認。ネイティブの起動寸法は上で確認済み。
            browser.call("Emulation.setDeviceMetricsOverride", width=320, height=first_size["height"],
                         deviceScaleFactor=1, mobile=False)
            assert_no_horizontal_overflow(browser, "minimum-width layout", minimum=320)
            assert browser.js("[...document.querySelectorAll('.topbar button,.global-search')].every(e=>{"
                              "const r=e.getBoundingClientRect();return r.left>=0&&r.right<=innerWidth;})")
            browser.click(f'.task-row[data-task-id={json.dumps(general_tasks[0]["id"])}] .task-details')
            browser.click('.task-options > summary')
            assert_no_horizontal_overflow(browser, "minimum-width details", minimum=320)
            browser.click('[data-action="close-detail"]')
            browser.click(f'[data-action="edit-project"][data-id={json.dumps(general["id"])}]')
            assert browser.js("(()=>{const d=document.querySelector('dialog.modal');"
                              "return d.scrollWidth<=d.clientWidth+1;})()"), "Narrow project dialog overflows"
            browser.capture(args.screenshots / "minimum-dialog.png")
            browser.click('.modal-close')
            browser.call("Emulation.clearDeviceMetricsOverride")

            collapse_button = (
                f'{project_selector(general["id"])} '
                f'button[data-action="toggle-group"][data-id={json.dumps(general["id"])}]'
            )
            browser.click(collapse_button)
            collapsed_state = (
                "(async()=>{const state=await (await fetch('/api/state')).json();"
                f"return state.ui_settings.collapsed_projects.includes({json.dumps(general['id'])});}})()"
            )
            browser.until(collapsed_state, "Collapsed project state was not saved")
            browser.until(
                f"document.querySelector({json.dumps(project_selector(general['id']) + ' .group-body')})?.hidden===true",
                "The project group did not collapse",
            )
            assert_same_size(browser, {"width": first_size["width"], "height": first_size["height"]},
                             "collapse after initial fit")

            stop(process, browser)
            process = browser = None
            process, browser = launch(command, database, port, env)
            browser.until("initialWindowFitted===true", "Restart native window fit did not finish")
            browser.until(group_order_expression(moved_order), "Project order did not restore after restart")
            browser.until(collapsed_state, "Collapsed state did not restore after restart")
            browser.until(
                f"document.querySelector({json.dumps(project_selector(general['id']) + ' .group-body')})?.hidden===true",
                "The collapsed group did not restore after restart",
            )
            restarted_size = assert_no_horizontal_overflow(browser, "restart")
            assert restarted_size["width"] == first_size["width"], (
                f"Restart width should stay the same: first={first_size}, restart={restarted_size}"
            )
            assert restarted_size["height"] < first_size["height"] - 16, (
                "The collapsed two-task fixture should produce a shorter fitted restart window: "
                f"first={first_size}, restart={restarted_size}"
            )

            # 案件Aのタスクを1クリックで完了し、履歴に表示されることだけ確認します。
            complete_selector = (
                f'.task-row[data-task-id={json.dumps(case_task["id"])}] '
                f'button.complete-button[data-id={json.dumps(case_task["id"])}]'
            )
            browser.click(complete_selector)
            completed_row = f'.task-row[data-task-id={json.dumps(case_task["id"])}]'
            browser.until(f"!document.querySelector({json.dumps(completed_row)})",
                          "One click should remove the completed task from the active list")
            browser.click('#primary-nav [data-view="history"]')
            history_row = f'.history-row[data-task-id={json.dumps(case_task["id"])}]'
            browser.until(f"!!document.querySelector({json.dumps(history_row + ' .history-check')})",
                          "The completed task should appear with a history check")
            assert_same_size(browser, {"width": restarted_size["width"], "height": restarted_size["height"]},
                             "completion and history navigation")
            print("UI_PASS: compact initial fit, two project colors, project order/collapse restart, "
                  "checkbox hover, one-click completion/history, light/dark captures")
            print(f"WINDOW_SIZE: {first_size['width']}x{first_size['height']} -> "
                  f"{restarted_size['width']}x{restarted_size['height']} after restart with collapsed group")
        except Exception:
            try:
                browser.capture(args.screenshots / "failure.png")
            except Exception:
                pass
            raise
        finally:
            stop(process, browser)


if __name__ == "__main__":
    main()

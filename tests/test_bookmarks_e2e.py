#!/usr/bin/env python3
"""End-to-end Playwright regression suite for Web-Translate bookmarks, tree categories, notes, and JSON backup."""

from __future__ import annotations

import argparse
import functools
import http.server
import json
import socketserver
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright

REPO_DIR = Path(__file__).resolve().parent.parent


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:
        pass


class ThreadedHTTPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True


def start_server(directory: Path) -> tuple[ThreadedHTTPServer, int]:
    handler = functools.partial(QuietHandler, directory=str(directory))
    server = ThreadedHTTPServer(("127.0.0.1", 0), handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, port


def run_e2e(screenshots_dir: Path | None = None, pages_dir: Path | None = None) -> None:
    if screenshots_dir is not None:
        screenshots_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        site_dir = tmp_path / "_site"
        temp_worktree: Path | None = None

        if pages_dir is not None:
            resolved_pages_dir = pages_dir
        elif (REPO_DIR / "pages").is_dir():
            resolved_pages_dir = REPO_DIR / "pages"
        else:
            temp_worktree = tmp_path / "pages_wt"
            subprocess.run(
                ["git", "worktree", "add", "--detach", str(temp_worktree), "origin/pages"],
                cwd=REPO_DIR,
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            resolved_pages_dir = temp_worktree / "pages"

        try:
            subprocess.run(
                [
                    sys.executable,
                    str(REPO_DIR / "scripts" / "build_site.py"),
                    "--pages-dir",
                    str(resolved_pages_dir),
                    "--output-dir",
                    str(site_dir),
                    "--repo-url",
                    "https://github.com/hahaleyile/Web-Translate",
                ],
                cwd=REPO_DIR,
                check=True,
            )
        finally:
            if temp_worktree is not None:
                subprocess.run(
                    ["git", "worktree", "remove", "--force", str(temp_worktree)],
                    cwd=REPO_DIR,
                    check=False,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )

        server, port = start_server(site_dir)
        base_url = f"http://127.0.0.1:{port}"
        page_errors: list[str] = []
        failed_local_requests: list[str] = []

        def maybe_shot(page, filename: str) -> None:
            if screenshots_dir is not None:
                page.screenshot(path=str(screenshots_dir / filename))

        try:
            with sync_playwright() as p:
                browser = p.chromium.launch()
                context = browser.new_context(viewport={"width": 1280, "height": 860}, accept_downloads=True)
                page = context.new_page()
                page.on("pageerror", lambda err: page_errors.append(str(err)))
                page.on(
                    "response",
                    lambda resp: failed_local_requests.append(f"{resp.status} {resp.url}")
                    if resp.url.startswith(base_url) and resp.status >= 400
                    else None,
                )

                # --- Flow A: In-page bookmarking on Stack Exchange page ---
                se_url = f"{base_url}/pages/2026-12-18-deep-vs-shallow-embedding-pa-se/index.html"
                page.goto(se_url, wait_until="domcontentloaded")
                page.wait_for_selector("#bi-bm-open-btn")
                assert "收藏" in page.locator("#bi-bm-open-btn").inner_text()

                page.click("#bi-bm-open-btn")
                page.wait_for_selector("#bi-bm-panel.is-open")

                page.fill("#bi-bm-cat-input", "PL/类型论")
                page.press("#bi-bm-cat-input", "Enter")
                assert page.locator("#bi-bm-chips .bi-bm-chip.is-selected", has_text="PL/类型论").count() == 1
                assert "已收藏" in page.locator("#bi-bm-open-btn").inner_text()

                page.fill("#bi-bm-cat-input", "工具/Agda")
                page.click("#bi-bm-add-cat")
                assert page.locator("#bi-bm-chips .bi-bm-chip.is-selected", has_text="工具/Agda").count() == 1

                se_note = "深度对比了 Agda 中 lambda calculus 的深层嵌入 vs 浅层嵌入，还对比了 Lean 与最浅嵌入的差异。"
                page.fill("#bi-bm-note", se_note)
                page.locator("#bi-bm-note").blur()
                page.wait_for_timeout(150)

                assert "has-note" in (page.locator("#bi-bm-open-btn").get_attribute("class") or "")
                assert "is-starred" in (page.locator("#bi-bm-open-btn").get_attribute("class") or "")
                maybe_shot(page, "01_inpage_se_desktop.png")

                # Click outside closes popover
                page.mouse.click(200, 200)
                page.wait_for_timeout(100)
                assert "is-open" not in (page.locator("#bi-bm-panel").get_attribute("class") or "")

                # Mobile responsive check
                page.set_viewport_size({"width": 390, "height": 844})
                page.click("#bi-bm-open-btn")
                page.wait_for_selector("#bi-bm-panel.is-open")
                maybe_shot(page, "02_inpage_se_mobile.png")
                page.set_viewport_size({"width": 1280, "height": 860})

                # --- Flow B: Wikipedia CSS isolation & shared localStorage ---
                wiki_url = f"{base_url}/pages/2026-12-19-double-negation-translation/index.html"
                page.goto(wiki_url, wait_until="domcontentloaded")
                page.wait_for_selector("#bi-bm-open-btn")
                page.click("#bi-bm-open-btn")
                page.wait_for_selector("#bi-bm-panel.is-open")
                assert page.locator("#bi-bm-chips .bi-bm-chip", has_text="PL/类型论").count() == 1
                assert page.locator("#bi-bm-chips .bi-bm-chip", has_text="工具/Agda").count() == 1

                page.fill("#bi-bm-cat-input", "逻辑/证明论")
                page.click("#bi-bm-add-cat")
                page.fill("#bi-bm-note", "哥德尔-根岑双否定翻译，连接经典逻辑与直觉主义逻辑。")
                page.locator("#bi-bm-note").blur()
                page.wait_for_timeout(150)
                maybe_shot(page, "03_inpage_wiki_desktop.png")

                # --- Flow C: Navigate back to Library Homepage via '← 书库' ---
                page.click(".bi-reader-bar__home")
                page.wait_for_selector("#cards-grid")

                # Sidebar MUST be collapsed by default on fresh desktop load
                assert not page.locator("#sidebar").is_visible()
                assert page.locator("#sidebar-toggle-btn").get_attribute("aria-expanded") == "false"
                maybe_shot(page, "04a_home_desktop_collapsed.png")

                # Expand sidebar via topbar button
                page.click("#sidebar-toggle-btn")
                page.wait_for_selector("#sidebar", state="visible")
                assert page.locator("#sidebar-toggle-btn").get_attribute("aria-expanded") == "true"

                total_pages = json.loads((site_dir / "manifest.json").read_text(encoding="utf-8"))["count"]
                assert total_pages >= 3
                assert page.locator("#cnt-all").inner_text() == str(total_pages)
                assert page.locator("#cnt-starred").inner_text() == "2"
                assert page.locator("#cnt-noted").inner_text() == "2"
                assert page.locator("#cnt-uncat").inner_text() == "0"

                edsl_card = page.locator('.card[data-slug="2026-12-18-embedding-deep-and-shallow"]')
                edsl_card.locator(".card-edit-btn").click()
                page.wait_for_selector("#edit-modal-overlay.is-open")
                page.fill("#edit-modal-cat-input", "PL/DSL")
                page.fill("#edit-modal-note", "解释了深嵌入与浅嵌入在 Haskell EDSL 设计中的权衡。")
                page.click("#edit-modal-save")
                page.wait_for_timeout(150)

                assert page.locator("#cnt-starred").inner_text() == "3"
                assert page.locator("#cnt-noted").inner_text() == "3"

                pl_row = page.locator("#category-tree .tree-row", has=page.locator('.tree-label-btn[title="PL"]'))
                assert pl_row.locator(".sb-count").inner_text() == "2"
                dsl_row = page.locator("#category-tree .tree-row", has=page.locator('.tree-label-btn[title="PL/DSL"]'))
                assert dsl_row.locator(".sb-count").inner_text() == "1"
                type_row = page.locator("#category-tree .tree-row", has=page.locator('.tree-label-btn[title="PL/类型论"]'))
                assert type_row.locator(".sb-count").inner_text() == "1"
                maybe_shot(page, "04b_home_desktop_expanded.png")

                # Collapse via in-sidebar '‹ 收起' button, then re-expand
                page.click("#sidebar-close-btn")
                assert not page.locator("#sidebar").is_visible()
                assert page.locator("#sidebar-toggle-btn").get_attribute("aria-expanded") == "false"
                page.click("#sidebar-toggle-btn")
                page.wait_for_selector("#sidebar", state="visible")

                # --- Flow D: Filtering, note search, collapse, create/rename/delete ---
                def visible_card_count() -> int:
                    return page.locator('.card[data-slug]:visible').count()

                pl_row.locator(".tree-label-btn").click()
                assert visible_card_count() == 2
                type_row.locator(".tree-label-btn").click()
                assert visible_card_count() == 1
                page.locator("#active-bar .active-chip button").click()
                assert visible_card_count() == total_pages

                page.fill("#search-input", "哥德尔-根岑")
                assert visible_card_count() == 1
                page.fill("#search-input", "")
                assert visible_card_count() == total_pages

                pl_row.locator(".tree-caret").click()
                assert page.locator("#category-tree .tree-children.is-collapsed").count() == 1
                page.reload(wait_until="domcontentloaded")
                assert page.locator("#sidebar").is_visible()
                assert page.locator("#category-tree .tree-children.is-collapsed").count() == 1
                page.locator("#category-tree .tree-row", has=page.locator('.tree-label-btn[title="PL"]')).locator(".tree-caret").click()
                assert page.locator("#category-tree .tree-children.is-collapsed").count() == 0

                page.click("#sb-new-cat-toggle")
                page.fill("#sb-new-cat-input", "临时测试/子目录")
                page.click("#sb-new-cat-form button[type='submit']")
                assert page.locator('#category-tree .tree-label-btn[title="临时测试/子目录"]').count() == 1

                temp_row = page.locator("#category-tree .tree-row", has=page.locator('.tree-label-btn[title="临时测试"]'))
                temp_row.hover()
                page.once("dialog", lambda d: d.accept("临时重命名"))
                temp_row.locator(".tree-act-btn[title='重命名分类']").click()
                assert page.locator('#category-tree .tree-label-btn[title="临时重命名/子目录"]').count() == 1

                renamed_row = page.locator("#category-tree .tree-row", has=page.locator('.tree-label-btn[title="临时重命名"]'))
                renamed_row.hover()
                renamed_row.locator(".tree-act-btn[title='删除分类']").click()
                assert page.locator('#category-tree .tree-label-btn[title="临时重命名"]').count() == 0

                # --- Flow E: JSON Export & Safe 3-Button Import Round-Trip ---
                with page.expect_download() as dl_info:
                    page.locator("[data-action='export']").first.click()
                export_path = tmp_path / "exported_bookmarks.json"
                dl_info.value.save_as(str(export_path))

                exported_data = json.loads(export_path.read_text(encoding="utf-8"))
                assert exported_data["version"] == 1
                assert len(exported_data["items"]) == 3
                assert exported_data["items"]["2026-12-18-deep-vs-shallow-embedding-pa-se"]["note"] == se_note

                page.evaluate("localStorage.removeItem('web-translate-bookmarks-v1')")
                page.reload(wait_until="domcontentloaded")
                assert page.locator("#cnt-starred").inner_text() == "0"

                page.set_input_files("#import-file-input", str(export_path))
                page.wait_for_selector("#import-modal-overlay.is-open")
                maybe_shot(page, "05_home_import_modal.png")
                page.click("#import-modal-merge")
                page.wait_for_timeout(150)
                assert page.locator("#cnt-starred").inner_text() == "3"

                replace_file = tmp_path / "replace.json"
                replace_file.write_text(
                    json.dumps(
                        {
                            "version": 1,
                            "categories": ["精选/入门"],
                            "items": {
                                "2026-12-18-embedding-deep-and-shallow": {
                                    "starred": True,
                                    "categories": ["精选/入门"],
                                    "note": "替换导入测试备注",
                                    "updatedAt": "2026-12-19T00:00:00Z",
                                }
                            },
                        },
                        ensure_ascii=False,
                    ),
                    encoding="utf-8",
                )
                page.set_input_files("#import-file-input", str(replace_file))
                page.wait_for_selector("#import-modal-overlay.is-open")
                page.click("#import-modal-replace")
                page.wait_for_timeout(150)
                assert page.locator("#cnt-starred").inner_text() == "1"
                assert page.locator('#category-tree .tree-label-btn[title="精选/入门"]').count() == 1

                page.set_input_files("#import-file-input", str(export_path))
                page.wait_for_selector("#import-modal-overlay.is-open")
                page.click("#import-modal-merge")
                page.wait_for_timeout(150)
                assert page.locator("#cnt-starred").inner_text() == "3"

                # Dark mode + mobile drawer smoke check
                page.click("#theme-toggle")
                page.wait_for_timeout(100)
                maybe_shot(page, "06_home_desktop_dark.png")

                page.set_viewport_size({"width": 390, "height": 844})
                page.click("#sidebar-toggle-btn")
                page.wait_for_selector("#sidebar.is-open")
                page.wait_for_timeout(220)
                maybe_shot(page, "07_home_mobile_drawer.png")

                browser.close()

            assert not failed_local_requests, f"Failed local HTTP requests: {failed_local_requests}"
            assert not page_errors, f"Uncaught page errors: {page_errors}"
            print("[SUCCESS] All Playwright E2E checks passed with 0 HTTP 4xx/5xx and 0 JS errors!")
        finally:
            server.shutdown()


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Playwright E2E tests for Web-Translate.")
    parser.add_argument("--screenshots-dir", help="Optional directory to save verification screenshots")
    parser.add_argument("--pages-dir", help="Optional archived pages directory (default: local pages/ or origin/pages)")
    args = parser.parse_args()
    run_e2e(
        Path(args.screenshots_dir).resolve() if args.screenshots_dir else None,
        Path(args.pages_dir).resolve() if args.pages_dir else None,
    )


if __name__ == "__main__":
    main()

"""Offline self-containment, audit, and Playwright visual verification."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from bs4 import BeautifulSoup

from .audit import run_audit


def cmd_verify(args: argparse.Namespace) -> None:
    html_path = Path(args.input).resolve()
    html = html_path.read_text(encoding="utf-8")
    soup = BeautifulSoup(html, "lxml")

    trans_nodes = soup.select(".bi-trans")
    orig_nodes = soup.select(".bi-orig")
    ext_imgs = [
        img.get("src")
        for img in soup.find_all("img", src=True)
        if str(img["src"]).startswith(("http://", "https://"))
    ]
    ext_css = [
        lnk.get("href")
        for lnk in soup.find_all("link", href=True)
        if "stylesheet" in (lnk.get("rel") or [])
        and str(lnk["href"]).startswith(("http://", "https://"))
    ]
    ext_js = [
        sc.get("src")
        for sc in soup.find_all("script", src=True)
        if str(sc["src"]).startswith(("http://", "https://"))
    ]
    blank_imgs = [
        img.get("alt") or "(no alt)"
        for img in soup.find_all("img", src=True)
        if str(img["src"]).startswith("data:image/svg+xml,<svg")
        and "</svg>" in str(img["src"])
        and len(str(img["src"])) < 120
    ]

    report: dict[str, Any] = {
        "file": str(html_path),
        "size_kb": round(html_path.stat().st_size / 1024, 1),
        "bilingual_blocks": len(trans_nodes),
        "original_wrappers": len(orig_nodes),
        "external_images": len(ext_imgs),
        "external_stylesheets": len(ext_css),
        "external_scripts": len(ext_js),
        "blank_placeholder_images": len(blank_imgs),
        "has_reader_bar": soup.find(id="bilingual-reader-bar") is not None,
    }

    if args.screenshots:
        shot_dir = Path(args.screenshots).resolve()
        shot_dir.mkdir(parents=True, exist_ok=True)
        from playwright.sync_api import sync_playwright

        errors: list[str] = []
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": 1320, "height": 900}, device_scale_factor=2)
            page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
            page.on("console", lambda m: errors.append(f"console.{m.type}: {m.text}") if m.type == "error" else None)
            page.goto(html_path.as_uri(), wait_until="load")
            page.wait_for_timeout(350)
            page.screenshot(path=str(shot_dir / "desktop_top.png"))

            # Scroll to ~42% of page for mid-article visual check
            page.evaluate("window.scrollTo(0, Math.floor(document.body.scrollHeight * 0.42))")
            page.wait_for_timeout(200)
            page.screenshot(path=str(shot_dir / "desktop_mid.png"))

            # Interactive smoke test
            page.click("[data-bi-mode='en']")
            en_ok = not page.locator(".bi-trans").first.is_visible() if trans_nodes else True
            page.click("[data-bi-mode='zh']")
            zh_ok = not page.locator(".bi-orig").first.is_visible() if orig_nodes else True
            page.click("[data-bi-mode='bi']")
            bi_ok = page.locator(".bi-trans").first.is_visible() if trans_nodes else True

            mpage = browser.new_page(viewport={"width": 390, "height": 844}, device_scale_factor=2)
            mpage.goto(html_path.as_uri(), wait_until="load")
            mpage.wait_for_timeout(350)
            mpage.screenshot(path=str(shot_dir / "mobile_top.png"))
            browser.close()

        report["browser_errors"] = errors
        report["interactive_checks"] = {"en_only": en_ok, "zh_only": zh_ok, "bilingual": bi_ok}
        report["screenshots"] = [
            str(shot_dir / "desktop_top.png"),
            str(shot_dir / "desktop_mid.png"),
            str(shot_dir / "mobile_top.png"),
        ]

    if args.translations:
        trans_data = json.loads(Path(args.translations).resolve().read_text(encoding="utf-8"))
        report["audit"] = run_audit(trans_data, custom_glossary_path=args.glossary)

    print(json.dumps(report, ensure_ascii=False, indent=2))

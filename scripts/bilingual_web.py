#!/usr/bin/env python3
"""
Reusable single-file-cli bilingual webpage translation pipeline CLI.

Subcommands:
  capture        Capture any URL into a clean, self-contained single HTML via single-file-cli.
  extract        Detect main content, mark translatable blocks, and export structured JSON.
  plan-context   (Pass 1) Read full article via API to build summary, domain, tone, and glossary.
  translate-api  (Pass 1+2) Context-aware batch translation with full-doc/summary, glossary,
                 and prev/next sliding windows via any OpenAI-compatible API.
  audit          (Pass 3) Verify placeholder/link integrity and glossary consistency.
  inject         Inject Immersive-Translate-style bilingual HTML + floating reader controls.
  verify         Verify translation coverage, offline self-containment, audit, and rendering.
  publish        Archive a bilingual HTML page + meta.json into a Web-Translate repo.
  patches        List/validate .wpatch site patches or test URL matching.
  check-pages    PR quality gate validating offline pages, metadata, dedup, and auto-merge eligibility.
  queue          Parse GitHub Issue queue JSON and deduplicate against archived pages.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

_SCRIPT_DIR = str(Path(__file__).resolve().parent)
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

from pipeline import (  # noqa: E402
    cmd_audit,
    cmd_capture,
    cmd_check_pages,
    cmd_extract,
    cmd_inject,
    cmd_patches,
    cmd_plan_context,
    cmd_publish,
    cmd_queue,
    cmd_translate_api,
    cmd_verify,
)


def _add_patch_args(subparser: argparse.ArgumentParser) -> None:
    subparser.add_argument("--patches-dir", help="Override directory containing .wpatch site patch files")
    subparser.add_argument(
        "--patch",
        action="append",
        help="Extra .wpatch file to load (repeatable; overrides built-in patch of same name)",
    )
    subparser.add_argument(
        "--no-site-patch",
        action="store_true",
        help="Disable URL-based .wpatch site patches for this step",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="bilingual_web.py",
        description="Reusable single-file-cli bilingual webpage translation pipeline.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_cap = sub.add_parser("capture", help="Capture URL as self-contained plain HTML via single-file-cli")
    p_cap.add_argument("url", help="Target webpage URL")
    p_cap.add_argument("-o", "--output", required=True, help="Output snapshot HTML path")
    p_cap.add_argument("--browser-executable-path", help="Explicit Chrome/Chromium path")
    p_cap.add_argument("--width", type=int, default=1280, help="Viewport width (default: 1280)")
    p_cap.add_argument("--height", type=int, default=900, help="Viewport height (default: 900)")
    p_cap.add_argument("--wait-until", default="networkIdle", help="single-file wait-until mode")
    p_cap.add_argument("--wait-delay", type=int, default=0, help="Extra delay before capture (ms)")
    p_cap.add_argument("--keep-frames", action="store_true", help="Keep embedded iframes (default removes them)")
    p_cap.add_argument("--strict-tls", action="store_true", help="Enforce strict Node TLS validation on subresources")
    p_cap.add_argument("--cookies-file", help="Path to cookies JSON/Netscape file")
    p_cap.add_argument("--user-agent", help="Custom browser User-Agent")
    p_cap.add_argument("--extra-browser-arg", action="append", help="Extra Chrome flag")
    p_cap.add_argument("--singlefile-arg", action="append", help="Extra raw single-file-cli flag")
    _add_patch_args(p_cap)
    p_cap.set_defaults(func=cmd_capture)

    p_ext = sub.add_parser("extract", help="Detect main content and extract translatable blocks JSON")
    p_ext.add_argument("input", help="Input snapshot HTML file")
    p_ext.add_argument("-o", "--output", required=True, help="Output blocks JSON path")
    p_ext.add_argument("--marked-html", help="Output marked HTML path (default: <output>.marked.html)")
    p_ext.add_argument("--selector", help="Override CSS selector for main content container")
    p_ext.add_argument("--source-url", help="Override source URL metadata")
    p_ext.add_argument("--glossary", help="Optional custom glossary JSON file to pre-populate translation_context")
    p_ext.add_argument("--no-title", action="store_true", help="Do not include external H1 title")
    _add_patch_args(p_ext)
    p_ext.set_defaults(func=cmd_extract)

    p_plan = sub.add_parser(
        "plan-context",
        help="(Pass 1) Read full article via API to generate domain, tone, summary, and glossary",
    )
    p_plan.add_argument("input", help="Input blocks JSON file")
    p_plan.add_argument("-o", "--output", required=True, help="Output JSON with populated translation_context")
    p_plan.add_argument("--target-lang", default="Simplified Chinese", help="Target language")
    p_plan.add_argument("--model", help="Model name (default: OPENAI_MODEL or gpt-4o-mini)")
    p_plan.add_argument("--glossary", help="Optional custom glossary JSON (highest priority override)")
    p_plan.add_argument("--max-chars", type=int, default=40000, help="Max article chars sent in Pass 1 (default: 40000)")
    p_plan.add_argument("--dry-run-prompt", help="Write Pass-1 messages JSON to file without calling API")
    p_plan.set_defaults(func=cmd_plan_context)

    p_tr = sub.add_parser(
        "translate-api",
        help="(Pass 1+2) Full-context, glossary-locked batch translation via OpenAI-compatible API",
    )
    p_tr.add_argument("input", help="Input blocks JSON file")
    p_tr.add_argument("-o", "--output", required=True, help="Output translated JSON path")
    p_tr.add_argument("--target-lang", default="Simplified Chinese", help="Target language")
    p_tr.add_argument("--model", help="Model name (default: OPENAI_MODEL or gpt-4o-mini)")
    p_tr.add_argument("--batch-size", type=int, default=12, help="Blocks per API call (default: 12)")
    p_tr.add_argument("--prev-window", type=int, default=3, help="Read-only preceding blocks for continuity (default: 3)")
    p_tr.add_argument("--next-window", type=int, default=2, help="Read-only lookahead blocks (default: 2)")
    p_tr.add_argument(
        "--full-context-max-chars",
        type=int,
        default=16000,
        help="Include complete read-only article text in cacheable system prompt up to this length (default: 16000)",
    )
    p_tr.add_argument("--glossary", help="Optional custom glossary JSON (highest priority override)")
    p_tr.add_argument("--skip-context", action="store_true", help="Skip auto Pass-1 context planning")
    p_tr.add_argument(
        "--auto-fix-glossary",
        action="store_true",
        help="Run a targeted Pass-3 refinement call on any blocks flagged by glossary/markup audit",
    )
    p_tr.add_argument(
        "--dry-run-prompts",
        help="Directory to dump exact Pass-1 & Pass-2 prompts without calling any network API",
    )
    p_tr.set_defaults(func=cmd_translate_api)

    p_aud = sub.add_parser(
        "audit",
        help="(Pass 3) Check translated JSON for glossary consistency, missing links, and dropped placeholders",
    )
    p_aud.add_argument("input", help="Translated blocks JSON file")
    p_aud.add_argument("--glossary", help="Optional custom glossary JSON to check against")
    p_aud.add_argument("--strict", action="store_true", help="Exit with code 1 if any issue is found")
    p_aud.set_defaults(func=cmd_audit)

    p_inj = sub.add_parser("inject", help="Inject bilingual translations and reader bar into marked HTML")
    p_inj.add_argument("marked_html", help="Marked HTML file from 'extract'")
    p_inj.add_argument("translations", help="Translated blocks JSON file")
    p_inj.add_argument("-o", "--output", required=True, help="Final bilingual HTML output path")
    p_inj.add_argument("--lang", default="zh-CN", help="BCP-47 lang attribute for translations")
    p_inj.add_argument("--source-url", help="Override original webpage URL in floating bar")
    p_inj.add_argument("--keep-popups", action="store_true", help="Keep frozen cookie consent overlays")
    _add_patch_args(p_inj)
    p_inj.set_defaults(func=cmd_inject)

    p_ver = sub.add_parser("verify", help="Verify bilingual output and optionally capture screenshots")
    p_ver.add_argument("input", help="Final bilingual HTML file")
    p_ver.add_argument("--screenshots", help="Directory to save desktop/mobile verification screenshots")
    p_ver.add_argument("--translations", help="Optional translated JSON to include Pass-3 glossary/markup audit")
    p_ver.add_argument("--glossary", help="Optional custom glossary JSON used with --translations")
    p_ver.set_defaults(func=cmd_verify)

    p_pub = sub.add_parser("publish", help="Add a bilingual HTML page + meta.json into a Web-Translate repo")
    p_pub.add_argument("input", help="Final bilingual HTML file")
    p_pub.add_argument("--repo-dir", default=".", help="Path to Web-Translate git repository (default: .)")
    p_pub.add_argument("--translations", help="Translated blocks JSON for automatic title/summary/stats metadata")
    p_pub.add_argument("--slug", help="Target directory slug under pages/ (default: YYYY-MM-DD-<title-slug>)")
    p_pub.add_argument("--title-en", help="Override English title")
    p_pub.add_argument("--title-zh", help="Override Chinese title")
    p_pub.add_argument("--source-url", help="Override original URL")
    p_pub.add_argument("--summary", help="Override article summary")
    p_pub.add_argument("--tags", help="Comma-separated tags (e.g. 'PL,Type Theory,DSLs')")
    p_pub.add_argument("--date", help="Override ISO timestamp (default: now UTC)")
    p_pub.add_argument("--block-count", type=int, default=0, help="Fallback block count if --translations omitted")
    p_pub.add_argument("--glossary-count", type=int, default=0, help="Fallback glossary count if --translations omitted")
    p_pub.add_argument("--pages-base-url", default="https://hahaleyile.github.io/Web-Translate", help="GitHub Pages base URL")
    p_pub.set_defaults(func=cmd_publish)

    p_pat = sub.add_parser("patches", help="List and validate .wpatch site patches or test URL matching")
    p_pat.add_argument("--url", help="Optional URL to test which patches match")
    p_pat.add_argument("--patches-dir", help="Override directory containing .wpatch files")
    p_pat.add_argument("--patch", action="append", help="Extra .wpatch file to include (repeatable)")
    p_pat.set_defaults(func=cmd_patches)

    p_chk = sub.add_parser(
        "check-pages",
        help="Validate archived pages for PR quality gate and tiered auto-merge eligibility",
    )
    p_chk.add_argument("--pages-dir", default="pages", help="Pages directory (default: pages)")
    p_chk.add_argument("--slugs", help="Comma-separated page slugs to validate (default: all pages)")
    p_chk.add_argument("--changed-from", help="Git base ref (e.g. origin/main) to inspect only changed pages/files")
    p_chk.add_argument("--changed-files", help="Comma-separated list of changed repo-relative paths")
    p_chk.add_argument("--patches-dir", help="Override directory containing .wpatch files")
    p_chk.add_argument("--warn-size-kb", type=float, default=3072.0, help="Size warning threshold in KB (default: 3072)")
    p_chk.add_argument("--max-size-kb", type=float, default=10240.0, help="Hard max size threshold in KB (default: 10240)")
    p_chk.add_argument("--markdown-out", help="Write GitHub-Flavored Markdown report to file")
    p_chk.add_argument("--json-out", help="Write JSON report to file")
    p_chk.add_argument("--strict", action="store_true", help="Exit with code 1 if any hard error is found")
    p_chk.set_defaults(func=cmd_check_pages)

    p_q = sub.add_parser(
        "queue",
        help="Parse GitHub Issue queue JSON and deduplicate against archived pages",
    )
    p_q.add_argument("--pages-dir", default="pages", help="Pages directory (default: pages)")
    p_q.add_argument("--check-url", help="Check if a single URL is already archived")
    p_q.add_argument(
        "--issues-json",
        "--from-issues-json",
        dest="from_issues_json",
        help="Path to gh issue list JSON file, or '-' for stdin",
    )
    p_q.add_argument("--limit", type=int, default=3, help="Max pending items to select per run (default: 3)")
    p_q.add_argument("--pages-base-url", default="https://hahaleyile.github.io/Web-Translate", help="GitHub Pages base URL")
    p_q.set_defaults(func=cmd_queue)

    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()

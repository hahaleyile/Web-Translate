#!/usr/bin/env python3
"""Multi-strategy resilient webpage snapshot capture for GitHub Actions.

Captures ONLY raw self-contained `snapshot.html` (no `extract` / DOM rewriting),
leaving content extraction and site-patch tuning to the AI agent.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlsplit

_SCRIPT_DIR = str(Path(__file__).resolve().parent)
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

from pipeline import make_soup, match_patches  # noqa: E402

DEFAULT_DESKTOP_UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
POLITE_TOOL_UA = "Web-Translate/1.0 (https://github.com/hahaleyile/Web-Translate; bilingual-archiver)"

WIKIMEDIA_HOST_SUFFIXES = (
    "wikipedia.org",
    "wikimedia.org",
    "wiktionary.org",
    "wikibooks.org",
    "wikisource.org",
    "wikiquote.org",
    "wikiversity.org",
)

BLOCKED_TITLE_MARKERS = (
    "just a moment",
    "attention required!",
    "checking your browser",
    "verify you are human",
    "access denied",
    "403 forbidden",
    "404 not found",
    "page not found",
    "429 too many requests",
    "too many requests",
    "wikimedia error",
    "502 bad gateway",
    "503 service unavailable",
    "error 1020",
    "are you a robot",
    "ddos-guard",
)

BLOCKED_SHORT_BODY_MARKERS = (
    "enable javascript and cookies to continue",
    "checking if the site connection is secure",
    "please verify you are a human",
    "sorry, you have been blocked",
    "access to this page has been denied",
    "cf-browser-verification",
    "error: 429",
    "too many requests. please email",
    "rate limit exceeded",
)


def is_wikimedia_url(url: str) -> bool:
    host = (urlsplit(url).hostname or "").lower()
    return any(host == suffix or host.endswith("." + suffix) for suffix in WIKIMEDIA_HOST_SUFFIXES)


def inspect_captured_snapshot(
    html_path: Path,
    *,
    min_size_kb: float = 4.0,
    min_text_chars: int = 250,
) -> dict[str, Any]:
    """Check whether a captured snapshot looks like a real webpage rather than a bot wall or blank page."""
    if not html_path.is_file():
        return {
            "ok": False,
            "size_kb": 0.0,
            "title": "",
            "text_chars": 0,
            "preview_snippet": "",
            "reason": "未生成 snapshot.html 文件",
        }

    size_kb = round(html_path.stat().st_size / 1024, 1)
    raw = html_path.read_text(encoding="utf-8", errors="replace")
    soup = make_soup(raw)

    title = soup.title.get_text(" ", strip=True) if soup.title else ""
    body_node = soup.body or soup
    for tag in body_node.find_all(["script", "style", "noscript"]):
        tag.decompose()
    visible_text = body_node.get_text(" ", strip=True)
    text_chars = len(visible_text)
    preview = visible_text[:220]

    title_lower = title.lower()
    body_lower = visible_text[:2000].lower()

    if size_kb < min_size_kb:
        return {
            "ok": False,
            "size_kb": size_kb,
            "title": title,
            "text_chars": text_chars,
            "preview_snippet": preview,
            "reason": f"快照体积过小（{size_kb} KB < {min_size_kb:.0f} KB），可能未加载成功",
        }

    for marker in BLOCKED_TITLE_MARKERS:
        if marker in title_lower and text_chars < 2500:
            return {
                "ok": False,
                "size_kb": size_kb,
                "title": title,
                "text_chars": text_chars,
                "preview_snippet": preview,
                "reason": f"疑似命中反爬/限流/错误页（标题包含 `{marker}`）",
            }

    if text_chars < 1500:
        for marker in BLOCKED_SHORT_BODY_MARKERS:
            if marker in body_lower:
                return {
                    "ok": False,
                    "size_kb": size_kb,
                    "title": title,
                    "text_chars": text_chars,
                    "preview_snippet": preview,
                    "reason": f"疑似命中反爬/限流/验证页（正文包含 `{marker}`）",
                }

    if text_chars < min_text_chars:
        return {
            "ok": False,
            "size_kb": size_kb,
            "title": title,
            "text_chars": text_chars,
            "preview_snippet": preview,
            "reason": f"可见正文字符过少（仅 {text_chars} 字符 < {min_text_chars}），可能是未渲染的 SPA、登录墙或空白页",
        }

    return {
        "ok": True,
        "size_kb": size_kb,
        "title": title,
        "text_chars": text_chars,
        "preview_snippet": preview,
        "reason": "",
    }


def _default_run_capture(
    url: str,
    out_path: Path,
    *,
    wait_delay: int,
    wait_until: str,
    user_agent: str,
    max_parallel_per_host: int = 4,
    timeout: int = 180,
) -> tuple[int, str]:
    bilingual_cli = Path(__file__).resolve().parent / "bilingual_web.py"
    cmd = [
        sys.executable,
        str(bilingual_cli),
        "capture",
        url,
        "-o",
        str(out_path),
        "--wait-delay",
        str(wait_delay),
        "--wait-until",
        wait_until,
        "--user-agent",
        user_agent,
        f"--singlefile-arg=--max-parallel-requests-per-host={max_parallel_per_host}",
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        stderr_tail = (proc.stderr or proc.stdout or "").strip()[-600:]
        return proc.returncode, stderr_tail
    except subprocess.TimeoutExpired:
        return 124, f"Capture timed out after {timeout}s"


def capture_with_retries(
    url: str,
    out_path: Path,
    *,
    user_agent: str = DEFAULT_DESKTOP_UA,
    min_size_kb: float = 4.0,
    min_text_chars: int = 250,
    retry_backoff_sec: float = 3.0,
    runner: Callable[..., tuple[int, str]] = _default_run_capture,
) -> dict[str, Any]:
    """Attempt capture with escalating wait, concurrency, and User-Agent strategies."""
    matched = match_patches(url)
    patch_delays = [p.wait_delay for p in matched if p.wait_delay is not None]
    base_delay = max(patch_delays) if patch_delays else 2000

    if is_wikimedia_url(url):
        # Wikimedia Varnish rate-limits spoofed desktop Chrome UAs from datacenter IPs;
        # follow Wikimedia User-Agent Policy with polite descriptive UA and low concurrency.
        strategies = [
            {
                "name": "wikimedia_polite_load",
                "wait_delay": max(base_delay, 2500),
                "wait_until": "load",
                "user_agent": POLITE_TOOL_UA,
                "max_parallel_per_host": 2,
            },
            {
                "name": "wikimedia_polite_network_idle",
                "wait_delay": max(base_delay, 5000),
                "wait_until": "networkIdle",
                "user_agent": POLITE_TOOL_UA,
                "max_parallel_per_host": 1,
            },
        ]
    else:
        strategies = [
            {
                "name": "standard_load",
                "wait_delay": max(base_delay, 2000),
                "wait_until": "load",
                "user_agent": user_agent,
                "max_parallel_per_host": 4,
            },
            {
                "name": "patient_network_idle",
                "wait_delay": max(base_delay, 5000),
                "wait_until": "networkIdle",
                "user_agent": user_agent,
                "max_parallel_per_host": 2,
            },
            {
                "name": "polite_tool_ua_fallback",
                "wait_delay": max(base_delay, 4000),
                "wait_until": "load",
                "user_agent": POLITE_TOOL_UA,
                "max_parallel_per_host": 1,
            },
        ]

    attempts: list[dict[str, Any]] = []
    last_inspect: dict[str, Any] = {}

    for idx, strat in enumerate(strategies, start=1):
        if idx > 1 and retry_backoff_sec > 0:
            time.sleep(retry_backoff_sec)
        if out_path.exists():
            out_path.unlink()
        out_path.parent.mkdir(parents=True, exist_ok=True)

        rc, log_tail = runner(
            url,
            out_path,
            wait_delay=strat["wait_delay"],
            wait_until=strat["wait_until"],
            user_agent=strat["user_agent"],
            max_parallel_per_host=strat["max_parallel_per_host"],
        )
        inspected = inspect_captured_snapshot(
            out_path,
            min_size_kb=min_size_kb,
            min_text_chars=min_text_chars,
        )
        last_inspect = inspected
        attempt_rec = {
            "attempt": idx,
            "strategy": strat["name"],
            "wait_delay": strat["wait_delay"],
            "wait_until": strat["wait_until"],
            "max_parallel_per_host": strat["max_parallel_per_host"],
            "exit_code": rc,
            "ok": rc == 0 and inspected["ok"],
            "size_kb": inspected["size_kb"],
            "title": inspected["title"],
            "text_chars": inspected["text_chars"],
            "reason": inspected["reason"] if rc == 0 else f"single-file-cli exit {rc}",
            "log_tail": log_tail,
        }
        attempts.append(attempt_rec)
        if attempt_rec["ok"]:
            return {
                "ok": True,
                "url": url,
                "output": str(out_path),
                "matched_patches": [p.name for p in matched],
                "title": inspected["title"],
                "size_kb": inspected["size_kb"],
                "text_chars": inspected["text_chars"],
                "preview_snippet": inspected["preview_snippet"],
                "attempts": attempts,
                "failure_reason": "",
            }

    final_reason = attempts[-1]["reason"] if attempts else "未知抓取错误"
    return {
        "ok": False,
        "url": url,
        "output": str(out_path),
        "matched_patches": [p.name for p in matched],
        "title": last_inspect.get("title", ""),
        "size_kb": last_inspect.get("size_kb", 0.0),
        "text_chars": last_inspect.get("text_chars", 0),
        "preview_snippet": last_inspect.get("preview_snippet", ""),
        "attempts": attempts,
        "failure_reason": final_reason,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Multi-strategy single-file-cli snapshot capture.")
    parser.add_argument("url", help="Target webpage URL to capture")
    parser.add_argument("-o", "--output", required=True, help="Output snapshot HTML path")
    parser.add_argument("--report-out", help="Write structured JSON capture report to path")
    parser.add_argument("--user-agent", default=DEFAULT_DESKTOP_UA, help="Desktop User-Agent header")
    parser.add_argument("--min-size-kb", type=float, default=4.0, help="Minimum valid snapshot size in KB")
    parser.add_argument("--min-text-chars", type=int, default=250, help="Minimum visible text characters")
    args = parser.parse_args(argv)

    report = capture_with_retries(
        args.url,
        Path(args.output).resolve(),
        user_agent=args.user_agent,
        min_size_kb=args.min_size_kb,
        min_text_chars=args.min_text_chars,
    )
    if args.report_out:
        rp = Path(args.report_out).resolve()
        rp.parent.mkdir(parents=True, exist_ok=True)
        rp.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

"""Capture webpages into clean self-contained plain HTML via single-file-cli."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from .patch_dsl import match_patches
from .paths import PROJECT_ROOT, WRAPPER_JS


def find_chrome_executable(explicit: str | None = None) -> str:
    if explicit:
        if Path(explicit).exists():
            return explicit
        raise FileNotFoundError(f"Specified browser executable not found: {explicit}")

    candidates = [
        os.environ.get("CHROME_PATH"),
        shutil.which("google-chrome"),
        shutil.which("google-chrome-stable"),
        shutil.which("chromium"),
        shutil.which("chromium-browser"),
        "/usr/bin/google-chrome",
        "/usr/bin/chromium",
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    ]
    for path in candidates:
        if path and Path(path).exists():
            return path
    raise FileNotFoundError(
        "Could not find Chrome/Chromium. Pass --browser-executable-path explicitly."
    )


def cmd_capture(args: argparse.Namespace) -> None:
    chrome = find_chrome_executable(args.browser_executable_path)
    out_path = Path(args.output).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)

    wait_delay = args.wait_delay
    if not getattr(args, "no_site_patch", False):
        matched = match_patches(
            args.url,
            patches_dir=getattr(args, "patches_dir", None),
            extra_files=getattr(args, "patch", None),
        )
        patch_delays = [p.wait_delay for p in matched if p.wait_delay is not None]
        if patch_delays and not wait_delay:
            wait_delay = max(patch_delays)
            names = ", ".join(p.name for p in matched)
            print(
                f"[wpatch] Using capture wait-delay={wait_delay}ms from patch(es): {names}",
                file=sys.stderr,
            )

    browser_args = ["--no-sandbox", "--disable-gpu", "--disable-dev-shm-usage"]
    if args.extra_browser_arg:
        browser_args.extend(args.extra_browser_arg)

    cmd = [
        "node",
        str(WRAPPER_JS),
        args.url,
        str(out_path),
        f"--browser-executable-path={chrome}",
        f"--browser-args={json.dumps(browser_args)}",
        f"--browser-width={args.width}",
        f"--browser-height={args.height}",
        f"--browser-wait-until={args.wait_until}",
        "--browser-ignore-insecure-certs=true",
        "--compress-content=false",
        "--insert-meta-csp=false",
        "--block-scripts=true",
        "--resolve-links=true",
        "--load-deferred-content=true",
        "--remove-unused-styles=true",
        "--remove-unused-fonts=true",
        "--remove-alternative-fonts=true",
        "--remove-alternative-medias=false",
        "--remove-hidden-elements=true",
        f"--remove-frames={'false' if args.keep_frames else 'true'}",
        "--errors-traces-disabled=false",
    ]
    if wait_delay:
        cmd.append(f"--browser-wait-delay={wait_delay}")
    if args.cookies_file:
        cmd.append(f"--browser-cookies-file={args.cookies_file}")
    if args.user_agent:
        cmd.append(f"--user-agent={args.user_agent}")
    if args.singlefile_arg:
        cmd.extend(args.singlefile_arg)

    env = os.environ.copy()
    if not args.strict_tls:
        # Allows single-file-cli's Node fetch to inline cross-origin images from
        # older academic/personal hosts with incomplete intermediate cert chains.
        env["NODE_TLS_REJECT_UNAUTHORIZED"] = "0"

    print(f"[capture] Running single-file-cli on {args.url} ...", file=sys.stderr)
    run_cwd = str(PROJECT_ROOT) if (PROJECT_ROOT / "node_modules").exists() else None
    proc = subprocess.run(cmd, cwd=run_cwd, env=env)
    if proc.returncode != 0 or not out_path.exists():
        raise SystemExit(f"[capture] single-file-cli failed with exit code {proc.returncode}")

    size_kb = out_path.stat().st_size / 1024
    print(f"[capture] Saved {out_path} ({size_kb:.1f} KB)", file=sys.stderr)

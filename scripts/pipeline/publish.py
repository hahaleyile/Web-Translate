"""Publish a bilingual HTML page and its meta.json into a Web-Translate repository."""

from __future__ import annotations

import argparse
import json
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from .context import strip_html_tags


def slugify(text: str, max_len: int = 64) -> str:
    s = re.sub(r"[^a-zA-Z0-9]+", "-", text.lower()).strip("-")
    return (s[:max_len].rstrip("-")) or "article"


def cmd_publish(args: argparse.Namespace) -> None:
    html_src = Path(args.input).resolve()
    repo_dir = Path(args.repo_dir).resolve()
    trans_data: dict[str, Any] = {}
    if args.translations:
        trans_data = json.loads(Path(args.translations).resolve().read_text(encoding="utf-8"))

    ctx = trans_data.get("translation_context") or {}
    blocks = trans_data.get("blocks") or []

    # Auto-infer English & Chinese titles from first H1 block if not provided
    auto_title_en = trans_data.get("page_title", "")
    auto_title_zh = ""
    for b in blocks:
        if b.get("tag") == "h1":
            auto_title_en = b.get("source_text", "") or auto_title_en
            auto_title_zh = strip_html_tags(str(b.get("translation_html", "") or ""))
            break

    title_en = (args.title_en or auto_title_en or html_src.stem).strip()
    title_zh = (args.title_zh or auto_title_zh).strip()
    source_url = (args.source_url or trans_data.get("source_url", "") or "").strip()
    source_domain = urlparse(source_url).netloc if source_url else ""
    now_iso = args.date or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    date_prefix = now_iso[:10]

    slug = args.slug.strip() if args.slug else f"{date_prefix}-{slugify(title_en)}"
    target_dir = repo_dir / "pages" / slug
    target_dir.mkdir(parents=True, exist_ok=True)

    dst_html = target_dir / "index.html"
    shutil.copy2(html_src, dst_html)

    raw_tags: list[str] = []
    if args.tags:
        raw_tags = [t.strip() for t in args.tags.split(",") if t.strip()]
    elif ctx.get("domain"):
        raw_tags = [t.strip() for t in re.split(r"[,/&]+", str(ctx["domain"])) if t.strip()][:4]

    meta = {
        "slug": slug,
        "title_en": title_en,
        "title_zh": title_zh,
        "source_url": source_url,
        "source_domain": source_domain,
        "domain": str(ctx.get("domain", "") or ""),
        "summary": str(args.summary or ctx.get("summary", "") or ""),
        "tags": raw_tags,
        "saved_at": now_iso,
        "block_count": len(blocks) if blocks else int(args.block_count or 0),
        "glossary_count": len(ctx.get("glossary") or {}) if ctx else int(args.glossary_count or 0),
    }
    (target_dir / "meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    result: dict[str, Any] = {
        "slug": slug,
        "page_dir": str(target_dir),
        "index_html": str(dst_html),
        "meta_json": str(target_dir / "meta.json"),
    }
    if args.pages_base_url:
        base = args.pages_base_url.rstrip("/")
        result["live_url"] = f"{base}/pages/{slug}/"
        result["library_url"] = f"{base}/"

    print(json.dumps(result, ensure_ascii=False, indent=2))

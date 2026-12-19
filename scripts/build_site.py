#!/usr/bin/env python3
"""
Static site builder for the Web-Translate GitHub Pages bilingual library.

Scans `pages/<slug>/{index.html,meta.json}`, copies pages into
`<output_dir>/pages/<slug>/` (inlining the self-contained "← 书库" link and
CSS-isolated bookmark/category/note widget from `web/reader/` + `web/shared/`),
publishes cacheable homepage assets under `<output_dir>/assets/`, and renders
`<output_dir>/index.html` from `web/library/template.html`.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
import shutil
import sys
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_WEB_DIR = PROJECT_ROOT / "web"


def _read_web_file(web_dir: Path, rel_path: str) -> str:
    path = web_dir / rel_path
    if not path.is_file():
        raise FileNotFoundError(f"Missing frontend asset: {path}")
    return path.read_text(encoding="utf-8")


def _asset_hash(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()[:8]


def _render_template(template: str, replacements: dict[str, str]) -> str:
    out = template
    for key, value in replacements.items():
        out = out.replace(f"{{{{{key}}}}}", value)
    return out


def inject_page_enhancements(
    page_html: str,
    slug: str,
    title_display: str,
    web_dir: Path = DEFAULT_WEB_DIR,
    back_href: str = "../../index.html",
) -> str:
    """
    Enhance each built bilingual page with:
      1) '← 书库' link at the start of .bi-reader-bar
      2) '☆ 收藏' toggle button inside .bi-reader-bar
      3) CSS-isolated floating bookmark/hierarchical-category/note panel
         inlined with the shared bookmark store so single pages work offline.
    """
    out = page_html

    # 1. Inject '← 书库' button at the beginning of .bi-reader-bar
    if "bi-reader-bar__home" not in out:
        home_snippet = (
            f'<a class="bi-reader-bar__link bi-reader-bar__home" href="{html.escape(back_href)}" '
            f'title="返回双语书库">←<span class="bi-reader-bar__home-text"> 书库</span></a>'
            '<span class="bi-reader-bar__sep" aria-hidden="true"></span>'
        )
        out, _ = re.subn(
            r'(<div\s+[^>]*class="[^"]*\bbi-reader-bar\b[^"]*"[^>]*>)',
            r"\1" + home_snippet,
            out,
            count=1,
        )

    # 2. Inject '☆ 收藏' button right after #bi-underline-toggle (attribute-order independent)
    if 'id="bi-bm-open-btn"' not in out:
        bm_btn_snippet = (
            '<span class="bi-reader-bar__sep" aria-hidden="true"></span>'
            '<button type="button" id="bi-bm-open-btn" class="bi-reader-bar__bm-btn" '
            'aria-expanded="false" aria-controls="bi-bm-panel" title="收藏、分类与备注">'
            '<span class="bi-bm-star-icon">☆</span>'
            '<span class="bi-reader-bar__bm-text">收藏</span>'
            '<span class="bi-reader-bar__bm-dot" aria-hidden="true"></span>'
            "</button>"
        )
        out, n_bm = re.subn(
            r'(<button\b[^>]*\bid="bi-underline-toggle"[^>]*>.*?</button>)',
            r"\1" + bm_btn_snippet,
            out,
            count=1,
            flags=re.S,
        )
        if n_bm == 0:
            out, n_bm = re.subn(
                r'(<a\b[^>]*\bclass="bi-reader-bar__link"[^>]*>)',
                bm_btn_snippet + '<span class="bi-reader-bar__sep" aria-hidden="true"></span>' + r"\1",
                out,
                count=1,
            )
        if n_bm == 0:
            print(f"[build_site] WARNING: could not inject bookmark button into {slug}", file=sys.stderr)

    # 3. Inject CSS into <head>
    if 'id="bi-bookmark-style"' not in out:
        bookmark_css = _read_web_file(web_dir, "reader/bookmark.css").strip()
        style_tag = f'<style id="bi-bookmark-style">\n{bookmark_css}\n</style>'
        if "</head>" in out:
            out = out.replace("</head>", style_tag + "\n</head>", 1)
        else:
            out = style_tag + "\n" + out

    # 4. Inject popover markup + inline shared store + reader controller before </body>
    if 'id="bi-bm-panel"' not in out:
        panel_tpl = _read_web_file(web_dir, "reader/panel.html").strip()
        panel_html = _render_template(
            panel_tpl,
            {
                "SLUG": html.escape(slug),
                "TITLE": html.escape(title_display),
                "BACK_HREF": html.escape(back_href),
            },
        )
        store_js = _read_web_file(web_dir, "shared/bookmark_store.js").strip()
        reader_js = _read_web_file(web_dir, "reader/bookmark.js").strip()
        combined_js = f"{store_js}\n{reader_js}".replace("</script>", "<\\/script>")
        bundle = f'{panel_html}\n<script id="bi-bm-script">\n{combined_js}\n</script>'
        if "</body>" in out:
            out = out.replace("</body>", bundle + "\n</body>", 1)
        else:
            out = out + "\n" + bundle

    return out


def load_pages(pages_dir: Path) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    if not pages_dir.exists():
        return entries

    for subdir in sorted(pages_dir.iterdir()):
        if not subdir.is_dir() or subdir.name.startswith("."):
            continue
        html_file = subdir / "index.html"
        meta_file = subdir / "meta.json"
        if not html_file.exists():
            print(f"[build_site] WARNING: skipping {subdir.name} (missing index.html)", file=sys.stderr)
            continue

        meta = json.loads(meta_file.read_text(encoding="utf-8")) if meta_file.exists() else {}

        slug = subdir.name
        source_url = str(meta.get("source_url", "") or "").strip()
        source_domain = str(meta.get("source_domain", "") or "").strip()
        if not source_domain and source_url:
            source_domain = urlparse(source_url).netloc

        title_en = str(meta.get("title_en", "") or slug).strip()
        title_zh = str(meta.get("title_zh", "") or "").strip()
        summary = str(meta.get("summary", "") or "").strip()
        domain = str(meta.get("domain", "") or "").strip()
        saved_at = str(meta.get("saved_at", "") or "").strip()
        tags = [str(t).strip() for t in (meta.get("tags") or []) if str(t).strip()]
        block_count = int(meta.get("block_count", 0) or 0)
        glossary_count = int(meta.get("glossary_count", 0) or 0)
        size_kb = round(html_file.stat().st_size / 1024, 1)

        entries.append(
            {
                "slug": slug,
                "path": f"pages/{slug}/index.html",
                "title_en": title_en,
                "title_zh": title_zh,
                "source_url": source_url,
                "source_domain": source_domain,
                "domain": domain,
                "summary": summary,
                "tags": tags,
                "saved_at": saved_at,
                "block_count": block_count,
                "glossary_count": glossary_count,
                "size_kb": size_kb,
            }
        )

    entries.sort(key=lambda e: (e["saved_at"], e["slug"]), reverse=True)
    return entries


def _render_card_html(entry: dict[str, Any]) -> str:
    esc_slug = html.escape(entry["slug"])
    esc_path = html.escape(entry["path"])
    esc_en = html.escape(entry["title_en"])
    esc_zh = html.escape(entry["title_zh"])
    esc_domain = html.escape(entry["source_domain"] or "Web")
    esc_summary = html.escape(entry["summary"])
    esc_date = html.escape(entry["saved_at"][:10] if entry["saved_at"] else "")
    esc_src = html.escape(entry["source_url"])
    tags_attr = html.escape(",".join(entry["tags"]))
    search_blob = html.escape(
        " ".join(
            [
                entry["title_en"],
                entry["title_zh"],
                entry["summary"],
                entry["domain"],
                entry["source_domain"],
                " ".join(entry["tags"]),
            ]
        ).lower()
    )
    tag_pills = "".join(f'<span class="tag-chip">{html.escape(t)}</span>' for t in entry["tags"][:6])

    stats_parts = []
    if entry["block_count"]:
        stats_parts.append(f'{entry["block_count"]} 段')
    if entry["glossary_count"]:
        stats_parts.append(f'{entry["glossary_count"]} 术语')
    stats_parts.append(f'{entry["size_kb"]} KB')
    stats_str = " · ".join(stats_parts)

    zh_line = f'<div class="card-zh"><span class="red-underline">{esc_zh}</span></div>' if esc_zh else ""
    summary_line = f'<p class="card-summary">{esc_summary}</p>' if esc_summary else ""
    src_btn = (
        f'<a class="card-ext" href="{esc_src}" target="_blank" rel="noopener noreferrer" '
        f'title="打开原网页">原网页 ↗</a>'
        if esc_src
        else ""
    )

    return f"""
            <article class="card" data-slug="{esc_slug}" data-tags="{tags_attr}" data-search="{search_blob}">
              <div class="card-top">
                <div class="card-top-left">
                  <span class="source-badge" title="{esc_domain}">{esc_domain}</span>
                  <span class="card-date">{esc_date}</span>
                </div>
                <button type="button" class="card-star-btn" title="收藏 / 取消收藏">☆ 收藏</button>
              </div>
              <a class="card-main-link" href="{esc_path}">
                <h2 class="card-en">{esc_en}</h2>
                {zh_line}
              </a>
              {summary_line}
              <div class="card-bm-cats"></div>
              <div class="card-note-box" title="点击编辑备注"></div>
              <div class="card-tags">{tag_pills}</div>
              <div class="card-footer">
                <span class="card-stats">{stats_str}</span>
                <div class="card-actions">
                  <button type="button" class="card-edit-btn" title="设置收藏分类与备注">✎ 分类/备注</button>
                  {src_btn}
                  <a class="card-open" href="{esc_path}">阅读 →</a>
                </div>
              </div>
            </article>
            """


def render_index_html(
    entries: list[dict[str, Any]],
    repo_url: str,
    site_title: str,
    web_dir: Path = DEFAULT_WEB_DIR,
    asset_hrefs: dict[str, str] | None = None,
) -> str:
    all_tags = sorted({tag for e in entries for tag in e["tags"]})
    total_blocks = sum(e["block_count"] for e in entries)
    entries_json = json.dumps(entries, ensure_ascii=False).replace("</", "<\\/")

    cards_html = "".join(_render_card_html(e) for e in entries)

    tag_buttons = ['<button type="button" class="filter-btn active" data-tag="">全部标签</button>']
    for tag in all_tags:
        esc_t = html.escape(tag)
        tag_buttons.append(f'<button type="button" class="filter-btn" data-tag="{esc_t}">{esc_t}</button>')

    empty_state = (
        '<div class="empty-state">还没有保存任何双语网页。运行 <code>bilingual_web.py publish</code> 添加第一篇。</div>'
        if not entries
        else '<div id="no-match" class="empty-state" style="display:none;">没有找到匹配的双语网页，试试切换分类、清除筛选或更换关键词。</div>'
    )
    repo_link = (
        f'<a class="header-link" href="{html.escape(repo_url)}" target="_blank" rel="noopener noreferrer">GitHub ↗</a>'
        if repo_url
        else ""
    )
    hrefs = asset_hrefs or {
        "css": "assets/library.css",
        "store_js": "assets/bookmark_store.js",
        "library_js": "assets/library.js",
    }

    template = _read_web_file(web_dir, "library/template.html")
    return _render_template(
        template,
        {
            "SITE_TITLE": html.escape(site_title),
            "CSS_HREF": html.escape(hrefs["css"]),
            "STORE_JS_SRC": html.escape(hrefs["store_js"]),
            "LIBRARY_JS_SRC": html.escape(hrefs["library_js"]),
            "REPO_LINK": repo_link,
            "ENTRIES_COUNT": str(len(entries)),
            "TOTAL_BLOCKS": str(total_blocks),
            "TAG_BUTTONS": "".join(tag_buttons),
            "CARDS_HTML": cards_html,
            "EMPTY_STATE": empty_state,
            "ENTRIES_JSON": entries_json,
        },
    )


def _copy_library_assets(web_dir: Path, output_dir: Path) -> dict[str, str]:
    assets_dir = output_dir / "assets"
    assets_dir.mkdir(parents=True, exist_ok=True)

    mapping = {
        "css": ("library/library.css", "library.css"),
        "store_js": ("shared/bookmark_store.js", "bookmark_store.js"),
        "library_js": ("library/library.js", "library.js"),
    }
    hrefs: dict[str, str] = {}
    for key, (src_rel, dst_name) in mapping.items():
        src_path = web_dir / src_rel
        data = src_path.read_bytes()
        (assets_dir / dst_name).write_bytes(data)
        hrefs[key] = f"assets/{dst_name}?v={_asset_hash(data)}"
    return hrefs


def build_site(
    pages_dir: Path,
    output_dir: Path,
    repo_url: str = "",
    site_title: str = "Web-Translate 双语网页书库",
    web_dir: Path = DEFAULT_WEB_DIR,
) -> dict[str, Any]:
    entries = load_pages(pages_dir)

    if output_dir.exists():
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    asset_hrefs = _copy_library_assets(web_dir, output_dir)

    out_pages_dir = output_dir / "pages"
    out_pages_dir.mkdir(parents=True, exist_ok=True)

    for entry in entries:
        src_dir = pages_dir / entry["slug"]
        dst_dir = out_pages_dir / entry["slug"]
        dst_dir.mkdir(parents=True, exist_ok=True)

        title_display = entry["title_zh"] or entry["title_en"]
        for item in src_dir.iterdir():
            if item.is_file():
                if item.name == "index.html":
                    raw = item.read_text(encoding="utf-8")
                    patched = inject_page_enhancements(
                        raw,
                        slug=entry["slug"],
                        title_display=title_display,
                        web_dir=web_dir,
                        back_href="../../index.html",
                    )
                    (dst_dir / "index.html").write_text(patched, encoding="utf-8")
                else:
                    shutil.copy2(item, dst_dir / item.name)

    index_html = render_index_html(
        entries,
        repo_url=repo_url,
        site_title=site_title,
        web_dir=web_dir,
        asset_hrefs=asset_hrefs,
    )
    (output_dir / "index.html").write_text(index_html, encoding="utf-8")
    (output_dir / "manifest.json").write_text(
        json.dumps({"count": len(entries), "pages": entries}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    (output_dir / ".nojekyll").write_text("", encoding="utf-8")

    summary = {"pages_built": len(entries), "output_dir": str(output_dir)}
    print(f"[build_site] Built {len(entries)} bilingual pages -> {output_dir}", file=sys.stderr)
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Build GitHub Pages site from pages/* directories.")
    parser.add_argument("--pages-dir", default="pages", help="Source pages directory (default: pages)")
    parser.add_argument("--output-dir", default="_site", help="Output static site directory (default: _site)")
    parser.add_argument("--web-dir", default=str(DEFAULT_WEB_DIR), help="Frontend assets directory (default: web)")
    parser.add_argument("--repo-url", default="", help="GitHub repository URL shown in header")
    parser.add_argument("--title", default="Web-Translate 双语网页书库", help="Site title")
    args = parser.parse_args()

    result = build_site(
        pages_dir=Path(args.pages_dir).resolve(),
        output_dir=Path(args.output_dir).resolve(),
        repo_url=args.repo_url,
        site_title=args.title,
        web_dir=Path(args.web_dir).resolve(),
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

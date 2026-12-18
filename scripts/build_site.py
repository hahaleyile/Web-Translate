#!/usr/bin/env python3
"""
Static site builder for the Web-Translate GitHub Pages bilingual library.

Scans `pages/<slug>/{index.html,meta.json}`, validates every entry, copies pages
into `<output_dir>/pages/<slug>/` (injecting a lightweight "← 书库" back-link into
the floating reader bar at build time), and generates a searchable, zero-dependency
library homepage at `<output_dir>/index.html` plus `manifest.json` and `.nojekyll`.
"""

from __future__ import annotations

import argparse
import html
import json
import re
import shutil
import sys
from pathlib import Path
from typing import Any
from urllib.parse import urlparse


def inject_library_link(page_html: str, back_href: str = "../../") -> str:
    """Insert a compact '← 书库' link into .bi-reader-bar in the built Pages copy."""
    if "bi-reader-bar__home" in page_html:
        return page_html
    home_snippet = (
        f'<a class="bi-reader-bar__link bi-reader-bar__home" href="{html.escape(back_href)}" '
        f'title="返回双语书库">← 书库</a>'
        '<span class="bi-reader-bar__sep" aria-hidden="true"></span>'
    )
    # Match our standard floating reader bar (both single-file-cli injected and custom)
    for pattern in [
        r'(<div\s+[^>]*class="[^"]*\bbi-reader-bar\b[^"]*"[^>]*>)',
        r'(<div\s+[^>]*class="[^"]*\breader-bar\b[^"]*"[^>]*>)',
    ]:
        updated, count = re.subn(pattern, r"\1" + home_snippet, page_html, count=1)
        if count:
            if "reader-bar__link" in page_html and "bi-reader-bar__link" not in page_html:
                updated = updated.replace(
                    'class="bi-reader-bar__link bi-reader-bar__home"',
                    'class="reader-bar__link bi-reader-bar__home"',
                ).replace(
                    'class="bi-reader-bar__sep"',
                    'class="reader-bar__sep"',
                )
            return updated
    return page_html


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

        if meta_file.exists():
            meta = json.loads(meta_file.read_text(encoding="utf-8"))
        else:
            meta = {}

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

    # Sort newest first by saved_at, then slug descending
    entries.sort(key=lambda e: (e["saved_at"], e["slug"]), reverse=True)
    return entries


def render_index_html(entries: list[dict[str, Any]], repo_url: str, site_title: str) -> str:
    all_tags = sorted({tag for e in entries for tag in e["tags"]})
    total_blocks = sum(e["block_count"] for e in entries)
    entries_json = json.dumps(entries, ensure_ascii=False).replace("</", "<\\/")

    cards_html = []
    for e in entries:
        esc_path = html.escape(e["path"])
        esc_en = html.escape(e["title_en"])
        esc_zh = html.escape(e["title_zh"])
        esc_domain = html.escape(e["source_domain"] or "Web")
        esc_summary = html.escape(e["summary"])
        esc_date = html.escape(e["saved_at"][:10] if e["saved_at"] else "")
        esc_src = html.escape(e["source_url"])
        tags_attr = html.escape(",".join(e["tags"]))
        search_blob = html.escape(
            " ".join(
                [e["title_en"], e["title_zh"], e["summary"], e["domain"], e["source_domain"], " ".join(e["tags"])]
            ).lower()
        )
        tag_pills = "".join(
            f'<span class="tag-chip">{html.escape(t)}</span>' for t in e["tags"][:6]
        )
        stats_parts = []
        if e["block_count"]:
            stats_parts.append(f'{e["block_count"]} 段双语')
        if e["glossary_count"]:
            stats_parts.append(f'{e["glossary_count"]} 术语锁定')
        stats_parts.append(f'{e["size_kb"]} KB')
        stats_str = " · ".join(stats_parts)

        zh_line = f'<div class="card-zh"><span class="red-underline">{esc_zh}</span></div>' if esc_zh else ""
        summary_line = f'<p class="card-summary">{esc_summary}</p>' if esc_summary else ""
        src_btn = (
            f'<a class="card-ext" href="{esc_src}" target="_blank" rel="noopener noreferrer" '
            f'title="打开原网页">原网页 ↗</a>'
            if esc_src
            else ""
        )

        cards_html.append(
            f"""
            <article class="card" data-tags="{tags_attr}" data-search="{search_blob}">
              <div class="card-top">
                <span class="source-badge">{esc_domain}</span>
                <span class="card-date">{esc_date}</span>
              </div>
              <a class="card-main-link" href="{esc_path}">
                <h2 class="card-en">{esc_en}</h2>
                {zh_line}
              </a>
              {summary_line}
              <div class="card-tags">{tag_pills}</div>
              <div class="card-footer">
                <span class="card-stats">{stats_str}</span>
                <div class="card-actions">
                  {src_btn}
                  <a class="card-open" href="{esc_path}">阅读双语页 →</a>
                </div>
              </div>
            </article>
            """
        )

    tag_buttons = ['<button type="button" class="filter-btn active" data-tag="">全部</button>']
    for t in all_tags:
        esc_t = html.escape(t)
        tag_buttons.append(f'<button type="button" class="filter-btn" data-tag="{esc_t}">{esc_t}</button>')

    empty_state = (
        '<div class="empty-state">还没有保存任何双语网页。运行 <code>bilingual_web.py publish</code> 添加第一篇。</div>'
        if not entries
        else '<div id="no-match" class="empty-state" style="display:none;">没有找到匹配的双语网页，试试更换关键词或标签。</div>'
    )

    repo_link = (
        f'<a class="header-link" href="{html.escape(repo_url)}" target="_blank" rel="noopener noreferrer">GitHub ↗</a>'
        if repo_url
        else ""
    )

    return f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{html.escape(site_title)}</title>
  <style>
    :root {{
      --bg: #f4f5f7;
      --surface: #ffffff;
      --surface-muted: #eef0f3;
      --border: #dcdfe4;
      --text: #1f242d;
      --text-muted: #5c6573;
      --accent: #0092ca;
      --accent-hover: #0072a0;
      --red-line: #ee1f11;
      --shadow: 0 2px 10px rgba(17, 24, 39, 0.05);
      --shadow-hover: 0 8px 24px rgba(17, 24, 39, 0.10);
    }}
    html.dark {{
      --bg: #111419;
      --surface: #191e26;
      --surface-muted: #232a35;
      --border: #2c3543;
      --text: #e9edf3;
      --text-muted: #9aa5b5;
      --accent: #38bdf8;
      --accent-hover: #7dd3fc;
      --red-line: #f25144;
      --shadow: 0 2px 10px rgba(0, 0, 0, 0.25);
      --shadow-hover: 0 10px 28px rgba(0, 0, 0, 0.40);
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      min-height: 100vh;
      background: var(--bg);
      color: var(--text);
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue",
        "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", "Noto Sans CJK SC", sans-serif;
      line-height: 1.6;
      -webkit-font-smoothing: antialiased;
    }}
    .topbar {{
      position: sticky;
      top: 0;
      z-index: 20;
      background: color-mix(in srgb, var(--surface) 88%, transparent);
      backdrop-filter: blur(10px);
      -webkit-backdrop-filter: blur(10px);
      border-bottom: 1px solid var(--border);
    }}
    .topbar-inner {{
      max-width: 1080px;
      margin: 0 auto;
      padding: 14px 20px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 16px;
    }}
    .brand {{
      display: flex;
      align-items: center;
      gap: 10px;
      text-decoration: none;
      color: var(--text);
    }}
    .brand-mark {{
      width: 32px;
      height: 32px;
      border-radius: 8px;
      background: var(--accent);
      color: #fff;
      display: grid;
      place-items: center;
      font-weight: 800;
      font-size: 14px;
      letter-spacing: -0.5px;
    }}
    .brand-title {{
      font-size: 17px;
      font-weight: 700;
      letter-spacing: -0.2px;
    }}
    .brand-sub {{
      font-size: 12px;
      color: var(--text-muted);
      display: block;
      line-height: 1.2;
    }}
    .topbar-actions {{
      display: flex;
      align-items: center;
      gap: 10px;
    }}
    .header-link, .theme-btn {{
      font-size: 13px;
      font-weight: 600;
      color: var(--text-muted);
      background: var(--surface-muted);
      border: 1px solid var(--border);
      border-radius: 999px;
      padding: 6px 12px;
      text-decoration: none;
      cursor: pointer;
      transition: all 0.15s ease;
    }}
    .header-link:hover, .theme-btn:hover {{
      color: var(--accent);
      border-color: var(--accent);
    }}

    .container {{
      max-width: 1080px;
      margin: 0 auto;
      padding: 28px 20px 64px;
    }}
    .hero {{
      display: flex;
      flex-wrap: wrap;
      align-items: flex-end;
      justify-content: space-between;
      gap: 16px;
      margin-bottom: 22px;
    }}
    .hero h1 {{
      margin: 0 0 6px;
      font-size: 26px;
      line-height: 1.25;
      letter-spacing: -0.3px;
    }}
    .hero p {{
      margin: 0;
      color: var(--text-muted);
      font-size: 14px;
    }}
    .hero-stats {{
      display: flex;
      gap: 10px;
      flex-wrap: wrap;
    }}
    .stat-pill {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 8px 14px;
      font-size: 13px;
      color: var(--text-muted);
    }}
    .stat-pill strong {{
      color: var(--text);
      font-size: 15px;
      margin-right: 4px;
    }}

    .controls {{
      display: flex;
      flex-direction: column;
      gap: 12px;
      margin-bottom: 24px;
    }}
    .search-box {{
      width: 100%;
      padding: 11px 16px;
      font-size: 14px;
      color: var(--text);
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 10px;
      outline: none;
      transition: border-color 0.15s ease, box-shadow 0.15s ease;
    }}
    .search-box:focus {{
      border-color: var(--accent);
      box-shadow: 0 0 0 3px color-mix(in srgb, var(--accent) 18%, transparent);
    }}
    .filters {{
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
    }}
    .filter-btn {{
      font-size: 12.5px;
      font-weight: 600;
      padding: 5px 12px;
      border-radius: 999px;
      border: 1px solid var(--border);
      background: var(--surface);
      color: var(--text-muted);
      cursor: pointer;
      transition: all 0.15s ease;
    }}
    .filter-btn:hover {{ border-color: var(--accent); color: var(--accent); }}
    .filter-btn.active {{
      background: var(--accent);
      border-color: var(--accent);
      color: #fff;
    }}

    .grid {{
      display: grid;
      grid-template-columns: repeat(auto-fill, minmax(380px, 1fr));
      gap: 18px;
    }}
    .card {{
      display: flex;
      flex-direction: column;
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 14px;
      padding: 18px 20px;
      box-shadow: var(--shadow);
      transition: transform 0.18s ease, box-shadow 0.18s ease, border-color 0.18s ease;
    }}
    .card:hover {{
      transform: translateY(-2px);
      box-shadow: var(--shadow-hover);
      border-color: color-mix(in srgb, var(--accent) 50%, var(--border));
    }}
    .card-top {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      margin-bottom: 10px;
      font-size: 12px;
    }}
    .source-badge {{
      background: var(--surface-muted);
      color: var(--text-muted);
      padding: 2px 9px;
      border-radius: 999px;
      font-weight: 600;
      max-width: 70%;
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
    }}
    .card-date {{ color: var(--text-muted); font-variant-numeric: tabular-nums; }}
    .card-main-link {{
      text-decoration: none;
      color: inherit;
      display: block;
      margin-bottom: 10px;
    }}
    .card-en {{
      margin: 0 0 6px;
      font-size: 17px;
      font-weight: 700;
      line-height: 1.35;
      color: var(--text);
    }}
    .card-main-link:hover .card-en {{ color: var(--accent); }}
    .card-zh {{
      font-size: 14.5px;
      font-weight: 600;
      line-height: 1.55;
      color: var(--text);
    }}
    .red-underline {{
      border-bottom: 1.5px solid var(--red-line);
      padding-bottom: 2px;
      -webkit-box-decoration-break: clone;
      box-decoration-break: clone;
    }}
    .card-summary {{
      margin: 4px 0 14px;
      font-size: 13.5px;
      color: var(--text-muted);
      line-height: 1.6;
      display: -webkit-box;
      -webkit-line-clamp: 3;
      -webkit-box-orient: vertical;
      overflow: hidden;
      flex: 1;
    }}
    .card-tags {{
      display: flex;
      flex-wrap: wrap;
      gap: 6px;
      margin-bottom: 14px;
    }}
    .tag-chip {{
      font-size: 11.5px;
      padding: 2px 8px;
      border-radius: 6px;
      background: var(--surface-muted);
      color: var(--text-muted);
    }}
    .card-footer {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
      padding-top: 12px;
      border-top: 1px solid var(--border);
      font-size: 12px;
    }}
    .card-stats {{ color: var(--text-muted); }}
    .card-actions {{
      display: flex;
      align-items: center;
      gap: 10px;
      white-space: nowrap;
    }}
    .card-ext {{
      color: var(--text-muted);
      text-decoration: none;
      font-weight: 500;
    }}
    .card-ext:hover {{ color: var(--accent); text-decoration: underline; }}
    .card-open {{
      color: var(--accent);
      text-decoration: none;
      font-weight: 700;
    }}
    .card-open:hover {{ color: var(--accent-hover); text-decoration: underline; }}

    .empty-state {{
      text-align: center;
      padding: 48px 20px;
      color: var(--text-muted);
      background: var(--surface);
      border: 1px dashed var(--border);
      border-radius: 14px;
      font-size: 14px;
    }}
    @media (max-width: 600px) {{
      .grid {{ grid-template-columns: 1fr; }}
      .hero h1 {{ font-size: 22px; }}
      .brand-sub {{ display: none; }}
    }}
  </style>
</head>
<body>
  <header class="topbar">
    <div class="topbar-inner">
      <a class="brand" href="./">
        <span class="brand-mark">双语</span>
        <span>
          <span class="brand-title">{html.escape(site_title)}</span>
          <span class="brand-sub">SingleFile 完整原貌 · 全文术语锁定 · 沉浸式红线对照</span>
        </span>
      </a>
      <div class="topbar-actions">
        <button id="theme-toggle" class="theme-btn" type="button" title="切换浅色/深色模式">浅色 / 深色</button>
        {repo_link}
      </div>
    </div>
  </header>

  <main class="container">
    <section class="hero">
      <div>
        <h1>双语网页归档书库</h1>
        <p>保留原网页排版、数学公式与代码高亮的离线单文件双语精译合集。</p>
      </div>
      <div class="hero-stats">
        <div class="stat-pill"><strong>{len(entries)}</strong>篇已归档</div>
        <div class="stat-pill"><strong>{total_blocks}</strong>段双语精译</div>
      </div>
    </section>

    <section class="controls">
      <input id="search-input" class="search-box" type="search" placeholder="搜索中英文标题、摘要、域名或标签…" aria-label="搜索双语网页" />
      <div class="filters" id="tag-filters">
        {"".join(tag_buttons)}
      </div>
    </section>

    <section class="grid" id="cards-grid">
      {"".join(cards_html)}
    </section>
    {empty_state}
  </main>

  <script>
    window.__PAGES__ = {entries_json};
    (function () {{
      var root = document.documentElement;
      var saved = localStorage.getItem('web-translate-theme');
      if (saved === 'dark' || (!saved && window.matchMedia('(prefers-color-scheme: dark)').matches)) {{
        root.classList.add('dark');
      }}
      var themeBtn = document.getElementById('theme-toggle');
      if (themeBtn) {{
        themeBtn.addEventListener('click', function () {{
          var isDark = root.classList.toggle('dark');
          localStorage.setItem('web-translate-theme', isDark ? 'dark' : 'light');
        }});
      }}

      var searchInput = document.getElementById('search-input');
      var filterBtns = document.querySelectorAll('.filter-btn');
      var cards = document.querySelectorAll('.card');
      var noMatch = document.getElementById('no-match');
      var activeTag = '';

      function applyFilters() {{
        var q = (searchInput.value || '').trim().toLowerCase();
        var visible = 0;
        cards.forEach(function (card) {{
          var tags = (card.getAttribute('data-tags') || '').split(',').filter(Boolean);
          var blob = card.getAttribute('data-search') || '';
          var matchTag = !activeTag || tags.indexOf(activeTag) !== -1;
          var matchQ = !q || blob.indexOf(q) !== -1;
          var show = matchTag && matchQ;
          card.style.display = show ? '' : 'none';
          if (show) visible++;
        }});
        if (noMatch) noMatch.style.display = visible === 0 && cards.length > 0 ? '' : 'none';
      }}

      if (searchInput) searchInput.addEventListener('input', applyFilters);
      filterBtns.forEach(function (btn) {{
        btn.addEventListener('click', function () {{
          activeTag = btn.getAttribute('data-tag') || '';
          filterBtns.forEach(function (b) {{ b.classList.toggle('active', b === btn); }});
          applyFilters();
        }});
      }});
    }})();
  </script>
</body>
</html>
"""


def build_site(
    pages_dir: Path,
    output_dir: Path,
    repo_url: str = "",
    site_title: str = "Web-Translate 双语网页书库",
) -> dict[str, Any]:
    entries = load_pages(pages_dir)

    if output_dir.exists():
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    out_pages_dir = output_dir / "pages"
    out_pages_dir.mkdir(parents=True, exist_ok=True)

    for entry in entries:
        src_dir = pages_dir / entry["slug"]
        dst_dir = out_pages_dir / entry["slug"]
        dst_dir.mkdir(parents=True, exist_ok=True)

        # Copy all files in the page directory and inject library back-link into index.html
        for item in src_dir.iterdir():
            if item.is_file():
                if item.name == "index.html":
                    raw = item.read_text(encoding="utf-8")
                    patched = inject_library_link(raw, back_href="../../index.html")
                    (dst_dir / "index.html").write_text(patched, encoding="utf-8")
                else:
                    shutil.copy2(item, dst_dir / item.name)

    index_html = render_index_html(entries, repo_url=repo_url, site_title=site_title)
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
    parser.add_argument("--repo-url", default="", help="GitHub repository URL shown in header")
    parser.add_argument("--title", default="Web-Translate 双语网页书库", help="Site title")
    args = parser.parse_args()

    result = build_site(
        pages_dir=Path(args.pages_dir).resolve(),
        output_dir=Path(args.output_dir).resolve(),
        repo_url=args.repo_url,
        site_title=args.title,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

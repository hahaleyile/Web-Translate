#!/usr/bin/env python3
"""
Reusable single-file-cli bilingual webpage translation pipeline.

Subcommands:
  capture        Capture any URL into a clean, self-contained single HTML via single-file-cli.
  extract        Detect main content, mark translatable blocks, and export structured JSON.
  plan-context   (Pass 1) Read full article via API to build summary, domain, tone, and glossary.
  translate-api  (Pass 1+2) Context-aware batch translation with full-doc/summary, glossary,
                 and prev/next sliding windows via any OpenAI-compatible API.
  audit          (Pass 3) Verify placeholder/link integrity and glossary consistency.
  inject         Inject Immersive-Translate-style bilingual HTML + floating reader controls.
  verify         Verify translation coverage, offline self-containment, audit, and rendering.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup, Comment, NavigableString, Tag

SCRIPT_DIR = Path(__file__).resolve().parent
WORKFLOW_ROOT = SCRIPT_DIR.parent
WRAPPER_JS = SCRIPT_DIR / "single-file-wrapper.mjs"

# Candidate selectors for main content, in priority order (more specific first)
CONTENT_SELECTORS = [
    "article .page__content",
    "article .post-content",
    "article .entry-content",
    "article .article-content",
    "article .post-body",
    "article .prose",
    "article [itemprop='articleBody']",
    "article [itemprop='text']",
    "main .markdown-body",
    ".markdown-body",
    "[itemprop='articleBody']",
    "article",
    "main",
    "[role='main']",
    "#article",
    "#main-content",
    "#content",
    ".post-content",
    ".entry-content",
    ".article-body",
]

# Elements whose entire subtree should never be translated
SKIP_ANCESTOR_TAGS = {
    "pre",
    "code",
    "script",
    "style",
    "noscript",
    "template",
    "svg",
    "math",
    "nav",
    "aside",
    "form",
    "button",
    "select",
    "textarea",
    "iframe",
    "canvas",
    "audio",
    "video",
    "header",
    "footer",
}

# Class/ID substrings that indicate non-main chrome (unless explicitly footnotes)
CHROME_PATTERNS = re.compile(
    r"(?:^|[\s_-])("
    r"sidebar|navbar|masthead|menu|breadcrumb|pagination|pager|"
    r"share|social|related|recommend|newsletter|subscribe|signup|"
    r"cookie|banner|advert|sponsor|promo|comment|disqus|utterances|giscus|"
    r"toc|table-of-contents|page__meta|post-meta|entry-meta|byline|"
    r"taxonomy|tags|categories|author-bio|author__urls|skip-links|sr-only|visually-hidden|"
    r"katex-display|MathJax_Display|highlight|codehilite|copy-button"
    r")(?:$|[\s_-])",
    re.IGNORECASE,
)

FOOTNOTE_PATTERNS = re.compile(
    r"(?:footnote|endnote|doc-endnotes|doc-endnote)", re.IGNORECASE
)

BLOCK_TAGS = {
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "p",
    "li",
    "figcaption",
    "dt",
    "dd",
    "td",
    "th",
    "blockquote",
}

NESTED_BLOCK_TAGS = {
    "p",
    "div",
    "blockquote",
    "ul",
    "ol",
    "table",
    "pre",
    "figure",
    "section",
    "article",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
}

OPAQUE_INLINE_TAGS = {"svg", "math", "img", "picture", "mjx-container"}
OPAQUE_INLINE_CLASSES = {"katex", "MathJax", "math", "mjx-chtml"}

DATE_ONLY_RE = re.compile(
    r"^(?:updated|published|posted|date)?\s*:?\s*"
    r"(?:\d{4}[-/年.]\d{1,2}[-/月.]\d{1,2}日?|"
    r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?\s+\d{1,2},?\s+\d{4})$",
    re.IGNORECASE,
)

URL_ONLY_RE = re.compile(r"^https?://\S+$", re.IGNORECASE)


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
    if args.wait_delay:
        cmd.append(f"--browser-wait-delay={args.wait_delay}")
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
    run_cwd = str(WORKFLOW_ROOT) if (WORKFLOW_ROOT / "node_modules").exists() else None
    proc = subprocess.run(cmd, cwd=run_cwd, env=env)
    if proc.returncode != 0 or not out_path.exists():
        raise SystemExit(f"[capture] single-file-cli failed with exit code {proc.returncode}")

    size_kb = out_path.stat().st_size / 1024
    print(f"[capture] Saved {out_path} ({size_kb:.1f} KB)", file=sys.stderr)


def detect_source_url(soup: BeautifulSoup, fallback: str = "") -> str:
    if fallback:
        return fallback
    canonical = soup.find("link", rel=lambda v: v and "canonical" in (v if isinstance(v, list) else [v]))
    if canonical and canonical.get("href"):
        return str(canonical["href"])
    og = soup.find("meta", attrs={"property": "og:url"})
    if og and og.get("content"):
        return str(og["content"])
    for comment in soup.find_all(string=lambda t: isinstance(t, Comment)):
        m = re.search(r"url:\s*(https?://\S+)", str(comment))
        if m:
            return m.group(1).strip()
    return ""


def is_footnote_node(tag: Tag) -> bool:
    role = tag.get("role", "")
    cls = " ".join(tag.get("class", []))
    tid = tag.get("id", "")
    return bool(FOOTNOTE_PATTERNS.search(f"{role} {cls} {tid}"))


def is_chrome_node(tag: Tag) -> bool:
    if is_footnote_node(tag):
        return False
    cls = " ".join(tag.get("class", []))
    tid = tag.get("id", "")
    role = tag.get("role", "")
    if role in {"navigation", "banner", "complementary", "contentinfo", "search"}:
        return True
    if CHROME_PATTERNS.search(f"{cls} {tid}"):
        return True
    return False


def has_skipped_ancestor(tag: Tag, stop_at: Tag | None = None) -> bool:
    cur = tag.parent
    while isinstance(cur, Tag) and cur is not stop_at:
        if cur.name in SKIP_ANCESTOR_TAGS:
            # Allow article > header only for h1 handled separately
            return True
        if is_chrome_node(cur):
            return True
        cur = cur.parent
    return False


def visible_prose_len(tag: Tag) -> int:
    total = 0
    for p in tag.find_all(["p", "li", "blockquote", "h1", "h2", "h3"]):
        if has_skipped_ancestor(p, stop_at=tag):
            continue
        txt = p.get_text(" ", strip=True)
        if len(txt) >= 20:
            total += len(txt)
    return total


def detect_main_containers(
    soup: BeautifulSoup, explicit_selector: str | None
) -> tuple[list[Tag], str]:
    if explicit_selector:
        found = soup.select(explicit_selector)
        if not found:
            raise SystemExit(f"[extract] Selector matched nothing: {explicit_selector}")
        return found, explicit_selector

    # Multi-container Q&A sites (Stack Exchange / Stack Overflow / MathOverflow)
    if soup.select_one("#question .s-prose"):
        se_nodes = soup.select("#question-header h1, #question .s-prose, #answers .answer .s-prose")
        if se_nodes:
            return se_nodes, "stackexchange-qa"

    best_tag: Tag | None = None
    best_sel = ""
    best_score = 0

    for sel in CONTENT_SELECTORS:
        for candidate in soup.select(sel):
            score = visible_prose_len(candidate)
            if score >= 150:
                return [candidate], sel
            if score > best_score:
                best_score = score
                best_tag = candidate
                best_sel = sel

    if best_tag is not None and best_score > 0:
        return [best_tag], best_sel

    # Fallback: density score across div/section
    body = soup.body or soup
    candidates = body.find_all(["section", "div"])
    scored: list[tuple[float, Tag]] = []
    for cand in candidates:
        if is_chrome_node(cand) or has_skipped_ancestor(cand, stop_at=body):
            continue
        p_texts = [len(p.get_text(" ", strip=True)) for p in cand.find_all("p", recursive=True)]
        prose = sum(t for t in p_texts if t >= 25)
        if prose < 150:
            continue
        link_text = sum(len(a.get_text(" ", strip=True)) for a in cand.find_all("a", recursive=True))
        link_ratio = link_text / max(prose, 1)
        if link_ratio > 0.65:
            continue
        depth_bonus = len(list(cand.parents)) * 12
        scored.append((prose * (1.0 - 0.5 * link_ratio) + depth_bonus, cand))

    if scored:
        scored.sort(key=lambda x: x[0], reverse=True)
        return [scored[0][1]], "auto-density"

    return [body], "body"


def find_primary_title_h1(soup: BeautifulSoup, main_container: Tag) -> Tag | None:
    """Find the article's primary H1 inside main_container (including article > header) or its parent article/main."""
    for h1 in main_container.find_all("h1"):
        if not is_chrome_node(h1):
            return h1
    for ancestor in [main_container.parent, main_container.parent.parent if main_container.parent else None]:
        if not isinstance(ancestor, Tag):
            continue
        if ancestor.name in {"article", "main"} or ancestor.get("role") == "main":
            h1 = ancestor.find("h1")
            if h1 and not is_chrome_node(h1):
                return h1
    h1s = [
        h
        for h in soup.find_all("h1")
        if not any(
            isinstance(p, Tag) and (p.name == "nav" or is_chrome_node(p))
            for p in h.parents
        )
    ]
    return h1s[0] if len(h1s) == 1 else None


def is_opaque_inline(node: Tag) -> bool:
    if node.name in OPAQUE_INLINE_TAGS:
        return True
    classes = set(node.get("class", []))
    if classes & OPAQUE_INLINE_CLASSES:
        return True
    if node.name == "code" and len(node.get_text()) > 60:
        return True
    return False


def serialize_inline_for_translation(
    nodes: list[Any],
) -> tuple[str, dict[str, str], list[dict[str, Any]]]:
    """
    Produce compact, LLM-friendly inline HTML while preserving:
      - opaque inline elements (KaTeX, SVG, MathML, images, long code) as [[KEEP_i]]
      - links as <a data-l="j">text</a> with original attrs stored in links[j]
      - simple semantic tags (em, strong, b, i, code, sup, sub, kbd, mark, abbr, del, ins)
    """
    preserved: dict[str, str] = {}
    links: list[dict[str, Any]] = []

    def walk(node: Any) -> str:
        if isinstance(node, Comment):
            return ""
        if isinstance(node, NavigableString):
            return str(node)
        if not isinstance(node, Tag):
            return ""

        if node.name in {"script", "style", "noscript"}:
            return ""

        if is_opaque_inline(node):
            token = f"[[KEEP_{len(preserved)}]]"
            preserved[token] = str(node)
            return token

        # Footnote superscripts & reversefootnote links: keep opaque so anchors stay intact!
        if node.name == "sup" and (
            node.get("role") == "doc-noteref"
            or node.find("a", class_=lambda c: c and "footnote" in c)
            or (node.get("id", "").startswith("fnref"))
        ):
            clone = BeautifulSoup(str(node), "lxml").find("sup")
            if clone and clone.has_attr("id"):
                del clone["id"]
            token = f"[[KEEP_{len(preserved)}]]"
            preserved[token] = str(clone)
            return token

        if node.name == "a" and (
            "reversefootnote" in node.get("class", [])
            or node.get("role") == "doc-backlink"
        ):
            token = f"[[KEEP_{len(preserved)}]]"
            preserved[token] = str(node)
            return token

        inner = "".join(walk(child) for child in node.children)

        if node.name == "a":
            idx = len(links)
            attrs = {}
            for k in ("href", "title", "class", "rel"):
                if node.has_attr(k):
                    attrs[k] = node[k]
            links.append(attrs)
            return f'<a data-l="{idx}">{inner}</a>'

        if node.name in {"em", "strong", "b", "i", "u", "code", "sup", "sub", "kbd", "mark", "del", "ins", "abbr", "cite", "q"}:
            return f"<{node.name}>{inner}</{node.name}>"

        if node.name == "br":
            return "<br>"

        return inner

    html_out = "".join(walk(n) for n in nodes).strip()
    return html_out, preserved, links


def extract_clean_plain_text(nodes: list[Any]) -> str:
    """Extract clean readable text without duplicating hidden <script type='math/tex'> or <style> contents."""
    parts: list[str] = []

    def walk(node: Any) -> None:
        if isinstance(node, Comment):
            return
        if isinstance(node, NavigableString):
            parts.append(str(node))
            return
        if not isinstance(node, Tag):
            return
        if node.name in {"script", "style", "noscript"}:
            return
        if "MathJax_Preview" in (node.get("class") or []):
            return
        for child in node.children:
            walk(child)

    for n in nodes:
        walk(n)
    return re.sub(r"\s+", " ", "".join(parts)).strip()


def is_meaningful_text(text: str) -> bool:
    cleaned = re.sub(r"\s+", " ", text).strip()
    if len(cleaned) < 2:
        return False
    stripped = re.sub(r"[\d\s↩†‡*•·—–\-.,:;!?()\[\]{}\"'“”‘’/\\|]+", "", cleaned)
    if len(stripped) < 2:
        return False
    if DATE_ONLY_RE.match(cleaned):
        return False
    if URL_ONLY_RE.match(cleaned):
        return False
    return True


def collect_translatable_blocks(
    soup: BeautifulSoup, main_containers: list[Tag], include_h1: bool = True
) -> list[tuple[Tag, bool]]:
    """
    Returns list of (tag, inline_prefix_only) tuples in document order.
    inline_prefix_only=True means `tag` is e.g. an <li> that has leading inline text
    followed by a nested <ul>/<ol>.
    """
    results: list[tuple[Tag, bool]] = []
    seen: set[int] = set()

    has_direct_h1 = any(c.name == "h1" for c in main_containers)
    if include_h1 and not has_direct_h1 and main_containers:
        title_h1 = find_primary_title_h1(soup, main_containers[0])
        if title_h1 is not None:
            txt = title_h1.get_text(" ", strip=True)
            if is_meaningful_text(txt):
                results.append((title_h1, False))
                seen.add(id(title_h1))

    for main_container in main_containers:
        if main_container.name in BLOCK_TAGS:
            if id(main_container) not in seen and is_meaningful_text(main_container.get_text(" ", strip=True)):
                results.append((main_container, False))
                seen.add(id(main_container))
            continue

        for el in main_container.find_all(list(BLOCK_TAGS)):
            if id(el) in seen:
                continue
            if is_chrome_node(el) or has_skipped_ancestor(el, stop_at=main_container):
                continue

            ancestor_claimed = False
            cur = el.parent
            while isinstance(cur, Tag) and cur is not main_container:
                if id(cur) in seen and cur.name not in {"li", "blockquote"}:
                    ancestor_claimed = True
                    break
                cur = cur.parent
            if ancestor_claimed:
                continue

            if el.name == "blockquote":
                if el.find(list(NESTED_BLOCK_TAGS)):
                    continue
                txt = el.get_text(" ", strip=True)
                if is_meaningful_text(txt):
                    results.append((el, False))
                    seen.add(id(el))
                continue

            if el.name in {"li", "td", "th", "dd", "figcaption"}:
                direct_block_children = [
                    c for c in el.children if isinstance(c, Tag) and c.name in NESTED_BLOCK_TAGS
                ]
                if direct_block_children:
                    leading_nodes = []
                    for c in el.children:
                        if isinstance(c, Tag) and c.name in NESTED_BLOCK_TAGS:
                            break
                        leading_nodes.append(c)
                    leading_text = extract_clean_plain_text(leading_nodes)
                    if is_meaningful_text(leading_text):
                        results.append((el, True))
                        seen.add(id(el))
                    continue

            txt = extract_clean_plain_text(list(el.children))
            if not is_meaningful_text(txt):
                continue

            results.append((el, False))
            seen.add(id(el))

    return results


def cmd_extract(args: argparse.Namespace) -> None:
    in_path = Path(args.input).resolve()
    html = in_path.read_text(encoding="utf-8")
    soup = BeautifulSoup(html, "lxml")

    source_url = detect_source_url(soup, fallback=args.source_url or "")
    page_title = soup.title.get_text(" ", strip=True) if soup.title else ""

    main_containers, matched_selector = detect_main_containers(soup, args.selector)
    selected = collect_translatable_blocks(
        soup, main_containers, include_h1=not args.no_title
    )

    blocks_data: list[dict[str, Any]] = []
    for idx, (tag, prefix_only) in enumerate(selected, start=1):
        bid = f"b{idx:03d}"
        tag["data-bi-id"] = bid
        if prefix_only:
            tag["data-bi-prefix"] = "1"
            inline_nodes = []
            for c in tag.children:
                if isinstance(c, Tag) and c.name in NESTED_BLOCK_TAGS:
                    break
                inline_nodes.append(c)
        else:
            inline_nodes = list(tag.children)

        source_html, preserved, links = serialize_inline_for_translation(inline_nodes)
        source_text = extract_clean_plain_text(inline_nodes)

        in_blockquote = any(
            isinstance(p, Tag) and p.name == "blockquote" for p in tag.parents
        )
        in_footnote = any(
            isinstance(p, Tag) and is_footnote_node(p) for p in [tag, *tag.parents]
        )

        entry: dict[str, Any] = {
            "id": bid,
            "tag": tag.name,
            "in_blockquote": in_blockquote,
            "in_footnote": in_footnote,
            "source_text": source_text,
            "source_html": source_html,
            "translation_html": "",
        }
        if preserved:
            entry["preserved_inline"] = preserved
        if links:
            entry["links"] = links
        blocks_data.append(entry)

    total_chars = sum(len(b["source_text"]) for b in blocks_data)
    context = default_translation_context()
    if getattr(args, "glossary", None):
        context = merge_translation_context(context, load_custom_glossary(args.glossary))

    out_json = Path(args.output).resolve()
    out_json.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "source_url": source_url,
        "page_title": page_title,
        "container_selector": matched_selector,
        "block_count": len(blocks_data),
        "total_chars": total_chars,
        "translation_context": context,
        "blocks": blocks_data,
    }
    out_json.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    marked_path = (
        Path(args.marked_html).resolve()
        if args.marked_html
        else out_json.with_suffix(".marked.html")
    )
    marked_path.write_text(str(soup), encoding="utf-8")

    print(
        f"[extract] Matched '{matched_selector}', extracted {len(blocks_data)} blocks "
        f"({total_chars} chars) -> {out_json}",
        file=sys.stderr,
    )
    print(f"[extract] Marked HTML written -> {marked_path}", file=sys.stderr)


# ==========================================================================
# Full-Document Context Planning, Context-Aware Translation & Glossary Audit
# ==========================================================================

def default_translation_context() -> dict[str, Any]:
    return {
        "domain": "",
        "tone": "",
        "summary": "",
        "glossary": {},
        "keep_english": [],
        "notes": "",
    }


def load_custom_glossary(path: str) -> dict[str, Any]:
    """
    Accepts either:
      1) A rich context JSON with optional keys: domain, tone, summary, glossary, keep_english, notes
      2) A flat key->value dictionary: {"deep embedding": "深层嵌入", "AST": "AST"}
    """
    raw = json.loads(Path(path).resolve().read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise SystemExit(f"[glossary] Expected a JSON object in {path}")

    rich_keys = {"domain", "tone", "summary", "glossary", "keep_english", "notes"}
    if set(raw.keys()) & rich_keys and (
        isinstance(raw.get("glossary"), dict)
        or isinstance(raw.get("keep_english"), list)
        or isinstance(raw.get("summary"), str)
    ):
        ctx = default_translation_context()
        for k in ("domain", "tone", "summary", "notes"):
            if isinstance(raw.get(k), str):
                ctx[k] = raw[k].strip()
        if isinstance(raw.get("glossary"), dict):
            ctx["glossary"] = {
                str(k).strip(): str(v).strip()
                for k, v in raw["glossary"].items()
                if str(k).strip() and str(v).strip()
            }
        if isinstance(raw.get("keep_english"), list):
            ctx["keep_english"] = [str(x).strip() for x in raw["keep_english"] if str(x).strip()]
        return ctx

    # Flat {"term": "translation"} dictionary
    ctx = default_translation_context()
    for k, v in raw.items():
        ks, vs = str(k).strip(), str(v).strip()
        if not ks or not vs:
            continue
        if ks.lower() == vs.lower():
            ctx["keep_english"].append(ks)
        else:
            ctx["glossary"][ks] = vs
    return ctx


def merge_translation_context(
    base: dict[str, Any] | None, override: dict[str, Any] | None
) -> dict[str, Any]:
    merged = default_translation_context()
    for src in (base or {}, override or {}):
        for k in ("domain", "tone", "summary", "notes"):
            val = str(src.get(k, "") or "").strip()
            if val:
                merged[k] = val

    # Case-insensitive dedup on glossary keys, letting override win
    gloss_by_lower: dict[str, tuple[str, str]] = {}
    for src in (base or {}, override or {}):
        for k, v in (src.get("glossary") or {}).items():
            ks, vs = str(k).strip(), str(v).strip()
            if ks and vs:
                gloss_by_lower[ks.lower()] = (ks, vs)
    merged["glossary"] = {k: v for k, v in gloss_by_lower.values()}

    keep_by_lower: dict[str, str] = {}
    for src in (base or {}, override or {}):
        for term in src.get("keep_english") or []:
            ts = str(term).strip()
            if ts and ts.lower() not in gloss_by_lower:
                keep_by_lower[ts.lower()] = ts
    merged["keep_english"] = list(keep_by_lower.values())
    return merged


def build_document_plain_text(data: dict[str, Any]) -> str:
    parts: list[str] = []
    for b in data.get("blocks", []):
        txt = b.get("source_text", "").strip()
        if not txt:
            continue
        tag = b.get("tag", "p")
        if tag in {"h1", "h2", "h3", "h4", "h5", "h6"}:
            level = int(tag[1])
            parts.append(f"{'#' * level} {txt}")
        elif b.get("in_blockquote"):
            parts.append(f"> {txt}")
        elif b.get("in_footnote"):
            parts.append(f"[Footnote] {txt}")
        else:
            parts.append(txt)
    return "\n\n".join(parts)


def build_headings_outline(blocks: list[dict[str, Any]]) -> list[str]:
    outline: list[str] = []
    for b in blocks:
        tag = b.get("tag", "")
        if tag in {"h1", "h2", "h3", "h4"}:
            outline.append(f"{'#' * int(tag[1])} {b.get('source_text', '').strip()}")
    return outline


def sample_text_for_planning(data: dict[str, Any], max_chars: int = 40000) -> str:
    full_text = build_document_plain_text(data)
    if len(full_text) <= max_chars:
        return full_text

    outline = build_headings_outline(data.get("blocks", []))
    head_budget = int(max_chars * 0.45)
    mid_budget = int(max_chars * 0.35)
    tail_budget = max_chars - head_budget - mid_budget

    mid_start = max(head_budget, (len(full_text) - mid_budget) // 2)
    sections = []
    if outline:
        sections.append("## Document Headings Outline\n" + "\n".join(outline))
    sections.append("## Document Opening\n" + full_text[:head_budget])
    sections.append("## Document Middle Excerpt\n" + full_text[mid_start : mid_start + mid_budget])
    sections.append("## Document Closing\n" + full_text[-tail_budget:])
    return "\n\n---\n\n".join(sections)


def parse_json_response(content: str) -> dict[str, Any]:
    text = content.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    return json.loads(text)


def call_openai_json(
    base_url: str,
    api_key: str,
    model: str,
    messages: list[dict[str, str]],
    temperature: float = 0.2,
    timeout: int = 120,
) -> dict[str, Any]:
    body = {
        "model": model,
        "temperature": temperature,
        "response_format": {"type": "json_object"},
        "messages": messages,
    }
    req = urllib.request.Request(
        f"{base_url}/chat/completions",
        data=json.dumps(body).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            resp_json = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        err_body = e.read().decode("utf-8", errors="replace")
        raise SystemExit(f"[api] HTTP {e.code}: {err_body}")

    content = resp_json["choices"][0]["message"]["content"]
    return parse_json_response(content)


def build_plan_context_messages(
    data: dict[str, Any], target_lang: str, max_chars: int = 40000
) -> list[dict[str, str]]:
    sampled = sample_text_for_planning(data, max_chars=max_chars)
    system_prompt = (
        f"You are a senior technical editor preparing a translation brief and terminology "
        f"glossary for translating an entire article into idiomatic {target_lang}.\n"
        "Read the full article carefully and return ONLY valid JSON with this exact schema:\n"
        "{\n"
        '  "domain": "Specific subject domain (e.g. Programming Languages / Compilers)",\n'
        '  "tone": "Author register and tone guidelines for the translator",\n'
        '  "summary": "200-350 character summary in the target language covering the thesis and argument flow",\n'
        '  "glossary": {"source term": "canonical target translation"},\n'
        '  "keep_english": ["Acronyms, language/tool names, or code tokens that must stay in English"],\n'
        '  "notes": "Specific translation conventions (person names, recurring metaphors, caveats)"\n'
        "}\n"
        "Rules for glossary:\n"
        "- Include 8-35 high-value technical terms, recurring domain phrases, and person/entity names.\n"
        "- Use exact canonical singular/base forms so terms remain consistent across the whole document.\n"
        "- Do NOT list trivial everyday words.\n"
        "- Put acronyms/code identifiers that should remain untranslated (e.g. AST, EDSL, API, HEAD) in keep_english."
    )
    user_payload = {
        "page_title": data.get("page_title", ""),
        "source_url": data.get("source_url", ""),
        "article_text": sampled,
    }
    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
    ]


def build_batch_system_prompt(
    data: dict[str, Any], target_lang: str, full_context_max_chars: int = 16000
) -> str:
    """
    Build a deterministic, immutable system prompt shared across all batches of an
    article so OpenAI/Anthropic/DeepSeek/Gemini prompt caching hits on batches 2..N.
    """
    ctx = merge_translation_context(default_translation_context(), data.get("translation_context"))
    full_text = build_document_plain_text(data)
    include_full = len(full_text) <= full_context_max_chars

    lines = [
        f"You are an expert technical translator translating web article blocks into fluent, idiomatic {target_lang}.",
        "",
        "## Strict Formatting & Markup Rules",
        '1. Preserve ALL inline HTML tags verbatim: <a data-l="N">...</a> (translate the anchor text inside while keeping the exact data-l index), <em>, <strong>, <code>, <sup>, <sub>, <kbd>, <br>.',
        "2. Preserve EVERY [[KEEP_N]] placeholder verbatim in its natural position (do not translate, drop, or alter brackets/numbers).",
        "3. Translate ONLY the items in `blocks_to_translate`. Never translate `previous_context` or `upcoming_context` (they are read-only continuity references).",
        '4. Return ONLY valid JSON: {"translations": [{"id": "b001", "translation_html": "..."}]}.',
    ]

    if ctx["domain"] or ctx["tone"] or ctx["summary"] or ctx["notes"]:
        lines.append("")
        lines.append("## Global Document Context")
        if data.get("page_title"):
            lines.append(f"- Title: {data['page_title']}")
        if ctx["domain"]:
            lines.append(f"- Domain: {ctx['domain']}")
        if ctx["tone"]:
            lines.append(f"- Tone & Style: {ctx['tone']}")
        if ctx["summary"]:
            lines.append(f"- Full-Article Summary: {ctx['summary']}")
        if ctx["notes"]:
            lines.append(f"- Translation Notes: {ctx['notes']}")

    if ctx["glossary"]:
        lines.append("")
        lines.append("## Mandatory Terminology Glossary (Follow Strictly for Consistency)")
        for term, target in ctx["glossary"].items():
            lines.append(f"- {term} => {target}")

    if ctx["keep_english"]:
        lines.append("")
        lines.append("## Terms to Keep Untranslated in English")
        lines.append("- " + ", ".join(ctx["keep_english"]))

    if include_full and full_text:
        lines.append("")
        lines.append("## Complete Article Reference (Read-Only Full Context)")
        lines.append(full_text)
    else:
        outline = build_headings_outline(data.get("blocks", []))
        if outline:
            lines.append("")
            lines.append("## Document Section Outline (Read-Only)")
            lines.extend(outline)

    return "\n".join(lines)


def find_active_section_heading(blocks: list[dict[str, Any]], start_idx: int) -> str:
    for i in range(start_idx - 1, -1, -1):
        if blocks[i].get("tag") in {"h1", "h2", "h3", "h4"}:
            return blocks[i].get("source_text", "").strip()
    return ""


def build_batch_user_payload(
    blocks: list[dict[str, Any]],
    start: int,
    batch_size: int,
    prev_window: int = 3,
    next_window: int = 2,
) -> dict[str, Any]:
    end = min(start + batch_size, len(blocks))
    todo = [b for b in blocks[start:end] if not b.get("translation_html")]

    prev_slice = blocks[max(0, start - prev_window) : start]
    next_slice = blocks[end : min(len(blocks), end + next_window)]

    payload: dict[str, Any] = {}
    section = find_active_section_heading(blocks, start)
    if section:
        payload["current_section"] = section

    if prev_slice:
        payload["previous_context"] = [
            {
                "id": b["id"],
                "source_text": b["source_text"],
                "translation_html": b.get("translation_html", ""),
            }
            for b in prev_slice
        ]

    payload["blocks_to_translate"] = [
        {
            "id": b["id"],
            "tag": b["tag"],
            "in_blockquote": b.get("in_blockquote", False),
            "in_footnote": b.get("in_footnote", False),
            "html": b["source_html"],
        }
        for b in todo
    ]

    if next_slice:
        payload["upcoming_context"] = [
            {"id": b["id"], "source_text": b["source_text"]}
            for b in next_slice
        ]

    return payload


def compile_term_pattern(term: str) -> re.Pattern[str]:
    escaped = re.escape(term.strip())
    # Allow simple English plural suffix (s/es) when term ends in ASCII letter
    plural = r"(?:e?s)?" if re.search(r"[A-Za-z]$", term.strip()) else ""
    left = r"(?<![A-Za-z0-9_])" if re.match(r"^[A-Za-z0-9_]", term.strip()) else ""
    right = r"(?![A-Za-z0-9_])" if re.search(r"[A-Za-z0-9_]$", term.strip()) else ""
    return re.compile(f"{left}{escaped}{plural}{right}", re.IGNORECASE)


def strip_html_tags(html: str) -> str:
    return BeautifulSoup(f"<span>{html}</span>", "lxml").get_text(" ", strip=True)


def run_audit(
    data: dict[str, Any], custom_glossary_path: str | None = None
) -> dict[str, Any]:
    ctx = merge_translation_context(
        data.get("translation_context"),
        load_custom_glossary(custom_glossary_path) if custom_glossary_path else None,
    )
    blocks = data.get("blocks", [])

    # Sort glossary longest-first so longer compound terms mask shorter sub-terms
    glossary_items = sorted(ctx["glossary"].items(), key=lambda kv: len(kv[0]), reverse=True)
    glossary_patterns = [(term, target, compile_term_pattern(term)) for term, target in glossary_items]
    keep_items = sorted(ctx["keep_english"], key=len, reverse=True)
    keep_patterns = [(term, compile_term_pattern(term)) for term in keep_items]

    untranslated: list[str] = []
    missing_placeholders: list[dict[str, Any]] = []
    missing_links: list[dict[str, Any]] = []
    glossary_mismatches: list[dict[str, Any]] = []
    keep_english_mismatches: list[dict[str, Any]] = []

    for b in blocks:
        bid = b["id"]
        src_html = b.get("source_html", "")
        src_text = b.get("source_text", "")
        trans_html = str(b.get("translation_html", "") or "").strip()

        if not trans_html:
            untranslated.append(bid)
            continue

        # 1. Check [[KEEP_N]] placeholders
        expected_keeps = re.findall(r"\[\[KEEP_\d+\]\]", src_html)
        dropped_keeps = [tok for tok in expected_keeps if tok not in trans_html]
        if dropped_keeps:
            missing_placeholders.append({"id": bid, "missing": dropped_keeps})

        # 2. Check <a data-l="N"> links
        expected_links = re.findall(r'data-l="(\d+)"', src_html)
        if expected_links:
            present_links = set(re.findall(r'data-l="(\d+)"', trans_html))
            dropped_links = [idx for idx in expected_links if idx not in present_links]
            if dropped_links:
                missing_links.append({"id": bid, "missing_link_indices": dropped_links})

        # 3. Check glossary consistency using longest-first span masking
        trans_plain = strip_html_tags(trans_html)
        masked_src = src_text

        for term, target, pat in glossary_patterns:
            if pat.search(masked_src):
                variants = [v.strip() for v in target.split("|") if v.strip()]
                if not any(v.lower() in trans_plain.lower() for v in variants):
                    glossary_mismatches.append(
                        {
                            "id": bid,
                            "term": term,
                            "expected": target,
                            "source_snippet": src_text[:140],
                            "translation_snippet": trans_plain[:140],
                        }
                    )
                # Mask matched spans so shorter sub-terms don't trigger false positives
                masked_src = pat.sub(lambda m: " " * len(m.group(0)), masked_src)

        # 4. Check keep_english terms (against remaining unmasked source spans)
        for term, pat in keep_patterns:
            if pat.search(masked_src):
                if not pat.search(trans_plain):
                    keep_english_mismatches.append(
                        {
                            "id": bid,
                            "term": term,
                            "source_snippet": src_text[:140],
                            "translation_snippet": trans_plain[:140],
                        }
                    )
                masked_src = pat.sub(lambda m: " " * len(m.group(0)), masked_src)

    passed = (
        len(untranslated) == 0
        and len(missing_placeholders) == 0
        and len(missing_links) == 0
        and len(glossary_mismatches) == 0
        and len(keep_english_mismatches) == 0
    )

    return {
        "total_blocks": len(blocks),
        "translated_blocks": len(blocks) - len(untranslated),
        "glossary_terms": len(ctx["glossary"]),
        "keep_english_terms": len(ctx["keep_english"]),
        "untranslated_blocks": untranslated,
        "missing_placeholders": missing_placeholders,
        "missing_links": missing_links,
        "glossary_mismatches": glossary_mismatches,
        "keep_english_mismatches": keep_english_mismatches,
        "passed": passed,
    }


def cmd_plan_context(args: argparse.Namespace) -> None:
    in_path = Path(args.input).resolve()
    data = json.loads(in_path.read_text(encoding="utf-8"))
    messages = build_plan_context_messages(data, args.target_lang, max_chars=args.max_chars)

    if args.dry_run_prompt:
        dump_path = Path(args.dry_run_prompt).resolve()
        dump_path.parent.mkdir(parents=True, exist_ok=True)
        dump_path.write_text(json.dumps(messages, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"[plan-context] Dry-run prompt written -> {dump_path}", file=sys.stderr)
        return

    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        raise SystemExit(
            "[plan-context] OPENAI_API_KEY env var is required (or fill 'translation_context' directly with an AI agent)."
        )
    base_url = os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
    model = args.model or os.environ.get("OPENAI_MODEL", "gpt-4o-mini")

    print(f"[plan-context] Analyzing full article ({data.get('total_chars', 0)} chars) with {model} ...", file=sys.stderr)
    planned = call_openai_json(base_url, api_key, model, messages, temperature=0.1)
    ctx = merge_translation_context(data.get("translation_context"), planned)
    if args.glossary:
        ctx = merge_translation_context(ctx, load_custom_glossary(args.glossary))
    data["translation_context"] = ctx

    out_path = Path(args.output).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        f"[plan-context] Saved context ({len(ctx['glossary'])} glossary terms, "
        f"{len(ctx['keep_english'])} keep_english) -> {out_path}",
        file=sys.stderr,
    )


def cmd_translate_api(args: argparse.Namespace) -> None:
    in_path = Path(args.input).resolve()
    data = json.loads(in_path.read_text(encoding="utf-8"))

    # Merge any user-provided custom glossary first (and preserve as highest-priority override)
    custom_override = load_custom_glossary(args.glossary) if args.glossary else None
    ctx = merge_translation_context(data.get("translation_context"), custom_override)
    data["translation_context"] = ctx

    blocks = data["blocks"]
    batch_size = max(1, args.batch_size)
    target_lang = args.target_lang

    # Dry-run mode: write exact Pass-1 & Pass-2 prompts without calling any network API
    if args.dry_run_prompts:
        dump_dir = Path(args.dry_run_prompts).resolve()
        dump_dir.mkdir(parents=True, exist_ok=True)
        plan_msgs = build_plan_context_messages(data, target_lang)
        (dump_dir / "pass1_plan_context.json").write_text(
            json.dumps(plan_msgs, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        sys_prompt = build_batch_system_prompt(
            data, target_lang, full_context_max_chars=args.full_context_max_chars
        )
        (dump_dir / "pass2_system_prompt.txt").write_text(sys_prompt + "\n", encoding="utf-8")
        batch_num = 0
        for start in range(0, len(blocks), batch_size):
            batch_num += 1
            payload = build_batch_user_payload(
                blocks, start, batch_size, prev_window=args.prev_window, next_window=args.next_window
            )
            (dump_dir / f"pass2_batch_{batch_num:03d}.json").write_text(
                json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
        print(
            f"[translate-api] Dry-run wrote Pass-1 prompt + Pass-2 system prompt + {batch_num} batch payloads -> {dump_dir}",
            file=sys.stderr,
        )
        return

    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        raise SystemExit(
            "[translate-api] OPENAI_API_KEY env var is required. "
            "Alternatively, fill 'translation_context' & 'translation_html' directly with an AI agent."
        )
    base_url = os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
    model = args.model or os.environ.get("OPENAI_MODEL", "gpt-4o-mini")

    # Pass 1: Auto-plan global context + glossary if missing
    if not args.skip_context and not ctx["summary"] and not ctx["glossary"]:
        print(f"[translate-api] Pass 1: building full-article summary & glossary with {model} ...", file=sys.stderr)
        plan_msgs = build_plan_context_messages(data, target_lang)
        planned = call_openai_json(base_url, api_key, model, plan_msgs, temperature=0.1)
        ctx = merge_translation_context(ctx, planned)
        if custom_override:
            ctx = merge_translation_context(ctx, custom_override)
        data["translation_context"] = ctx
        print(
            f"[translate-api] Pass 1 ready: {len(ctx['glossary'])} glossary terms, "
            f"{len(ctx['keep_english'])} keep_english",
            file=sys.stderr,
        )

    # Pass 2: Context-aware batch translation with cache-friendly system prompt & sliding windows
    system_prompt = build_batch_system_prompt(
        data, target_lang, full_context_max_chars=args.full_context_max_chars
    )

    for start in range(0, len(blocks), batch_size):
        batch = blocks[start : start + batch_size]
        todo = [b for b in batch if not b.get("translation_html")]
        if not todo:
            continue

        user_payload = build_batch_user_payload(
            blocks, start, batch_size, prev_window=args.prev_window, next_window=args.next_window
        )
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
        ]
        parsed = call_openai_json(base_url, api_key, model, messages, temperature=0.2)
        by_id = {item["id"]: item["translation_html"] for item in parsed.get("translations", [])}
        for b in todo:
            if b["id"] in by_id:
                b["translation_html"] = by_id[b["id"]]
        print(
            f"[translate-api] Pass 2: translated blocks {start + 1}..{min(start + batch_size, len(blocks))} / {len(blocks)}",
            file=sys.stderr,
        )

    # Pass 3: Deterministic audit (+ optional targeted surgical auto-fix on flagged blocks)
    audit_report = run_audit(data)
    if args.auto_fix_glossary and not audit_report["passed"]:
        flagged_hints: dict[str, list[str]] = {}
        for item in audit_report["missing_placeholders"]:
            flagged_hints.setdefault(item["id"], []).append(
                f"Restore missing placeholders verbatim: {', '.join(item['missing'])}"
            )
        for item in audit_report["missing_links"]:
            flagged_hints.setdefault(item["id"], []).append(
                f"Restore missing link tags with data-l indices: {', '.join(item['missing_link_indices'])}"
            )
        for item in audit_report["glossary_mismatches"]:
            flagged_hints.setdefault(item["id"], []).append(
                f"Use canonical glossary translation: '{item['term']}' => '{item['expected']}'"
            )
        for item in audit_report["keep_english_mismatches"]:
            flagged_hints.setdefault(item["id"], []).append(
                f"Keep term in English: '{item['term']}'"
            )

        if flagged_hints:
            print(
                f"[translate-api] Pass 3 auto-fix: refining {len(flagged_hints)} flagged blocks ...",
                file=sys.stderr,
            )
            by_id_block = {b["id"]: b for b in blocks}
            fix_items = [
                {
                    "id": bid,
                    "source_html": by_id_block[bid]["source_html"],
                    "current_translation_html": by_id_block[bid]["translation_html"],
                    "fixes_required": hints,
                }
                for bid, hints in flagged_hints.items()
                if bid in by_id_block
            ]
            fix_msgs = [
                {"role": "system", "content": system_prompt},
                {
                    "role": "user",
                    "content": json.dumps(
                        {
                            "task": "Revise ONLY the listed blocks to satisfy every item in `fixes_required` while keeping fluent natural phrasing.",
                            "blocks_to_revise": fix_items,
                        },
                        ensure_ascii=False,
                    ),
                },
            ]
            revised = call_openai_json(base_url, api_key, model, fix_msgs, temperature=0.1)
            for item in revised.get("translations", []):
                bid = item.get("id")
                if bid in by_id_block and item.get("translation_html"):
                    by_id_block[bid]["translation_html"] = item["translation_html"]
            audit_report = run_audit(data)

    out_path = Path(args.output).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        f"[translate-api] Saved translated JSON -> {out_path} (audit passed={audit_report['passed']})",
        file=sys.stderr,
    )


def cmd_audit(args: argparse.Namespace) -> None:
    in_path = Path(args.input).resolve()
    data = json.loads(in_path.read_text(encoding="utf-8"))
    report = run_audit(data, custom_glossary_path=args.glossary)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if args.strict and not report["passed"]:
        raise SystemExit(1)


INJECTED_CSS = """
/* === Bilingual Reader Styles (Immersive-Translate Red-Underline Preset) === */
.bi-trans {
  display: block !important;
  margin-top: 0.32em !important;
  font-family: inherit, "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", "Noto Sans CJK SC", sans-serif;
}
.bi-trans-text {
  display: inline !important;
  border-bottom: 1px solid #ee1f11 !important;
  padding-bottom: 3px !important;
  -webkit-box-decoration-break: clone !important;
  box-decoration-break: clone !important;
  line-height: 1.66 !important;
}
.bi-trans-text a {
  text-decoration: underline;
  text-underline-offset: 1px;
}
h1 .bi-trans, h2 .bi-trans, h3 .bi-trans, h4 .bi-trans {
  margin-top: 0.28em !important;
  font-size: 0.88em;
}
h1 .bi-trans-text, h2 .bi-trans-text, h3 .bi-trans-text {
  line-height: 1.48 !important;
}
h1 .bi-trans-text a, h2 .bi-trans-text a, h3 .bi-trans-text a {
  color: inherit;
  text-decoration: none;
}
.footnotes .bi-trans-text, [role="doc-endnotes"] .bi-trans-text {
  padding-bottom: 2px !important;
  line-height: 1.65 !important;
}

/* Mode switches */
body.bi-mode-en .bi-trans { display: none !important; }
body.bi-mode-zh .bi-orig { display: none !important; }
body.bi-mode-zh .bi-trans { margin-top: 0 !important; }

body.bi-underline-soft .bi-trans-text {
  border-bottom: 1px dashed rgba(0, 146, 202, 0.55) !important;
}
body.bi-underline-none .bi-trans-text {
  border-bottom: none !important;
  padding-bottom: 0 !important;
}

/* Floating reader control bar (isolated from host page CSS) */
.bi-reader-bar {
  all: initial;
  position: fixed !important;
  right: 16px !important;
  bottom: 16px !important;
  z-index: 2147483640 !important;
  display: flex !important;
  align-items: center !important;
  gap: 4px !important;
  padding: 5px 6px !important;
  background: rgba(255, 255, 255, 0.95) !important;
  backdrop-filter: blur(8px) !important;
  -webkit-backdrop-filter: blur(8px) !important;
  border: 1px solid rgba(0, 0, 0, 0.16) !important;
  border-radius: 999px !important;
  box-shadow: 0 4px 18px rgba(0, 0, 0, 0.16) !important;
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif !important;
  font-size: 12px !important;
  line-height: 1 !important;
  color: #222831 !important;
  box-sizing: border-box !important;
}
.bi-reader-bar * {
  box-sizing: border-box !important;
  font-family: inherit !important;
}
.bi-reader-bar__group {
  display: inline-flex !important;
  background: #eceef1 !important;
  border-radius: 999px !important;
  padding: 2px !important;
  gap: 2px !important;
}
.bi-reader-bar__btn {
  all: unset;
  cursor: pointer !important;
  color: #393e46 !important;
  font-size: 12px !important;
  font-weight: 600 !important;
  padding: 5px 9px !important;
  border-radius: 999px !important;
  white-space: nowrap !important;
  transition: background 0.15s ease, color 0.15s ease !important;
}
.bi-reader-bar__btn:hover { color: #0077b6 !important; }
.bi-reader-bar__btn.is-active {
  background: #0092ca !important;
  color: #ffffff !important;
}
.bi-reader-bar__sep {
  display: inline-block !important;
  width: 1px !important;
  height: 16px !important;
  background: #d5d7da !important;
  margin: 0 2px !important;
}
.bi-reader-bar__style-btn {
  all: unset;
  cursor: pointer !important;
  display: inline-flex !important;
  align-items: center !important;
  gap: 5px !important;
  color: #393e46 !important;
  font-size: 12px !important;
  font-weight: 600 !important;
  padding: 5px 8px !important;
  border-radius: 999px !important;
  white-space: nowrap !important;
}
.bi-reader-bar__style-btn:hover { background: #eceef1 !important; }
.bi-reader-bar__swatch {
  display: inline-block !important;
  width: 12px !important;
  height: 2px !important;
  background: #ee1f11 !important;
  border-radius: 1px !important;
}
.bi-reader-bar__link {
  all: unset;
  cursor: pointer !important;
  display: inline-flex !important;
  align-items: center !important;
  padding: 5px 8px !important;
  border-radius: 999px !important;
  color: #0092ca !important;
  font-size: 12px !important;
  font-weight: 600 !important;
  white-space: nowrap !important;
  text-decoration: none !important;
}
.bi-reader-bar__link:hover { background: #eceef1 !important; color: #006e98 !important; }

@media (max-width: 480px) {
  .bi-reader-bar {
    left: 10px !important;
    right: 10px !important;
    bottom: 10px !important;
    justify-content: space-between !important;
  }
  .bi-reader-bar__link-text { display: none !important; }
}
@media print {
  .bi-reader-bar { display: none !important; }
}
""".strip()

INJECTED_JS = """
(function () {
  var modeBtns = document.querySelectorAll('.bi-reader-bar__btn[data-bi-mode]');
  modeBtns.forEach(function (btn) {
    btn.addEventListener('click', function () {
      var mode = btn.getAttribute('data-bi-mode');
      document.body.classList.remove('bi-mode-en', 'bi-mode-zh');
      if (mode === 'en') document.body.classList.add('bi-mode-en');
      if (mode === 'zh') document.body.classList.add('bi-mode-zh');
      modeBtns.forEach(function (b) { b.classList.toggle('is-active', b === btn); });
    });
  });

  var styles = [
    { cls: '', label: '红线', swatch: '#ee1f11' },
    { cls: 'bi-underline-soft', label: '虚线', swatch: '#0092ca' },
    { cls: 'bi-underline-none', label: '无线', swatch: '#b5b8bc' }
  ];
  var styleIdx = 0;
  var styleBtn = document.getElementById('bi-underline-toggle');
  var styleLabel = document.getElementById('bi-underline-label');
  var styleSwatch = document.getElementById('bi-underline-swatch');
  if (styleBtn) {
    styleBtn.addEventListener('click', function () {
      styleIdx = (styleIdx + 1) % styles.length;
      document.body.classList.remove('bi-underline-soft', 'bi-underline-none');
      var cur = styles[styleIdx];
      if (cur.cls) document.body.classList.add(cur.cls);
      if (styleLabel) styleLabel.textContent = cur.label;
      if (styleSwatch) styleSwatch.style.background = cur.swatch;
    });
  }
})();
""".strip()


def restore_translation_html(
    translation_html: str,
    preserved: dict[str, str] | None,
    links: list[dict[str, Any]] | None,
    source_url: str,
) -> BeautifulSoup:
    html = translation_html
    if preserved:
        for token, raw_frag in preserved.items():
            html = html.replace(token, raw_frag)

    frag_soup = BeautifulSoup(f"<span>{html}</span>", "lxml")
    wrapper = frag_soup.find("span")
    if wrapper is None:
        return BeautifulSoup("<span></span>", "lxml")

    # Restore original link attributes from <a data-l="N">
    if links:
        for a in wrapper.find_all("a"):
            if a.has_attr("data-l"):
                try:
                    idx = int(str(a["data-l"]))
                    orig_attrs = links[idx]
                    del a["data-l"]
                    for k, v in orig_attrs.items():
                        a[k] = v
                except (ValueError, IndexError):
                    pass

    # Clean duplicate IDs & ensure external links open safely in new tab
    for el in wrapper.find_all(True):
        if el.has_attr("id"):
            del el["id"]
        if el.name == "a" and el.get("href"):
            href = str(el["href"]).strip()
            if href and not href.startswith("#") and not href.startswith("mailto:"):
                if source_url and not urlparse(href).scheme:
                    href = urljoin(source_url, href)
                    el["href"] = href
                if href.startswith(("http://", "https://")):
                    el["target"] = "_blank"
                    existing_rel = el.get("rel", [])
                    rel_set = set(existing_rel if isinstance(existing_rel, list) else str(existing_rel).split())
                    rel_set.update({"noopener", "noreferrer"})
                    el["rel"] = sorted(rel_set)

    return wrapper


def cmd_inject(args: argparse.Namespace) -> None:
    marked_path = Path(args.marked_html).resolve()
    trans_path = Path(args.translations).resolve()
    out_path = Path(args.output).resolve()

    soup = BeautifulSoup(marked_path.read_text(encoding="utf-8"), "lxml")
    data = json.loads(trans_path.read_text(encoding="utf-8"))
    source_url = args.source_url or data.get("source_url", "")
    target_lang = args.lang or "zh-CN"

    # Remove restrictive SingleFile meta CSP if present so the floating control bar JS runs
    for meta in soup.find_all("meta"):
        if str(meta.get("http-equiv", "")).lower() == "content-security-policy":
            meta.decompose()

    # Remove frozen uncloseable cookie-consent overlays (scripts are disabled in snapshots)
    if not getattr(args, "keep_popups", False):
        cookie_selectors = [
            "#onetrust-consent-sdk",
            "#onetrust-banner-sdk",
            "#CybotCookiebotDialog",
            ".cky-consent-container",
            ".js-consent-banner",
            ".cc-window",
            "[id*='cookie-banner' i]",
            "[class*='cookie-banner' i]",
            "[class*='consent-banner' i]",
        ]
        for sel in cookie_selectors:
            for banner in soup.select(sel):
                banner.decompose()

    # Ensure external links across the whole page open in a new tab (preserving #anchors)
    for a in soup.find_all("a", href=True):
        href = str(a["href"]).strip()
        if href.startswith(("http://", "https://")):
            a["target"] = "_blank"
            existing_rel = a.get("rel", [])
            rel_set = set(existing_rel if isinstance(existing_rel, list) else str(existing_rel).split())
            rel_set.update({"noopener", "noreferrer"})
            a["rel"] = sorted(rel_set)

    blocks_by_id = {b["id"]: b for b in data.get("blocks", [])}
    injected_count = 0

    for el in soup.find_all(attrs={"data-bi-id": True}):
        bid = str(el["data-bi-id"])
        prefix_only = el.get("data-bi-prefix") == "1"
        del el["data-bi-id"]
        if el.has_attr("data-bi-prefix"):
            del el["data-bi-prefix"]

        entry = blocks_by_id.get(bid)
        if not entry:
            continue
        trans_html = str(entry.get("translation_html", "")).strip()
        if not trans_html:
            continue

        # Collect original inline children to wrap inside <span class="bi-orig">
        if prefix_only:
            orig_children = []
            rest_children = []
            hit_block = False
            for c in list(el.children):
                if not hit_block and isinstance(c, Tag) and c.name in NESTED_BLOCK_TAGS:
                    hit_block = True
                if hit_block:
                    rest_children.append(c)
                else:
                    orig_children.append(c)
        else:
            orig_children = list(el.children)
            rest_children = []

        orig_span = soup.new_tag("span", attrs={"class": "bi-orig"})
        for child in orig_children:
            orig_span.append(child.extract())

        trans_outer = soup.new_tag("span", attrs={"class": "bi-trans", "lang": target_lang})
        trans_inner = soup.new_tag("span", attrs={"class": "bi-trans-text"})
        restored = restore_translation_html(
            trans_html,
            entry.get("preserved_inline"),
            entry.get("links"),
            source_url,
        )
        for child in list(restored.children):
            trans_inner.append(child.extract())
        trans_outer.append(trans_inner)

        if prefix_only and rest_children:
            first_rest = rest_children[0]
            first_rest.insert_before(orig_span)
            first_rest.insert_before(trans_outer)
        else:
            el.append(orig_span)
            el.append(trans_outer)

        injected_count += 1

    # Remove old injected style/bar/script if re-running idempotently
    for old_id in ("bilingual-reader-style", "bilingual-reader-bar", "bilingual-reader-script"):
        old = soup.find(id=old_id)
        if old:
            old.decompose()

    head = soup.head
    if head is None:
        head = soup.new_tag("head")
        if soup.html:
            soup.html.insert(0, head)
    style_tag = soup.new_tag("style", id="bilingual-reader-style")
    style_tag.string = INJECTED_CSS
    head.append(style_tag)

    body = soup.body
    if body is not None:
        link_html = ""
        if source_url:
            link_html = (
                '<span class="bi-reader-bar__sep" aria-hidden="true"></span>'
                f'<a class="bi-reader-bar__link" href="{source_url}" target="_blank" '
                'rel="noopener noreferrer" title="打开原网页">'
                '<span class="bi-reader-bar__link-text">原网页</span> ↗</a>'
            )
        bar_html = (
            '<div id="bilingual-reader-bar" class="bi-reader-bar" role="region" aria-label="双语阅读控制栏">'
            '<div class="bi-reader-bar__group" role="group" aria-label="显示模式">'
            '<button type="button" class="bi-reader-bar__btn is-active" data-bi-mode="bi">双语</button>'
            '<button type="button" class="bi-reader-bar__btn" data-bi-mode="en">原文</button>'
            '<button type="button" class="bi-reader-bar__btn" data-bi-mode="zh">译文</button>'
            "</div>"
            '<span class="bi-reader-bar__sep" aria-hidden="true"></span>'
            '<button type="button" id="bi-underline-toggle" class="bi-reader-bar__style-btn" title="切换译文下划线样式">'
            '<span class="bi-reader-bar__swatch" id="bi-underline-swatch"></span>'
            '<span id="bi-underline-label">红线</span>'
            "</button>"
            f"{link_html}"
            "</div>"
        )
        bar_node = BeautifulSoup(bar_html, "lxml").find(id="bilingual-reader-bar")
        if bar_node:
            body.append(bar_node)

        script_tag = soup.new_tag("script", id="bilingual-reader-script")
        script_tag.string = INJECTED_JS
        body.append(script_tag)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(str(soup), encoding="utf-8")
    print(
        f"[inject] Injected {injected_count}/{len(blocks_by_id)} bilingual blocks -> {out_path} "
        f"({out_path.stat().st_size / 1024:.1f} KB)",
        file=sys.stderr,
    )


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

            # Scroll to ~45% of page for mid-article visual check
            page.evaluate("window.scrollTo(0, Math.floor(document.body.scrollHeight * 0.42))")
            page.wait_for_timeout(200)
            page.screenshot(path=str(shot_dir / "desktop_mid.png"))

            # Interactive smoke test
            page.click("[data-bi-mode='en']")
            en_ok = not page.locator(".bi-trans").first.is_visible() if trans_nodes else True
            page.click("[data-bi-mode='zh']")
            zh_ok = not page.locator(".bi-orig").first.is_visible() if orig_nodes else True
            page.click("[data-bi-mode='bi']")
            bi_ok = (page.locator(".bi-trans").first.is_visible() if trans_nodes else True)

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


def slugify(text: str, max_len: int = 64) -> str:
    s = re.sub(r"[^a-zA-Z0-9]+", "-", text.lower()).strip("-")
    return (s[:max_len].rstrip("-")) or "article"


def cmd_publish(args: argparse.Namespace) -> None:
    from datetime import datetime, timezone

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
    p_cap.set_defaults(func=cmd_capture)

    p_ext = sub.add_parser("extract", help="Detect main content and extract translatable blocks JSON")
    p_ext.add_argument("input", help="Input snapshot HTML file")
    p_ext.add_argument("-o", "--output", required=True, help="Output blocks JSON path")
    p_ext.add_argument("--marked-html", help="Output marked HTML path (default: <output>.marked.html)")
    p_ext.add_argument("--selector", help="Override CSS selector for main content container")
    p_ext.add_argument("--source-url", help="Override source URL metadata")
    p_ext.add_argument("--glossary", help="Optional custom glossary JSON file to pre-populate translation_context")
    p_ext.add_argument("--no-title", action="store_true", help="Do not include external H1 title")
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

    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()

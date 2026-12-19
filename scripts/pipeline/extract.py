"""Main-content container detection and translatable block extraction."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

from bs4 import BeautifulSoup, Comment, NavigableString, Tag

from .context import (
    default_translation_context,
    load_custom_glossary,
    merge_translation_context,
)
from .patch_dsl import (
    ExtractPatchContext,
    is_pure_formula_block,
    match_patches,
    run_extract_patches,
)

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
    # Content headings (h1-h6) derive their id from article section titles
    # (e.g. id="Formal_definition_and_related_complexity_classes"), so only check
    # classes on headings, never their slugified id.
    haystack = cls if tag.name in {"h1", "h2", "h3", "h4", "h5", "h6"} else f"{cls} {tid}"
    if CHROME_PATTERNS.search(haystack):
        return True
    return False


def has_skipped_ancestor(
    tag: Tag, stop_at: Tag | None = None, extra_skip_ids: set[int] | None = None
) -> bool:
    cur = tag.parent
    while isinstance(cur, Tag) and cur is not stop_at:
        if extra_skip_ids and id(cur) in extra_skip_ids:
            return True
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
    soup: BeautifulSoup,
    explicit_selector: str | None,
    patch_selector: str | None = None,
) -> tuple[list[Tag], str]:
    if explicit_selector:
        found = soup.select(explicit_selector)
        if not found:
            raise SystemExit(f"[extract] Selector matched nothing: {explicit_selector}")
        return found, explicit_selector

    if patch_selector:
        found = soup.select(patch_selector)
        if found:
            return found, patch_selector

    # Multi-container Q&A fallback (Stack Exchange snapshots without canonical URL)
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


def _clone_without_ids(node: Tag) -> str:
    """Clone an inline element and strip all `id` attributes so restored copies never collide."""
    frag = BeautifulSoup(f"<div>{node}</div>", "lxml")
    wrapper = frag.find("div")
    clone = wrapper.find(recursive=False) if wrapper else None
    if clone is None:
        return str(node)
    for el in [clone, *clone.find_all(True)]:
        if el.has_attr("id"):
            del el["id"]
    return str(clone)


def serialize_inline_for_translation(
    nodes: list[Any],
    *,
    opaque_ids: set[int] | None = None,
    unwrap_ids: set[int] | None = None,
) -> tuple[str, dict[str, str], list[dict[str, Any]]]:
    """
    Produce compact, LLM-friendly inline HTML while preserving:
      - opaque inline elements (KaTeX, SVG, MathML, images, long code, patch `inline: keep`) as [[KEEP_i]]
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

        if opaque_ids and id(node) in opaque_ids:
            token = f"[[KEEP_{len(preserved)}]]"
            preserved[token] = _clone_without_ids(node)
            return token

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
            token = f"[[KEEP_{len(preserved)}]]"
            preserved[token] = _clone_without_ids(node)
            return token

        if node.name == "a" and (
            "reversefootnote" in node.get("class", [])
            or node.get("role") == "doc-backlink"
        ):
            token = f"[[KEEP_{len(preserved)}]]"
            preserved[token] = _clone_without_ids(node)
            return token

        inner = "".join(walk(child) for child in node.children)

        if unwrap_ids and id(node) in unwrap_ids:
            return inner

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


def _collect_selector_node_ids(soup: BeautifulSoup, selectors: list[str]) -> set[int]:
    ids: set[int] = set()
    for sel in selectors:
        for node in soup.select(sel):
            ids.add(id(node))
    return ids


def collect_translatable_blocks(
    soup: BeautifulSoup,
    main_containers: list[Tag],
    include_h1: bool = True,
    patch_ctx: ExtractPatchContext | None = None,
) -> list[tuple[Tag, bool]]:
    """
    Returns list of (tag, inline_prefix_only) tuples in document order.
    inline_prefix_only=True means `tag` is e.g. an <li> that has leading inline text
    followed by a nested <ul>/<ol>.
    """
    results: list[tuple[Tag, bool]] = []
    seen: set[int] = set()

    skip_ids = _collect_selector_node_ids(soup, patch_ctx.skip_block_selectors) if patch_ctx else set()
    extra_block_ids = (
        _collect_selector_node_ids(soup, patch_ctx.extra_block_selectors) if patch_ctx else set()
    )
    skip_pure_formula = bool(patch_ctx and patch_ctx.skip_pure_formula)
    heading_tags = {"h1", "h2", "h3", "h4", "h5", "h6"}

    has_direct_h1 = any(c.name == "h1" for c in main_containers)
    if include_h1 and not has_direct_h1 and main_containers:
        title_h1 = find_primary_title_h1(soup, main_containers[0])
        if title_h1 is not None and id(title_h1) not in skip_ids:
            txt = title_h1.get_text(" ", strip=True)
            if is_meaningful_text(txt):
                results.append((title_h1, False))
                seen.add(id(title_h1))

    for main_container in main_containers:
        if main_container.name in BLOCK_TAGS or id(main_container) in extra_block_ids:
            if (
                id(main_container) not in seen
                and id(main_container) not in skip_ids
                and is_meaningful_text(main_container.get_text(" ", strip=True))
            ):
                results.append((main_container, False))
                seen.add(id(main_container))
            continue

        if extra_block_ids:
            candidates = main_container.find_all(
                lambda t: isinstance(t, Tag) and (t.name in BLOCK_TAGS or id(t) in extra_block_ids)
            )
        else:
            candidates = main_container.find_all(list(BLOCK_TAGS))

        for el in candidates:
            if id(el) in seen or id(el) in skip_ids:
                continue
            if is_chrome_node(el) or has_skipped_ancestor(el, stop_at=main_container, extra_skip_ids=skip_ids):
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
                inline_nodes = list(el.children)
                txt = extract_clean_plain_text(inline_nodes)
                if is_meaningful_text(txt) and not (skip_pure_formula and is_pure_formula_block(inline_nodes)):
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
                    if is_meaningful_text(leading_text) and not (
                        skip_pure_formula and is_pure_formula_block(leading_nodes)
                    ):
                        results.append((el, True))
                        seen.add(id(el))
                    continue

            inline_nodes = list(el.children)
            txt = extract_clean_plain_text(inline_nodes)
            if not is_meaningful_text(txt):
                continue
            if skip_pure_formula and el.name not in heading_tags and is_pure_formula_block(inline_nodes):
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

    if not getattr(args, "no_site_patch", False) and source_url:
        matched_patches = match_patches(
            source_url,
            patches_dir=getattr(args, "patches_dir", None),
            extra_files=getattr(args, "patch", None),
        )
        patch_ctx = run_extract_patches(soup, source_url, matched_patches)
    else:
        patch_ctx = ExtractPatchContext()

    main_containers, matched_selector = detect_main_containers(
        soup, args.selector, patch_selector=patch_ctx.content_selector
    )
    selected = collect_translatable_blocks(
        soup, main_containers, include_h1=not args.no_title, patch_ctx=patch_ctx
    )

    opaque_ids = _collect_selector_node_ids(soup, patch_ctx.opaque_inline_selectors)
    unwrap_ids = _collect_selector_node_ids(soup, patch_ctx.unwrap_inline_selectors)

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

        source_html, preserved, links = serialize_inline_for_translation(
            inline_nodes, opaque_ids=opaque_ids, unwrap_ids=unwrap_ids
        )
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
        "site_patches": patch_ctx.patch_names,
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

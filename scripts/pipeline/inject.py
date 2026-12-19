"""Inject bilingual translations and floating reader controls into marked HTML."""

from __future__ import annotations

import argparse
import html as html_lib
import json
import sys
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup, Tag

from .extract import NESTED_BLOCK_TAGS
from .patch_dsl import match_patches, run_inject_patches
from .paths import WEB_DIR


def _load_reader_asset(filename: str) -> str:
    path = WEB_DIR / "reader" / filename
    if not path.is_file():
        raise FileNotFoundError(f"Missing reader asset: {path}")
    return path.read_text(encoding="utf-8").strip()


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
    keep_popups = getattr(args, "keep_popups", False)
    if not keep_popups:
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

    # Apply URL-matched .wpatch inject rules & collect site-specific extra CSS
    extra_css = ""
    if not getattr(args, "no_site_patch", False) and source_url:
        matched_patches = match_patches(
            source_url,
            patches_dir=getattr(args, "patches_dir", None),
            extra_files=getattr(args, "patch", None),
        )
        if matched_patches:
            extra_css, _ = run_inject_patches(
                soup, source_url, matched_patches, keep_popups=keep_popups
            )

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
    reader_css = _load_reader_asset("bilingual.css")
    if extra_css:
        reader_css = f"{reader_css}\n\n/* === Site Patch CSS === */\n{extra_css}"
    style_tag.string = reader_css
    head.append(style_tag)

    body = soup.body
    if body is not None:
        link_html = ""
        if source_url:
            esc_url = html_lib.escape(source_url, quote=True)
            link_html = (
                '<span class="bi-reader-bar__sep" aria-hidden="true"></span>'
                f'<a class="bi-reader-bar__link" href="{esc_url}" target="_blank" '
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
        script_tag.string = _load_reader_asset("bilingual.js")
        body.append(script_tag)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(str(soup), encoding="utf-8")
    print(
        f"[inject] Injected {injected_count}/{len(blocks_by_id)} bilingual blocks -> {out_path} "
        f"({out_path.stat().st_size / 1024:.1f} KB)",
        file=sys.stderr,
    )

"""Translation context, glossary loading/merging, and document text helpers."""

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
from typing import Any

from bs4 import BeautifulSoup

def _detect_html_parser() -> str:
    override = os.environ.get("WT_HTML_PARSER", "").strip()
    if override:
        return override
    if importlib.util.find_spec("lxml") is not None:
        return "lxml"
    if importlib.util.find_spec("html5lib") is not None:
        return "html5lib"
    return "html.parser"


HTML_PARSER: str = _detect_html_parser()


def make_soup(markup: str, parser: str | None = None) -> BeautifulSoup:
    """Create a BeautifulSoup tree using `lxml`, else spec-compliant `html5lib`, else `html.parser`."""
    chosen = parser or _detect_html_parser()
    return BeautifulSoup(markup, chosen)


def default_translation_context() -> dict[str, Any]:
    return {
        "domain": "",
        "tone": "",
        "summary": "",
        "glossary": {},
        "keep_english": [],
        "notes": "",
    }


def strip_html_tags(html: str) -> str:
    return make_soup(f"<span>{html}</span>").get_text(" ", strip=True)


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

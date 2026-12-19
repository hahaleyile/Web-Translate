"""Pass-3 deterministic audit for translation coverage, markup, links, and glossary consistency."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

from .context import (
    load_custom_glossary,
    merge_translation_context,
    strip_html_tags,
)


def compile_term_pattern(term: str) -> re.Pattern[str]:
    escaped = re.escape(term.strip())
    # Allow simple English plural suffix (s/es) when term ends in ASCII letter
    plural = r"(?:e?s)?" if re.search(r"[A-Za-z]$", term.strip()) else ""
    left = r"(?<![A-Za-z0-9_])" if re.match(r"^[A-Za-z0-9_]", term.strip()) else ""
    right = r"(?![A-Za-z0-9_])" if re.search(r"[A-Za-z0-9_]$", term.strip()) else ""
    return re.compile(f"{left}{escaped}{plural}{right}", re.IGNORECASE)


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


def cmd_audit(args: argparse.Namespace) -> None:
    in_path = Path(args.input).resolve()
    data = json.loads(in_path.read_text(encoding="utf-8"))
    report = run_audit(data, custom_glossary_path=args.glossary)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if args.strict and not report["passed"]:
        raise SystemExit(1)

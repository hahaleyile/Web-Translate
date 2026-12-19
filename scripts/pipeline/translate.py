"""Pass-1 context/glossary planning and Pass-2 context-aware API batch translation."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from .audit import run_audit
from .context import (
    build_document_plain_text,
    build_headings_outline,
    default_translation_context,
    load_custom_glossary,
    merge_translation_context,
    sample_text_for_planning,
)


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

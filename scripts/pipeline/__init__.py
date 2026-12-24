"""Modular bilingual webpage translation pipeline package."""

from .audit import cmd_audit, compile_term_pattern, run_audit
from .capture import cmd_capture, find_chrome_executable
from .context import (
    HTML_PARSER,
    build_document_plain_text,
    build_headings_outline,
    default_translation_context,
    load_custom_glossary,
    make_soup,
    merge_translation_context,
    sample_text_for_planning,
    strip_html_tags,
)
from .extract import (
    cmd_extract,
    collect_translatable_blocks,
    detect_main_containers,
    detect_source_url,
    serialize_inline_for_translation,
)
from .inject import cmd_inject, restore_translation_html
from .patch_dsl import (
    ExtractPatchContext,
    PatchSyntaxError,
    SitePatch,
    cmd_patches,
    is_pure_formula_block,
    load_patches,
    load_wpatch_file,
    match_patches,
    parse_wpatch,
    register_transform,
)
from .publish import cmd_publish, slugify
from .queue_check import (
    cmd_check_pages,
    cmd_queue,
    normalize_url,
    parse_issue_request,
    plan_queue_batch,
    render_check_markdown,
    run_check_pages,
)
from .translate import (
    build_batch_system_prompt,
    build_batch_user_payload,
    build_plan_context_messages,
    cmd_plan_context,
    cmd_translate_api,
)
from .verify import cmd_verify

__all__ = [
    "ExtractPatchContext",
    "HTML_PARSER",
    "PatchSyntaxError",
    "SitePatch",
    "build_batch_system_prompt",
    "build_batch_user_payload",
    "build_document_plain_text",
    "build_headings_outline",
    "build_plan_context_messages",
    "cmd_audit",
    "cmd_capture",
    "cmd_check_pages",
    "cmd_extract",
    "cmd_inject",
    "cmd_patches",
    "cmd_plan_context",
    "cmd_publish",
    "cmd_queue",
    "cmd_translate_api",
    "cmd_verify",
    "collect_translatable_blocks",
    "compile_term_pattern",
    "default_translation_context",
    "detect_main_containers",
    "detect_source_url",
    "find_chrome_executable",
    "is_pure_formula_block",
    "load_custom_glossary",
    "load_patches",
    "load_wpatch_file",
    "make_soup",
    "match_patches",
    "merge_translation_context",
    "normalize_url",
    "parse_issue_request",
    "parse_wpatch",
    "plan_queue_batch",
    "register_transform",
    "render_check_markdown",
    "restore_translation_html",
    "run_audit",
    "run_check_pages",
    "sample_text_for_planning",
    "serialize_inline_for_translation",
    "slugify",
    "strip_html_tags",
]

"""PR page quality gate (`check-pages`) and GitHub Issue queue parser/deduplicator (`queue`)."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from .context import make_soup
from .patch_dsl import load_patches, match_patches

TRACKING_QUERY_PREFIXES = ("utm_",)
TRACKING_QUERY_KEYS = {
    "fbclid",
    "gclid",
    "dclid",
    "msclkid",
    "mc_cid",
    "mc_eid",
    "spm",
    "from",
    "isappinstalled",
}

REQUIRED_META_FIELDS = ("slug", "title_en", "title_zh", "source_url", "summary", "saved_at")

URL_RE = re.compile(r"https?://[^\s<>\"'\)\]]+")


def normalize_url(raw_url: str) -> str:
    """Normalize a URL for deterministic deduplication (strip fragment, tracking params, trailing slash)."""
    s = (raw_url or "").strip()
    if not s:
        return ""
    parts = urlsplit(s)
    scheme = (parts.scheme or "https").lower()
    host = (parts.hostname or "").lower()
    if not host:
        return s.lower()

    port = parts.port
    if (scheme == "http" and port == 80) or (scheme == "https" and port == 443):
        port = None
    netloc = f"{host}:{port}" if port else host

    path = parts.path or "/"
    if path != "/" and path.endswith("/"):
        path = path.rstrip("/")

    filtered_qs = [
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=False)
        if k.lower() not in TRACKING_QUERY_KEYS
        and not any(k.lower().startswith(p) for p in TRACKING_QUERY_PREFIXES)
    ]
    filtered_qs.sort()
    query = urlencode(filtered_qs)
    return urlunsplit((scheme, netloc, path, query, ""))


def load_archived_index(pages_dir: Path) -> dict[str, dict[str, Any]]:
    """Load existing archived pages metadata indexed by slug."""
    index: dict[str, dict[str, Any]] = {}
    if not pages_dir.exists():
        return index
    for subdir in sorted(pages_dir.iterdir()):
        if not subdir.is_dir() or subdir.name.startswith("."):
            continue
        meta_path = subdir / "meta.json"
        meta: dict[str, Any] = {}
        if meta_path.is_file():
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                meta = {}
        index[subdir.name] = {
            "slug": subdir.name,
            "meta": meta,
            "has_index": (subdir / "index.html").is_file(),
            "has_meta": meta_path.is_file(),
        }
    return index


def inspect_page_html(html_path: Path) -> dict[str, Any]:
    """Static offline self-containment and bilingual structure inspection (no browser needed)."""
    raw = html_path.read_text(encoding="utf-8")
    soup = make_soup(raw)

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

    return {
        "size_kb": round(html_path.stat().st_size / 1024, 1),
        "bilingual_blocks": len(trans_nodes),
        "original_wrappers": len(orig_nodes),
        "external_images": len(ext_imgs),
        "external_stylesheets": len(ext_css),
        "external_scripts": len(ext_js),
        "blank_placeholder_images": len(blank_imgs),
        "has_reader_bar": soup.find(id="bilingual-reader-bar") is not None,
    }


def _git_changed_files(repo_dir: Path, base_ref: str) -> list[str]:
    proc = subprocess.run(
        ["git", "diff", "--name-only", f"{base_ref}...HEAD"],
        cwd=repo_dir,
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        proc = subprocess.run(
            ["git", "diff", "--name-only", base_ref],
            cwd=repo_dir,
            capture_output=True,
            text=True,
        )
    return [line.strip() for line in proc.stdout.splitlines() if line.strip()]


def run_check_pages(
    pages_dir: Path,
    slugs: list[str] | None = None,
    changed_files: list[str] | None = None,
    warn_size_kb: float = 3072.0,
    max_size_kb: float = 10240.0,
    patches_dir: Path | None = None,
) -> dict[str, Any]:
    """
    Validate archived bilingual pages and compute tiered auto-merge eligibility.

    Hard `errors` fail CI (`passed = False`).
    Soft `warnings` keep CI green (`passed = True`) but set `auto_merge_eligible = False`
    so the PR stays open for human review.
    """
    all_pages = load_archived_index(pages_dir)
    target_slugs = sorted(slugs) if slugs is not None else sorted(all_pages.keys())
    target_set = set(target_slugs)

    # Known domains from already-archived baseline pages (excluding pages newly checked in this PR)
    known_domains: set[str] = set()
    url_to_slugs: dict[str, list[str]] = {}
    for slug, info in all_pages.items():
        meta = info["meta"]
        src_url = str(meta.get("source_url", "") or "").strip()
        if src_url:
            norm = normalize_url(src_url)
            url_to_slugs.setdefault(norm, []).append(slug)
        if slug not in target_set:
            dom = str(meta.get("source_domain", "") or "").strip().lower()
            if not dom and src_url:
                dom = (urlsplit(src_url).hostname or "").lower()
            if dom:
                known_domains.add(dom)

    loaded_patches = load_patches(patches_dir=patches_dir)

    errors: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    page_reports: list[dict[str, Any]] = []

    # If a PR touches non-page repository code/patches/workflows or deletes archived pages, require human review.
    # If a PR forgets to clean up temporary `.wt_capture/` staging snapshots, fail hard so they never enter `main`.
    non_page_changes: list[str] = []
    deleted_page_files: list[str] = []
    leftover_captures: list[str] = []
    if changed_files:
        for f in changed_files:
            if f.startswith(".wt_capture/"):
                leftover_captures.append(f)
            elif not f.startswith("pages/"):
                non_page_changes.append(f)
            else:
                rel = Path(*Path(f).parts[1:])
                if not (pages_dir / rel).exists():
                    deleted_page_files.append(f)
        if leftover_captures:
            errors.append(
                {
                    "slug": "(repo)",
                    "code": "staging_leftover",
                    "message": f"PR 残留了临时抓取快照目录（{', '.join(leftover_captures[:5])}{'…' if len(leftover_captures) > 5 else ''}），请执行 `git rm -rf .wt_capture` 后再提交",
                }
            )
        if non_page_changes:
            warnings.append(
                {
                    "slug": "(repo)",
                    "code": "code_changed",
                    "message": f"PR 修改了非归档页面文件（{', '.join(non_page_changes[:5])}{'…' if len(non_page_changes) > 5 else ''}），需人工审核合并",
                }
            )
        if deleted_page_files:
            warnings.append(
                {
                    "slug": "(repo)",
                    "code": "page_deleted",
                    "message": f"PR 删除了归档文件（{', '.join(deleted_page_files[:5])}{'…' if len(deleted_page_files) > 5 else ''}），需人工确认",
                }
            )

    for slug in target_slugs:
        page_dir = pages_dir / slug
        html_path = page_dir / "index.html"
        meta_path = page_dir / "meta.json"
        page_errors: list[str] = []
        page_warnings: list[str] = []

        if not page_dir.is_dir():
            msg = f"目录不存在：{page_dir}"
            errors.append({"slug": slug, "code": "missing_dir", "message": msg})
            continue

        if not html_path.is_file():
            page_errors.append("缺少 index.html")
        if not meta_path.is_file():
            page_errors.append("缺少 meta.json")

        meta: dict[str, Any] = {}
        if meta_path.is_file():
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
                if not isinstance(meta, dict):
                    page_errors.append("meta.json 顶层必须为 JSON 对象")
                    meta = {}
            except json.JSONDecodeError as exc:
                page_errors.append(f"meta.json JSON 格式错误：{exc}")

        if meta:
            for field in REQUIRED_META_FIELDS:
                if not str(meta.get(field, "") or "").strip():
                    page_errors.append(f"meta.json 缺少必填字段 `{field}`")
            if meta.get("slug") and meta.get("slug") != slug:
                page_errors.append(f"meta.json 中 slug (`{meta.get('slug')}`) 与目录名 (`{slug}`) 不一致")
            if int(meta.get("block_count", 0) or 0) <= 0:
                page_errors.append("meta.json 中 block_count 必须大于 0")

        src_url = str(meta.get("source_url", "") or "").strip()
        src_domain = str(meta.get("source_domain", "") or "").strip().lower()
        if not src_domain and src_url:
            src_domain = (urlsplit(src_url).hostname or "").lower()

        if src_url:
            norm = normalize_url(src_url)
            dupes = [s for s in url_to_slugs.get(norm, []) if s != slug]
            if dupes:
                page_errors.append(f"source_url 与已有归档重复：{', '.join(dupes)}")

        matched_patch_names = [p.name for p in match_patches(src_url, patches=loaded_patches)] if src_url else []

        html_stats: dict[str, Any] = {}
        if html_path.is_file():
            html_stats = inspect_page_html(html_path)
            if html_stats["external_images"] > 0:
                page_errors.append(f"存在 {html_stats['external_images']} 个未内联的外部图片链接")
            if html_stats["external_stylesheets"] > 0:
                page_errors.append(f"存在 {html_stats['external_stylesheets']} 个外部样式表链接")
            if html_stats["external_scripts"] > 0:
                page_errors.append(f"存在 {html_stats['external_scripts']} 个外部脚本链接")
            if html_stats["blank_placeholder_images"] > 0:
                page_errors.append(f"存在 {html_stats['blank_placeholder_images']} 张空白 SVG 占位图")
            if not html_stats["has_reader_bar"]:
                page_errors.append("缺少双语阅读悬浮控制栏 (#bilingual-reader-bar)")
            if html_stats["bilingual_blocks"] == 0:
                page_errors.append("未检测到任何已注入的双语译文块 (.bi-trans)")
            elif html_stats["bilingual_blocks"] != html_stats["original_wrappers"]:
                page_errors.append(
                    f"双语块数量不一致：.bi-trans={html_stats['bilingual_blocks']} vs .bi-orig={html_stats['original_wrappers']}"
                )

            if html_stats["size_kb"] > max_size_kb:
                page_errors.append(
                    f"单文件体积过大（{html_stats['size_kb']} KB > 上限 {max_size_kb:.0f} KB）"
                )
            elif html_stats["size_kb"] > warn_size_kb:
                page_warnings.append(
                    f"单文件体积偏大（{html_stats['size_kb']} KB > 告警阈值 {warn_size_kb:.0f} KB），建议人工确认资源占用"
                )

            if 0 < html_stats["bilingual_blocks"] < 3:
                page_warnings.append(
                    f"双语段落过少（仅 {html_stats['bilingual_blocks']} 段），可能遇到防爬、登录墙或正文选择器未命中"
                )

        glossary_count = int(meta.get("glossary_count", 0) or 0)
        if html_stats.get("bilingual_blocks", 0) >= 8 and glossary_count == 0:
            page_warnings.append("文章较长但 glossary_count 为 0，请确认是否完成了 Pass-1 全文术语锁定")

        # New unseen domain without a built-in .wpatch -> require human eyeball
        if src_domain and not matched_patch_names and src_domain not in known_domains:
            page_warnings.append(
                f"新域名 `{src_domain}` 首次归档且未命中 `.wpatch` 补丁，建议人工抽查排版与弹窗清理"
            )

        for msg in page_errors:
            errors.append({"slug": slug, "code": "page_error", "message": msg})
        for msg in page_warnings:
            warnings.append({"slug": slug, "code": "page_warning", "message": msg})

        page_reports.append(
            {
                "slug": slug,
                "title_en": str(meta.get("title_en", "") or ""),
                "title_zh": str(meta.get("title_zh", "") or ""),
                "source_url": src_url,
                "source_domain": src_domain,
                "matched_patches": matched_patch_names,
                "glossary_count": glossary_count,
                "stats": html_stats,
                "errors": page_errors,
                "warnings": page_warnings,
            }
        )

    passed = len(errors) == 0
    auto_merge_eligible = passed and len(warnings) == 0 and len(page_reports) > 0

    return {
        "passed": passed,
        "auto_merge_eligible": auto_merge_eligible,
        "checked_count": len(page_reports),
        "checked_slugs": target_slugs,
        "non_page_changes": non_page_changes,
        "errors": errors,
        "warnings": warnings,
        "pages": page_reports,
    }


def render_check_markdown(report: dict[str, Any]) -> str:
    """Render a concise GitHub-Flavored Markdown quality report for PR comments."""
    if not report["passed"]:
        header = "### ❌ Web-Translate 归档质检未通过"
        verdict = "存在阻塞性问题，已阻止自动合并，请修复后重新推送。"
    elif report["auto_merge_eligible"]:
        header = "### ✅ Web-Translate 归档质检通过 · 满足自动合并条件"
        verdict = "所有硬性检查与置信度检查均通过（0 错误、0 告警），可自动合并上线。"
    elif report["checked_count"] == 0:
        header = "### ℹ️ Web-Translate 质检完成（本次 PR 无新增/修改归档页面）"
        verdict = "仅包含项目代码或文档变更，保留人工审核合并。"
    else:
        header = "### 👀 Web-Translate 归档质检通过 · 需人工审核"
        verdict = "硬性检查全部通过，但命中分级审核告警（如新域名/大文件/代码改动），请抽查后手动 Merge。"

    lines = [
        "<!-- web-translate-pr-check -->",
        header,
        "",
        verdict,
        "",
    ]

    if report["pages"]:
        lines.extend(
            [
                "| 页面 Slug | 中文标题 | 域名 / 补丁 | 双语段 / 术语 | 体积 | 离线检查 | 状态 |",
                "|---|---|---|---|---|---|---|",
            ]
        )
        for p in report["pages"]:
            st = p["stats"]
            ext_total = (
                st.get("external_images", 0)
                + st.get("external_stylesheets", 0)
                + st.get("external_scripts", 0)
            )
            blank = st.get("blank_placeholder_images", 0)
            offline_str = (
                "0 外链 · 0 空白图"
                if ext_total == 0 and blank == 0 and st.get("has_reader_bar")
                else f"{ext_total} 外链 · {blank} 空白图"
            )
            patches_str = ", ".join(p["matched_patches"]) if p["matched_patches"] else "通用提取"
            dom_cell = f"`{p['source_domain'] or '-'}` ({patches_str})"
            status_icon = "❌ 失败" if p["errors"] else ("👀 告警" if p["warnings"] else "✅ 通过")
            title_cell = (p["title_zh"] or p["title_en"] or "-").replace("|", "\\|")
            lines.append(
                f"| `{p['slug']}` | {title_cell} | {dom_cell} | "
                f"{st.get('bilingual_blocks', 0)} / {p['glossary_count']} | "
                f"{st.get('size_kb', 0)} KB | {offline_str} | {status_icon} |"
            )
        lines.append("")

    if report["errors"]:
        lines.append("#### ❌ 阻塞错误")
        for err in report["errors"]:
            lines.append(f"- **`{err['slug']}`**：{err['message']}")
        lines.append("")

    if report["warnings"]:
        lines.append("#### ⚠️ 分级审核告警（关闭自动合并）")
        for warn in report["warnings"]:
            lines.append(f"- **`{warn['slug']}`**：{warn['message']}")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def cmd_check_pages(args: argparse.Namespace) -> None:
    pages_dir = Path(args.pages_dir).resolve()
    repo_dir = pages_dir.parent
    changed_files: list[str] | None = None
    slugs: list[str] | None = None

    if args.slugs:
        slugs = [s.strip() for s in args.slugs.split(",") if s.strip()]
    elif args.changed_from:
        changed_files = _git_changed_files(repo_dir, args.changed_from)
        found_slugs: set[str] = set()
        for f in changed_files:
            parts = Path(f).parts
            if len(parts) >= 2 and parts[0] == "pages":
                if (pages_dir / parts[1]).is_dir():
                    found_slugs.add(parts[1])
        slugs = sorted(found_slugs)

    if args.changed_files:
        changed_files = [f.strip() for f in args.changed_files.split(",") if f.strip()]

    patches_dir = Path(args.patches_dir).resolve() if getattr(args, "patches_dir", None) else None
    report = run_check_pages(
        pages_dir=pages_dir,
        slugs=slugs,
        changed_files=changed_files,
        warn_size_kb=args.warn_size_kb,
        max_size_kb=args.max_size_kb,
        patches_dir=patches_dir,
    )

    if args.json_out:
        out_json = Path(args.json_out).resolve()
        out_json.parent.mkdir(parents=True, exist_ok=True)
        out_json.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    if args.markdown_out:
        out_md = Path(args.markdown_out).resolve()
        out_md.parent.mkdir(parents=True, exist_ok=True)
        out_md.write_text(render_check_markdown(report), encoding="utf-8")

    print(json.dumps(report, ensure_ascii=False, indent=2))
    if args.strict and not report["passed"]:
        raise SystemExit(1)


# ==========================================================================
# GitHub Issue Queue Parser & URL Deduplicator
# ==========================================================================

def _extract_section_value(body: str, headings: tuple[str, ...]) -> str:
    """Extract value from either GitHub Issue Form markdown (`### Heading`) or `Key: value` lines."""
    lines = body.splitlines()
    heading_lowers = {h.lower() for h in headings}

    # 1. Check `### Heading` sections (GitHub Issue Forms format)
    for i, line in enumerate(lines):
        m = re.match(r"^#{2,4}\s+(.+?)\s*$", line)
        if m and m.group(1).strip().lower() in heading_lowers:
            collected: list[str] = []
            for j in range(i + 1, len(lines)):
                if re.match(r"^#{2,4}\s+", lines[j]):
                    break
                collected.append(lines[j])
            val = "\n".join(collected).strip()
            if val and val != "_No response_":
                return val

    # 2. Check inline `Key: value` lines (Violentmonkey / manual shorthand)
    for line in lines:
        m = re.match(r"^(?:[-*]\s*)?(?:\*\*)?([^:*\n]+?)(?:\*\*)?\s*[:：]\s*(.+?)\s*$", line)
        if m and m.group(1).strip().lower() in heading_lowers:
            val = m.group(2).strip()
            if val and val != "_No response_":
                return val

    return ""


def parse_issue_request(issue: dict[str, Any]) -> dict[str, Any]:
    """Parse a GitHub Issue JSON object into a structured translation request."""
    number = issue.get("number")
    title = str(issue.get("title", "") or "").strip()
    body = str(issue.get("body", "") or "").strip()
    issue_url = str(issue.get("url", "") or "").strip()

    url_section = _extract_section_value(body, ("网页 url", "url", "网址", "target url", "link"))
    match = URL_RE.search(url_section) or URL_RE.search(body) or URL_RE.search(title)
    target_url = match.group(0).rstrip(".,;:") if match else ""

    raw_tags = _extract_section_value(body, ("期望标签", "标签", "tags", "分类", "categories"))
    tags = [t.strip() for t in re.split(r"[,，\n]+", raw_tags) if t.strip()]

    glossary_hint = _extract_section_value(body, ("术语提示", "自定义术语", "glossary", "术语"))
    note = _extract_section_value(body, ("备注", "说明", "note", "notes"))

    return {
        "issue_number": number,
        "issue_title": title,
        "issue_url": issue_url,
        "url": target_url,
        "normalized_url": normalize_url(target_url) if target_url else "",
        "tags": tags,
        "glossary_hint": glossary_hint,
        "note": note,
    }


def plan_queue_batch(
    issues: list[dict[str, Any]],
    pages_dir: Path,
    limit: int = 3,
    pages_base_url: str = "https://hahaleyile.github.io/Web-Translate",
) -> dict[str, Any]:
    """Classify open queue issues into pending (up to `limit`), deferred, duplicate, or invalid."""
    existing = load_archived_index(pages_dir)
    archived_by_norm: dict[str, str] = {}
    for slug, info in existing.items():
        src_url = str(info["meta"].get("source_url", "") or "").strip()
        if src_url:
            archived_by_norm[normalize_url(src_url)] = slug

    base = pages_base_url.rstrip("/")
    pending: list[dict[str, Any]] = []
    deferred: list[dict[str, Any]] = []
    duplicates: list[dict[str, Any]] = []
    invalid: list[dict[str, Any]] = []
    seen_in_batch: dict[str, int | None] = {}

    # Process oldest issues first (FIFO)
    ordered = sorted(issues, key=lambda x: int(x.get("number") or 0))

    for issue in ordered:
        parsed = parse_issue_request(issue)
        norm = parsed["normalized_url"]
        if not norm:
            parsed["status"] = "invalid"
            parsed["reason"] = "未在 Issue 中找到有效的 http/https 网页链接"
            invalid.append(parsed)
            continue

        if norm in archived_by_norm:
            slug = archived_by_norm[norm]
            parsed["status"] = "duplicate_archived"
            parsed["existing_slug"] = slug
            parsed["existing_live_url"] = f"{base}/pages/{slug}/index.html"
            duplicates.append(parsed)
            continue

        if norm in seen_in_batch:
            parsed["status"] = "duplicate_in_queue"
            parsed["duplicate_of_issue"] = seen_in_batch[norm]
            duplicates.append(parsed)
            continue

        seen_in_batch[norm] = parsed["issue_number"]
        if len(pending) < max(1, limit):
            parsed["status"] = "pending"
            pending.append(parsed)
        else:
            parsed["status"] = "deferred"
            deferred.append(parsed)

    return {
        "total_issues": len(issues),
        "pending_count": len(pending),
        "deferred_count": len(deferred),
        "duplicate_count": len(duplicates),
        "invalid_count": len(invalid),
        "pending": pending,
        "deferred": deferred,
        "duplicates": duplicates,
        "invalid": invalid,
    }


def cmd_queue(args: argparse.Namespace) -> None:
    pages_dir = Path(args.pages_dir).resolve()

    if args.check_url:
        norm = normalize_url(args.check_url)
        existing = load_archived_index(pages_dir)
        matched_slug = None
        for slug, info in existing.items():
            src_url = str(info["meta"].get("source_url", "") or "").strip()
            if src_url and normalize_url(src_url) == norm:
                matched_slug = slug
                break
        base = args.pages_base_url.rstrip("/")
        result = {
            "url": args.check_url,
            "normalized_url": norm,
            "already_archived": matched_slug is not None,
            "existing_slug": matched_slug,
            "existing_live_url": f"{base}/pages/{matched_slug}/index.html" if matched_slug else None,
        }
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return

    if not args.from_issues_json:
        raise SystemExit("[queue] Pass either --check-url <URL> or --from-issues-json <path|->")

    if args.from_issues_json == "-":
        raw_text = sys.stdin.read()
    else:
        raw_text = Path(args.from_issues_json).resolve().read_text(encoding="utf-8")

    issues = json.loads(raw_text) if raw_text.strip() else []
    if not isinstance(issues, list):
        raise SystemExit("[queue] Expected a JSON array of GitHub issues")

    plan = plan_queue_batch(
        issues=issues,
        pages_dir=pages_dir,
        limit=args.limit,
        pages_base_url=args.pages_base_url,
    )
    print(json.dumps(plan, ensure_ascii=False, indent=2))

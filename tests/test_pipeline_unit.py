#!/usr/bin/env python3
"""Unit tests for the refactored Web-Translate pipeline modules and site builder."""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = PROJECT_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import build_site  # noqa: E402
from pipeline import (  # noqa: E402
    PatchSyntaxError,
    build_batch_system_prompt,
    build_batch_user_payload,
    cmd_extract,
    cmd_inject,
    cmd_patches,
    cmd_publish,
    cmd_translate_api,
    is_pure_formula_block,
    load_patches,
    match_patches,
    merge_translation_context,
    parse_wpatch,
    run_audit,
    slugify,
)


SAMPLE_ARTICLE_HTML = """<!doctype html>
<html>
<head>
  <meta charset="utf-8">
  <meta http-equiv="Content-Security-Policy" content="default-src 'none'">
  <title>Deep and Shallow Embedding</title>
  <link rel="canonical" href="https://example.com/posts/embedding">
</head>
<body>
  <div id="onetrust-consent-sdk">Cookie Banner</div>
  <nav><a href="/">Home</a></nav>
  <article>
    <header><h1>Deep and Shallow Embedding</h1></header>
    <div class="post-content">
      <p>A <em>deep embedding</em> represents terms as an AST, whereas <a href="/shallow">shallow embedding</a> maps directly to host functions with <svg width="10" height="10"></svg> diagrams.</p>
      <p>Compare this approach in Agda with <a href="https://lean-lang.org">Lean</a>.<sup role="doc-noteref" id="fnref1"><a href="#fn1" class="footnote">1</a></sup></p>
      <ul>
        <li>First item discussing deep embeddings in detail.
          <ul><li>Nested bullet explaining host language reuse.</li></ul>
        </li>
      </ul>
    </div>
  </article>
</body>
</html>
"""

SAMPLE_SE_HTML = """<!doctype html>
<html>
<head><meta charset="utf-8"><title>SE Question</title></head>
<body>
  <div id="question-header"><h1>What is deep embedding?</h1></div>
  <div id="question"><div class="s-prose"><p>Question body explaining deep vs shallow embedding clearly.</p></div></div>
  <div id="answers"><div class="answer"><div class="s-prose"><p>Answer body giving Agda examples of deep and shallow embeddings.</p></div></div></div>
</body>
</html>
"""


class TestBuildSite(unittest.TestCase):
    def test_build_site_outputs_assets_and_inlines_reader_bookmark(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            pages_dir = tmp_path / "pages"
            out_dir = tmp_path / "_site"
            page_dir = pages_dir / "2026-12-19-demo"
            page_dir.mkdir(parents=True)

            sample_built_page = (
                "<!doctype html><html><head><title>Demo</title></head><body>"
                '<div aria-label="双语阅读控制栏" class="bi-reader-bar" id="bilingual-reader-bar" role="region">'
                '<button class="bi-reader-bar__style-btn" id="bi-underline-toggle" type="button">红线</button>'
                '<span aria-hidden="true" class="bi-reader-bar__sep"></span>'
                '<a class="bi-reader-bar__link" href="https://example.com">原网页 ↗</a>'
                "</div></body></html>"
            )
            (page_dir / "index.html").write_text(sample_built_page, encoding="utf-8")
            (page_dir / "meta.json").write_text(
                json.dumps(
                    {
                        "slug": "2026-12-19-demo",
                        "title_en": "Demo Article",
                        "title_zh": "示例文章",
                        "source_url": "https://example.com/demo",
                        "summary": "测试摘要",
                        "tags": ["PL", "Type Theory"],
                        "saved_at": "2026-12-19T00:00:00Z",
                        "block_count": 5,
                        "glossary_count": 3,
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            summary = build_site.build_site(
                pages_dir=pages_dir,
                output_dir=out_dir,
                repo_url="https://github.com/example/repo",
            )
            self.assertEqual(summary["pages_built"], 1)

            # Static cacheable assets copied
            for name in ("library.css", "bookmark_store.js", "library.js"):
                self.assertTrue((out_dir / "assets" / name).is_file(), f"Missing asset {name}")

            index_html = (out_dir / "index.html").read_text(encoding="utf-8")
            self.assertIn("assets/library.css?v=", index_html)
            self.assertIn("assets/bookmark_store.js?v=", index_html)
            self.assertIn("assets/library.js?v=", index_html)
            self.assertIn("Demo Article", index_html)
            self.assertIn("示例文章", index_html)
            self.assertIn("import-modal-overlay", index_html)

            # Built article page has self-contained inlined bookmark widget + back link
            article_html = (out_dir / "pages" / "2026-12-19-demo" / "index.html").read_text(encoding="utf-8")
            self.assertIn("bi-reader-bar__home", article_html)
            self.assertIn('id="bi-bm-open-btn"', article_html)
            self.assertIn('id="bi-bm-panel"', article_html)
            self.assertIn('data-slug="2026-12-19-demo"', article_html)
            self.assertIn("window.WebTranslateStore", article_html)
            self.assertIn('id="bi-bookmark-style"', article_html)


class TestPipelineStages(unittest.TestCase):
    def test_extract_audit_inject_publish_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            snap = tmp_path / "snapshot.html"
            snap.write_text(SAMPLE_ARTICLE_HTML, encoding="utf-8")
            blocks_json = tmp_path / "blocks.json"
            marked_html = tmp_path / "marked.html"

            cmd_extract(
                argparse.Namespace(
                    input=str(snap),
                    output=str(blocks_json),
                    marked_html=str(marked_html),
                    selector=None,
                    source_url=None,
                    glossary=None,
                    no_title=False,
                )
            )
            data = json.loads(blocks_json.read_text(encoding="utf-8"))
            self.assertEqual(data["source_url"], "https://example.com/posts/embedding")
            self.assertGreaterEqual(data["block_count"], 4)

            # Verify inline SVG & footnote placeholders and link indices exist
            p1 = data["blocks"][1]
            self.assertIn("[[KEEP_0]]", p1["source_html"])
            self.assertIn('data-l="0"', p1["source_html"])

            # Populate context + valid translations
            data["translation_context"] = merge_translation_context(
                data["translation_context"],
                {
                    "domain": "Programming Languages / DSLs",
                    "summary": "讨论深层嵌入与浅层嵌入的差异。",
                    "glossary": {
                        "deep embedding": "深层嵌入",
                        "shallow embedding": "浅层嵌入",
                    },
                    "keep_english": ["AST", "Agda", "Lean"],
                },
            )
            translations = [
                "深层嵌入与浅层嵌入",
                '<em>深层嵌入</em>将项表示为 AST，而<a data-l="0">浅层嵌入</a>则直接映射到带 [[KEEP_0]] 图示的宿主函数。',
                '在 Agda 中与 <a data-l="0">Lean</a> 对比这一方法。[[KEEP_0]]',
                "第一项详细讨论深层嵌入。",
                "嵌套列表项说明宿主语言复用。",
            ]
            for blk, tr in zip(data["blocks"], translations):
                blk["translation_html"] = tr

            audit_ok = run_audit(data)
            self.assertTrue(audit_ok["passed"], audit_ok)

            # Verify audit detects glossary drift, dropped placeholder, and dropped link
            broken = json.loads(json.dumps(data))
            broken["blocks"][1]["translation_html"] = "深嵌表示为语法树。"
            audit_bad = run_audit(broken)
            self.assertFalse(audit_bad["passed"])
            self.assertEqual(len(audit_bad["missing_placeholders"]), 1)
            self.assertEqual(len(audit_bad["missing_links"]), 1)
            self.assertGreaterEqual(len(audit_bad["glossary_mismatches"]), 1)
            self.assertEqual(len(audit_bad["keep_english_mismatches"]), 1)

            # Dry-run prompt generation (no network call)
            trans_json = tmp_path / "translated.json"
            trans_json.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            dry_dir = tmp_path / "prompts"
            cmd_translate_api(
                argparse.Namespace(
                    input=str(blocks_json),
                    output=str(tmp_path / "unused.json"),
                    target_lang="Simplified Chinese",
                    model=None,
                    batch_size=2,
                    prev_window=2,
                    next_window=1,
                    full_context_max_chars=16000,
                    glossary=None,
                    skip_context=False,
                    auto_fix_glossary=False,
                    dry_run_prompts=str(dry_dir),
                )
            )
            self.assertTrue((dry_dir / "pass1_plan_context.json").is_file())
            self.assertTrue((dry_dir / "pass2_system_prompt.txt").is_file())
            self.assertTrue((dry_dir / "pass2_batch_001.json").is_file())

            sys_prompt = build_batch_system_prompt(data, "Simplified Chinese")
            self.assertIn("deep embedding => 深层嵌入", sys_prompt)
            payload = build_batch_user_payload(data["blocks"], 2, 2, prev_window=2, next_window=1)
            self.assertIn("previous_context", payload)
            self.assertIn("upcoming_context", payload)

            # Inject stage: strips CSP & cookie banner, restores links & placeholders, embeds web/reader/bilingual.*
            bilingual_html = tmp_path / "bilingual.html"
            cmd_inject(
                argparse.Namespace(
                    marked_html=str(marked_html),
                    translations=str(trans_json),
                    output=str(bilingual_html),
                    lang="zh-CN",
                    source_url=None,
                    keep_popups=False,
                )
            )
            out_text = bilingual_html.read_text(encoding="utf-8")
            self.assertNotIn("onetrust-consent-sdk", out_text)
            self.assertNotIn("Content-Security-Policy", out_text)
            self.assertIn("https://example.com/shallow", out_text)
            self.assertIn("<svg", out_text)
            self.assertIn('id="bilingual-reader-style"', out_text)
            self.assertIn('id="bilingual-reader-bar"', out_text)
            self.assertIn('id="bilingual-reader-script"', out_text)

            # Publish stage
            repo_dir = tmp_path / "repo"
            repo_dir.mkdir()
            cmd_publish(
                argparse.Namespace(
                    input=str(bilingual_html),
                    repo_dir=str(repo_dir),
                    translations=str(trans_json),
                    slug=None,
                    title_en=None,
                    title_zh=None,
                    source_url=None,
                    summary=None,
                    tags=None,
                    date="2026-12-19T06:00:00Z",
                    block_count=0,
                    glossary_count=0,
                    pages_base_url="https://hahaleyile.github.io/Web-Translate",
                )
            )
            published_dir = repo_dir / "pages" / "2026-12-19-deep-and-shallow-embedding"
            self.assertTrue((published_dir / "index.html").is_file())
            meta = json.loads((published_dir / "meta.json").read_text(encoding="utf-8"))
            self.assertEqual(meta["title_en"], "Deep and Shallow Embedding")
            self.assertEqual(meta["title_zh"], "深层嵌入与浅层嵌入")
            self.assertEqual(meta["glossary_count"], 2)

    def test_stackexchange_multi_container_extract(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            snap = tmp_path / "se.html"
            snap.write_text(SAMPLE_SE_HTML, encoding="utf-8")
            out_json = tmp_path / "se_blocks.json"
            cmd_extract(
                argparse.Namespace(
                    input=str(snap),
                    output=str(out_json),
                    marked_html=None,
                    selector=None,
                    source_url="https://proofassistants.stackexchange.com/q/1",
                    glossary=None,
                    no_title=False,
                )
            )
            data = json.loads(out_json.read_text(encoding="utf-8"))
            self.assertEqual(data["site_patches"], ["stackexchange"])
            self.assertEqual(
                data["container_selector"],
                "#question-header h1, #question .s-prose, #answers .answer .s-prose",
            )
            self.assertEqual(data["block_count"], 3)

            # Fallback DOM detection when --no-site-patch disables URL patches
            out_raw = tmp_path / "se_raw.json"
            cmd_extract(
                argparse.Namespace(
                    input=str(snap),
                    output=str(out_raw),
                    marked_html=None,
                    selector=None,
                    source_url="https://proofassistants.stackexchange.com/q/1",
                    glossary=None,
                    no_title=False,
                    no_site_patch=True,
                )
            )
            raw_data = json.loads(out_raw.read_text(encoding="utf-8"))
            self.assertEqual(raw_data["site_patches"], [])
            self.assertEqual(raw_data["container_selector"], "stackexchange-qa")
            self.assertEqual(raw_data["block_count"], 3)

    def test_slugify(self) -> None:
        self.assertEqual(slugify("Deep & Shallow Embedding?!"), "deep-shallow-embedding")
        self.assertEqual(slugify("!!!"), "article")


SAMPLE_WIKIPEDIA_HTML = """<!doctype html>
<html>
<head>
  <meta charset="utf-8">
  <title>NP-completeness - Wikipedia</title>
  <link rel="canonical" href="https://en.wikipedia.org/wiki/NP-completeness">
</head>
<body>
  <div id="siteNotice"><div id="centralNotice">Donate to Wikipedia!</div></div>
  <dialog class="frb-dialog">Fundraising modal</dialog>
  <main id="content">
    <header><h1 id="firstHeading">NP-completeness</h1></header>
    <div id="mw-content-text">
      <div class="mw-parser-output">
        <div role="note" class="hatnote">Main article: <a href="/wiki/List">List of NP-complete problems</a></div>
        <p>A decision problem <span class="mwe-math-mathml-a11y" style="display:none"><math style="display:none"><mi>C</mi></math></span><mjx-container><mjx-lazy></mjx-lazy></mjx-container> is NP-complete.<sup class="mw-ref reference" id="cite_ref-1"><a href="#cite_note-1">[1]</a></sup></p>
        <p>Legacy formula: <span class="mwe-math-element"><span class="mwe-math-mathml-a11y" style="display:none"><math><mi>X</mi></math></span><img class="mwe-math-fallback-image-inline" src="data:image/svg+xml;base64,PHN2Zz4=" alt="X"></span> stays SVG.</p>
        <div class="mw-heading"><h2 id="Formal_definition_and_related_complexity_classes">Formal definition and related complexity classes</h2><span class="mw-editsection">[edit]</span></div>
        <dl><dd>∀<i>x</i> ¬¬φ(<i>x</i>) → ¬¬∀<i>x</i> φ(<i>x</i>)</dd></dl>
        <ul><li>(φ ∨ θ)<sup>N</sup> is ¬(¬φ<sup>N</sup> ∧ ¬θ<sup>N</sup>)</li></ul>
        <table>
          <tr><th>Expression</th><th>Interpretation</th></tr>
          <tr>
            <td><span class="mwe-math-mathml-a11y" style="display:none"><math><mi>H</mi></math></span><mjx-container><mjx-lazy></mjx-lazy></mjx-container></td>
            <td>Initial head position in <span class="mwe-math-mathml-a11y" style="display:none"><math><mi>M</mi></math></span><mjx-container><mjx-lazy></mjx-lazy></mjx-container>.</td>
          </tr>
        </table>
        <ol class="references">
          <li id="cite_note-1"><span class="mw-cite-backlink" id="bl1"><a href="#cite_ref-1" rel="mw:referencedBy">↑</a></span> <cite class="citation book">Garey, M. (1979). <i>Computers and Intractability</i>.<span class="cs1-maint sf-hidden">CS1 maint: hidden warning</span></cite></li>
        </ol>
        <div class="navbox"><table><tr><td><a href="/wiki/P">Complexity classes navbox entry</a></td></tr></table></div>
      </div>
    </div>
    <div id="catlinks"><ul><li><a href="/wiki/Category:Complexity">Complexity theory</a></li></ul></div>
  </main>
</body>
</html>
"""


class TestPatchDSL(unittest.TestCase):
    def test_builtin_wpatch_files_load_and_match_urls(self) -> None:
        patches = load_patches()
        names = {p.name for p in patches}
        self.assertIn("wikipedia", names)
        self.assertIn("stackexchange", names)

        wiki_matches = match_patches("https://en.wikipedia.org/wiki/Cook%E2%80%93Levin_theorem", patches)
        self.assertEqual([p.name for p in wiki_matches], ["wikipedia"])
        self.assertEqual(wiki_matches[0].wait_delay, 2500)
        self.assertTrue(wiki_matches[0].skip_pure_formula)

        wiki_mobile = match_patches("https://zh.m.wikipedia.org/wiki/NP%E5%AE%8C%E5%85%A8", patches)
        self.assertEqual([p.name for p in wiki_mobile], ["wikipedia"])

        se_matches = match_patches("https://mathoverflow.net/questions/12345", patches)
        self.assertEqual([p.name for p in se_matches], ["stackexchange"])

        self.assertEqual(match_patches("https://example.com/blog/post", patches), [])

    def test_wpatch_parser_actions_glob_and_inject_css(self) -> None:
        dsl = """
        /* Sample custom site patch */
        @site demo-site {
          match: "https://*.example.org/docs/*";
          wait-delay: 1800ms;
          skip-pure-formula: false;
        }
        #main-title, .doc-body { extract: main; }
        .collapse { class-add: show open; class-remove: hidden; }
        img[loading="lazy"] { attr-remove: loading; attr-set: decoding "sync"; }
        span.hidden-math { style-remove: display visibility; dom: unwrap; }
        @phase inject { .popup { dom: remove; } }
        @inject-css {
          /* keep curly braces inside string safe */
          .doc-body .bi-trans-text::after { content: "}"; }
          @media (max-width: 600px) { .doc-body { padding: 0; } }
        }
        """
        patch = parse_wpatch(dsl, source="demo.wpatch")
        self.assertEqual(patch.name, "demo-site")
        self.assertTrue(patch.matches("https://docs.example.org/docs/intro"))
        self.assertFalse(patch.matches("https://example.com/docs/intro"))
        self.assertEqual(patch.wait_delay, 1800)
        self.assertEqual(patch.content_selector, "#main-title, .doc-body")
        self.assertIn('@media (max-width: 600px)', patch.inject_css)
        self.assertIn('content: "}"', patch.inject_css)

        # Verify DOM actions execute cleanly on a sample document
        from bs4 import BeautifulSoup
        from pipeline.patch_dsl import run_extract_patches, run_inject_patches

        soup = BeautifulSoup(
            '<div class="collapse hidden"></div>'
            '<img loading="lazy" src="a.png">'
            '<span class="hidden-math" style="display:none; color:red"><em>x</em></span>'
            '<div class="popup">Subscribe</div>',
            "lxml",
        )
        run_extract_patches(soup, "https://docs.example.org/docs/intro", [patch])
        div = soup.find("div", class_="collapse")
        self.assertIn("show", div["class"])
        self.assertIn("open", div["class"])
        self.assertNotIn("hidden", div["class"])
        img = soup.find("img")
        self.assertFalse(img.has_attr("loading"))
        self.assertEqual(img["decoding"], "sync")
        self.assertIsNone(soup.find("span", class_="hidden-math"))
        self.assertIsNotNone(soup.find("em"))
        # Inject phase removes .popup
        css, _ = run_inject_patches(soup, "https://docs.example.org/docs/intro", [patch])
        self.assertIsNone(soup.find("div", class_="popup"))
        self.assertIn(".doc-body", css)

    def test_wpatch_parser_rejects_invalid_syntax(self) -> None:
        bad_cases = [
            "p { dom: remove; }",  # Missing @site
            "@site empty { wait-delay: 100ms; }",  # Missing match:
            "@site bad { match: /x/; } :has(:has(a)) { dom: remove; }",  # Invalid nested :has()
            "@site bad { match: /x/; unknown-prop: 1; }",  # Unknown @site property
            "@site bad { match: /x/; } p { bogus: 1; }",  # Unknown declaration
            "@site bad { match: /x/; } @phase inject { p { extract: skip; } }",  # extract in inject phase
            "@site bad { match: /[unclosed/; }",  # Invalid regex
        ]
        for snippet in bad_cases:
            with self.assertRaises(PatchSyntaxError, msg=f"Should fail: {snippet}"):
                parse_wpatch(snippet, source="bad.wpatch")

    def test_wikipedia_wpatch_end_to_end_extract_and_inject(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            snap = tmp_path / "wiki.html"
            snap.write_text(SAMPLE_WIKIPEDIA_HTML, encoding="utf-8")
            blocks_json = tmp_path / "blocks.json"
            marked_html = tmp_path / "marked.html"

            cmd_extract(
                argparse.Namespace(
                    input=str(snap),
                    output=str(blocks_json),
                    marked_html=str(marked_html),
                    selector=None,
                    source_url=None,
                    glossary=None,
                    no_title=False,
                )
            )
            data = json.loads(blocks_json.read_text(encoding="utf-8"))
            marked_text = marked_html.read_text(encoding="utf-8")

            self.assertEqual(data["site_patches"], ["wikipedia"])
            self.assertEqual(data["container_selector"], "#firstHeading, #mw-content-text .mw-parser-output")

            # Fundraising banners, hidden CS1 warnings, and mjx-lazy stubs removed
            self.assertNotIn("centralNotice", marked_text)
            self.assertNotIn("frb-dialog", marked_text)
            self.assertNotIn("CS1 maint", marked_text)
            self.assertNotIn("mjx-lazy", marked_text)
            self.assertNotIn("mwe-math-mathml-a11y", marked_text)

            # Native <math> restored for Parsoid/MathJax and legacy fallback SVG preserved
            self.assertIn("<math><mi>C</mi></math>", marked_text)
            self.assertIn("mwe-math-fallback-image-inline", marked_text)

            texts = [b["source_text"] for b in data["blocks"]]
            htmls = [b["source_html"] for b in data["blocks"]]

            # Title, hatnote, and heading with `_related_` in id are all extracted
            self.assertIn("NP-completeness", texts)
            self.assertTrue(any("Main article:" in t for t in texts))
            self.assertIn("Formal definition and related complexity classes", texts)

            # Pure-formula dd & td skipped; formula-with-prose li & td kept
            self.assertFalse(any("∀" in t and "¬¬φ" in t for t in texts))
            self.assertTrue(any("(φ ∨ θ)" in t and "is" in t for t in texts))
            self.assertTrue(any("Initial head position" in t for t in texts))

            # Navbox & catlinks excluded from extracted blocks (navbox visually kept)
            self.assertFalse(any("Complexity classes navbox entry" in t for t in texts))
            self.assertFalse(any("Complexity theory" in t for t in texts))
            self.assertIn("Complexity classes navbox entry", marked_text)

            # sup.reference and .mw-cite-backlink frozen as [[KEEP_N]]; cite.citation unwrapped
            p_block = next(b for b in data["blocks"] if "A decision problem" in b["source_text"])
            self.assertIn("[[KEEP_0]]", p_block["source_html"])
            self.assertIn("[[KEEP_1]]", p_block["source_html"])
            ref_block = next(b for b in data["blocks"] if "Computers and Intractability" in b["source_text"])
            self.assertNotIn("<cite>", ref_block["source_html"])
            self.assertIn("[[KEEP_0]]", ref_block["source_html"])
            self.assertIn("mw-cite-backlink", ref_block["preserved_inline"]["[[KEEP_0]]"])
            self.assertNotIn('id="bl1"', ref_block["preserved_inline"]["[[KEEP_0]]"])

            # Inject stage appends Wikipedia @inject-css
            for blk in data["blocks"]:
                blk["translation_html"] = blk["source_html"]
            trans_json = tmp_path / "translated.json"
            trans_json.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            out_html = tmp_path / "bilingual.html"
            cmd_inject(
                argparse.Namespace(
                    marked_html=str(marked_html),
                    translations=str(trans_json),
                    output=str(out_html),
                    lang="zh-CN",
                    source_url=None,
                    keep_popups=False,
                )
            )
            final_html = out_html.read_text(encoding="utf-8")
            self.assertIn(".mw-parser-output .bi-trans-text cite", final_html)
            self.assertIn("Site Patch CSS", final_html)

    def test_pure_formula_detector(self) -> None:
        from bs4 import BeautifulSoup

        pure = BeautifulSoup("<dd>∀<i>x</i> ¬¬φ(<i>x</i>) → ¬¬∀<i>x</i> φ(<i>x</i>)</dd>", "lxml").find("dd")
        self.assertTrue(is_pure_formula_block(list(pure.children)))

        prose = BeautifulSoup("<li>(φ ∨ θ)<sup>N</sup> is ¬(¬φ<sup>N</sup> ∧ ¬θ<sup>N</sup>)</li>", "lxml").find("li")
        self.assertFalse(is_pure_formula_block(list(prose.children)))

    def test_cmd_patches_cli_output(self) -> None:
        import contextlib
        import io

        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            cmd_patches(argparse.Namespace(url="https://en.wikipedia.org/wiki/SAT", patches_dir=None, patch=None))
        out = json.loads(buf.getvalue())
        self.assertEqual(out["count"], 1)
        self.assertEqual(out["patches"][0]["name"], "wikipedia")


if __name__ == "__main__":
    unittest.main()

---
name: bilingual-webpage
description: >-
  Capture any webpage with single-file-cli (preserving layout, CSS, fonts,
  MathJax/KaTeX, code blocks, and images in a self-contained HTML file), perform
  full-context glossary-locked bilingual translation (Pass 1 global summary &
  glossary -> Pass 2 context-aware translation -> Pass 3 deterministic
  glossary/markup audit), inject Immersive-Translate-style red-underlined
  translations, verify rendering, and auto-publish to the user's GitHub Pages
  library (hahaleyile/Web-Translate -> https://hahaleyile.github.io/Web-Translate/)
  plus a standalone HTML artifact. Use whenever the user asks to translate a
  webpage bilingually or says "帮我做双语网页".
---

# Bilingual Webpage Workflow (`single-file-cli` + Full-Context Glossary + GitHub Pages)

End-to-end procedure to turn any URL into a self-contained, offline-safe
bilingual HTML page preserving original layout, styles, fonts, MathJax/KaTeX,
code blocks, and images, with full-document terminology consistency,
Immersive-Translate-style `#ee1f11` red-underlined translations under every
main-content paragraph, frozen cookie-banner removal, a floating
`双语 / 原文 / 译文` control bar, and automatic publishing to GitHub Pages.

## Default Publish Target

- **GitHub Repository**: `hahaleyile/Web-Translate`
- **GitHub Pages Base URL**: `https://hahaleyile.github.io/Web-Translate/`
- **Per-Article URL Pattern**: `https://hahaleyile.github.io/Web-Translate/pages/<slug>/index.html`

## Repository Scripts & Frontend Assets

Located in the repository root's `scripts/` and `web/` directories (relative to
this skill: `../../../scripts/` and `../../../web/`):

- [single-file-wrapper.mjs](../../../scripts/single-file-wrapper.mjs) — Node 22+
  compatible ESM wrapper for `single-file-cli@2.37+` (polyfills `CloseEvent` on
  Node 22).
- [bilingual_web.py](../../../scripts/bilingual_web.py) + `scripts/pipeline/` —
  Modular CLI with subcommands `capture`, `extract`, `plan-context`,
  `translate-api`, `audit`, `inject`, `verify`, `publish`, `patches`,
  `check-pages`, and `queue`.
- `patches/*.wpatch` — CSS-like site-patch DSL rules matched automatically by
  source URL (built-in `wikipedia.wpatch` and `stackexchange.wpatch`).
- [build_site.py](../../../scripts/build_site.py) — Static library builder
  reading templates and bookmark/reader assets from `web/` (`web/shared/`,
  `web/library/`, `web/reader/`).

## Prerequisites (Fresh VM Setup)

1. Check if `hahaleyile/Web-Translate` is already checked out (e.g.
   `/home/antigravity/hahaleyile/Web-Translate` or `/home/antigravity/Web-Translate`).
   Otherwise, if GitHub is connected (`gh auth status`), clone it:
   ```bash
   gh repo clone hahaleyile/Web-Translate /home/antigravity/Web-Translate -- --depth=1
   ```
2. Install dependencies inside the repo if `node_modules/single-file-cli` or
   `bs4`/`lxml` are missing:
   ```bash
   npm --prefix "$REPO" install
   pip install -q -r "$REPO/requirements.txt"
   ```

## Step-by-Step Procedure

Use a scratch directory (e.g. `<Artifact Directory Path>/scratch/bi_work`) for
intermediate files (`snapshot.html`, `blocks.json`, `marked.html`,
`translated.json`, verification screenshots).

### 1. Capture self-contained plain HTML

```bash
python3 "$REPO/scripts/bilingual_web.py" capture \
  "<URL>" -o "$WORK/snapshot.html" --wait-delay 2000
```

- Uses standard plain HTML (`--compress-content=false`), **not** SingleFileZ ZIP.
- Keeps responsive `@media` CSS, strips ad/tracker iframes, disables SingleFile
  meta CSP, and relaxes Node TLS verification for older subresource hosts.
- URL-matched `patches/*.wpatch` rules automatically supply recommended
  `wait-delay` when `--wait-delay` is omitted. For MathJax/KaTeX or slow SPAs,
  pass `--wait-delay 2500`.

### 2. Extract main-content translatable blocks

```bash
python3 "$REPO/scripts/bilingual_web.py" extract \
  "$WORK/snapshot.html" \
  -o "$WORK/blocks.json" \
  --marked-html "$WORK/marked.html"
```

- Auto-applies URL-matched `patches/*.wpatch` rules (e.g., `wikipedia.wpatch`
  automatically selects `#firstHeading` + `.mw-parser-output`, removes
  fundraising banners & `.cs1-maint`, restores native MathML from lazy MathJax,
  skips `.navbox` & pure-formula cells, includes `.hatnote`, freezes
  `sup.reference`/`.mw-cite-backlink`, and keeps `cite.citation` upright;
  `stackexchange.wpatch` selects multi-container Q&A blocks).
- Inspect/test patches with `python3 "$REPO/scripts/bilingual_web.py" patches --url "<URL>"`.
- Override with `--selector "<CSS selector>"`, `--patch <file.wpatch>`, or
  `--no-site-patch` if needed; pass `--glossary <file>` if the user supplied
  custom terminology.

### 3. Pass 1 — Full-Article Context & Glossary Lock (Required Before Translating)

Read the full article in `$WORK/blocks.json` and populate `translation_context`:
- `domain`, `tone`, `summary` (200–350 chars in Chinese), `glossary` (canonical
  term mappings), `keep_english` (acronyms, languages, tool/project names), `notes`.

### 4. Pass 2 — Context-Aware Translation

- **Agent translation (default, no API key required)**: Populate every block's
  `translation_html` in `$WORK/blocks.json` strictly following
  `translation_context.glossary` and `keep_english`, saving to
  `$WORK/translated.json`.
  - For long articles (`> 40` blocks), process sequentially while carrying
    `translation_context` + last 2–3 translated blocks for continuity.
  - Preserve every `<a data-l="N">...</a>`, `<em>`, `<strong>`, `<code>`, and
    every `[[KEEP_N]]` placeholder verbatim.
- **Optional unattended API mode**:
  ```bash
  OPENAI_API_KEY=... python3 "$REPO/scripts/bilingual_web.py" \
    translate-api "$WORK/blocks.json" -o "$WORK/translated.json" --auto-fix-glossary
  ```

### 5. Pass 3 — Deterministic Glossary & Markup Audit

```bash
python3 "$REPO/scripts/bilingual_web.py" audit "$WORK/translated.json" --strict
```

Confirm `"passed": true` (zero untranslated blocks, zero dropped placeholders,
zero dropped links, zero glossary or `keep_english` drift). Fix flagged blocks
and re-run until `passed: true`.

### 6. Inject bilingual blocks & verify visual rendering

```bash
python3 "$REPO/scripts/bilingual_web.py" inject \
  "$WORK/marked.html" "$WORK/translated.json" -o "$WORK/bilingual.html"

python3 "$REPO/scripts/bilingual_web.py" verify \
  "$WORK/bilingual.html" \
  --translations "$WORK/translated.json" \
  --screenshots "$WORK/shots"
```

Inspect `$WORK/shots/desktop_top.png`, `desktop_mid.png`, and `mobile_top.png`
with `view_file` and verify `external_* == 0`, `blank_placeholder_images == 0`,
`audit.passed == true`, `browser_errors == []`, and `interactive_checks` all `true`.

### 7. Publish to GitHub Pages (`hahaleyile/Web-Translate`) & Present to User

1. Check GitHub connectivity with `gh auth status`.
   - If the `github` plugin is not connected in the current conversation, deliver
     the local standalone HTML artifact AND show `<plugin-card catalog-id="github"></plugin-card>`
     so the user can connect GitHub if they want it pushed to Pages.
2. When GitHub is connected:
   - Pull latest `main` in `$REPO` (`git pull --rebase origin main`).
   - Run `publish` and validate the Pages build locally:
     ```bash
     python3 "$REPO/scripts/bilingual_web.py" publish "$WORK/bilingual.html" \
       --translations "$WORK/translated.json" \
       --repo-dir "$REPO" \
       --pages-base-url "https://hahaleyile.github.io/Web-Translate"

     python3 "$REPO/scripts/build_site.py" \
       --pages-dir "$REPO/pages" \
       --output-dir "$WORK/_site_check" \
       --repo-url "https://github.com/hahaleyile/Web-Translate"
     ```
   - Commit `pages/<slug>/` and push to `main`:
     ```bash
     git -C "$REPO" add pages/
     git -C "$REPO" commit -m "Add bilingual page: <title_en>"
     git -C "$REPO" push origin main
     ```
     (If direct push to `main` is blocked by branch protection/policy, push a
     feature branch and open a PR with `gh pr create`.)
   - Wait briefly and check the CI/CD Pages deployment status:
     ```bash
     gh run list -R hahaleyile/Web-Translate --limit 3 \
       --json databaseId,workflowName,status,conclusion,url
     ```
   - Create an actionable `.url.json` artifact (`UserFacing: true`) pointing to
     the live GitHub Pages article URL
     `https://hahaleyile.github.io/Web-Translate/pages/<slug>/index.html` and
     mention the library homepage `https://hahaleyile.github.io/Web-Translate/`.
3. Also provide the standalone local HTML artifact in `<Artifact Directory Path>`
   (registered with `write_to_file` + `ArtifactMetadata: { UserFacing: true, RequestFeedback: false }`)
   if the user wants instant side-pane browsing before Pages finishes deploying.

## Unattended Queue / PR Mode (Antigravity Automations)

When running as a scheduled cloud automation against the GitHub Issues queue
(see `docs/automation-setup.md`), GitHub Actions (`Capture Queue Snapshot`)
handles public-internet `single-file-cli` capture only and stages raw
`.wt_capture/issue-<N>/{snapshot.html,request.json}` on branch
`translate/issue-<N>` (swapping `to-translate` -> `snapshot-ready`), so the
unattended agent needs **zero outbound internet outside `github.com`**:

1. Bootstrap `bs4` + `html5lib` offline if missing (no `pypi.org` or `npmjs.org`
   needed; `make_soup` uses `lxml` -> `html5lib` -> `html.parser`, so omitted
   HTML5 closing tags like `<th>A<th>B</tr>` parse identically to Chrome):
   ```bash
   python3 -c "import bs4, html5lib" 2>/dev/null || \
     pip install -q --no-index --find-links "$REPO/vendor/wheels" \
       beautifulsoup4 soupsieve typing-extensions html5lib webencodings six
   ```
2. Fetch open `snapshot-ready` issues and plan a deduplicated FIFO batch:
   ```bash
   gh issue list -R hahaleyile/Web-Translate --label snapshot-ready --state open \
     --limit 50 --json number,title,body,url > "$WORK/issues.json"
   python3 "$REPO/scripts/bilingual_web.py" queue \
     --issues-json "$WORK/issues.json" --pages-dir "$REPO/pages" --limit 3
   ```
3. Close already-archived duplicates (commenting their live Pages URL and
   swapping `snapshot-ready` -> `published`).
4. For each pending issue `#N`:
   - Fetch and check out `translate/issue-<N>` with an explicit refspec
     (`git fetch origin "+refs/heads/translate/issue-<N>:refs/remotes/origin/translate/issue-<N>"`)
     and `git rebase origin/main`.
   - Read `.wt_capture/issue-<N>/request.json` and run **Step 2 (`extract`)**
     directly on `.wt_capture/issue-<N>/snapshot.html` (inspecting DOM, tuning
     `--selector`, or adding a new `patches/<site>.wpatch` if extraction needs
     site-specific cleanup), followed by Steps 3–6 (Pass 1/2/3 `audit --strict`,
     `inject`, offline Playwright `verify`, and `publish` to `pages/<slug>/`).
   - Remove staging files (`git rm -rf .wt_capture`), validate with
     `bilingual_web.py check-pages --pages-dir "$REPO/pages" --changed-from origin/main --strict`
     and `build_site.py`, push `translate/issue-<N>`, open a PR with
     `--label auto-merge` and `Closes #<N>`, and swap `snapshot-ready` -> `in-review`.
5. GitHub Actions (`PR Quality Gate`) automatically merges high-confidence PRs
   (0 errors, 0 warnings) and deploys Pages via `workflow_run`, while labeling
   PRs with soft warnings (unseen domain without `.wpatch`, new `.wpatch`, `> 3 MB`)
   as `needs-review` and moving the linked Project #3 card to `Manual Review`.
6. On unrecoverable extraction/snapshot failures, do not push low-quality pages;
   comment diagnostic details on `#N`, swap `snapshot-ready` -> `needs-manual`,
   and move on to the next issue.

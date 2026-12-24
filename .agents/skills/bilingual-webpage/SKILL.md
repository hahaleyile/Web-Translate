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

### 7. Publish to GitHub Pages (`hahaleyile/Web-Translate`, `pages` branch) & Present to User

> **Branch Architecture**: `main` stores **functional code only** (`scripts/`,
> `web/`, `patches/`, `vendor/`, `.github/`); all archived bilingual pages live
> on the dedicated orphan **`pages`** branch (`pages/<slug>/{index.html,meta.json}`).
> Never commit archived `pages/` files to `main`.

1. Check GitHub connectivity with `gh auth status`.
   - If the `github` plugin is not connected in the current conversation, deliver
     the local standalone HTML artifact AND show `<plugin-card catalog-id="github"></plugin-card>`
     so the user can connect GitHub if they want it pushed to Pages.
2. When GitHub is connected:
   - Keep `$REPO` on `main` and check out the `pages` archive branch in a clean
     temporary git worktree:
     ```bash
     git -C "$REPO" fetch origin "+refs/heads/main:refs/remotes/origin/main" "+refs/heads/pages:refs/remotes/origin/pages"
     git -C "$REPO" pull --rebase origin main
     PAGES_WT="$WORK/pages_wt"
     git -C "$REPO" worktree remove --force "$PAGES_WT" 2>/dev/null || rm -rf "$PAGES_WT"
     git -C "$REPO" worktree add -B pages "$PAGES_WT" origin/pages
     ```
   - Run `publish` into `$PAGES_WT` and validate the combined Pages build locally:
     ```bash
     python3 "$REPO/scripts/bilingual_web.py" publish "$WORK/bilingual.html" \
       --translations "$WORK/translated.json" \
       --repo-dir "$PAGES_WT" \
       --pages-base-url "https://hahaleyile.github.io/Web-Translate"

     python3 "$REPO/scripts/build_site.py" \
       --pages-dir "$PAGES_WT/pages" \
       --output-dir "$WORK/_site_check" \
       --repo-url "https://github.com/hahaleyile/Web-Translate"
     ```
   - Commit `pages/<slug>/` on the `pages` branch, push to `origin pages`, and
     clean up the worktree:
     ```bash
     git -C "$PAGES_WT" add pages/
     git -C "$PAGES_WT" commit -m "Add bilingual page: <title_en>"
     git -C "$PAGES_WT" push origin pages
     git -C "$REPO" worktree remove --force "$PAGES_WT"
     ```
     (If direct push to `pages` is blocked, push a feature branch off
     `origin/pages` and open a PR with `gh pr create --base pages`.)
   - Pushing to `pages` triggers `Pages Branch Updated` → `Deploy Bilingual Pages to GitHub Pages`
     on `main`. Check deployment status with:
     ```bash
     gh run list -R hahaleyile/Web-Translate --limit 4 \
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
`translate/issue-<N>` (branched off **`pages`**), swapping `to-translate` ->
`snapshot-ready`, so the unattended agent needs **zero outbound internet
outside `github.com`**:

1. Sync `main` & `origin/pages` and bootstrap `bs4` + `html5lib` offline if
   missing (`make_soup` uses `lxml` -> `html5lib` -> `html.parser`, so omitted
   HTML5 closing tags like `<th>A<th>B</tr>` parse identically to Chrome):
   ```bash
   git fetch origin "+refs/heads/main:refs/remotes/origin/main" "+refs/heads/pages:refs/remotes/origin/pages"
   git checkout main && git pull --rebase origin main
   python3 -c "import bs4, html5lib" 2>/dev/null || \
     pip install -q --no-index --find-links "$REPO/vendor/wheels" \
       beautifulsoup4 soupsieve typing-extensions html5lib webencodings six
   ```
2. Mount a read-only worktree of `origin/pages` at `/tmp/wt_pages_base`, fetch
   open `snapshot-ready` issues, and plan a deduplicated FIFO batch:
   ```bash
   git worktree add --detach /tmp/wt_pages_base origin/pages
   gh issue list -R hahaleyile/Web-Translate --label snapshot-ready --state open \
     --limit 50 --json number,title,body,url > "$WORK/issues.json"
   python3 "$REPO/scripts/bilingual_web.py" queue \
     --issues-json "$WORK/issues.json" --pages-dir /tmp/wt_pages_base/pages --limit 3
   ```
3. Close already-archived duplicates (commenting their live Pages URL and
   swapping `snapshot-ready` -> `published`).
4. For each pending issue `#N`:
   - Keep `$REPO` on `main` and check out `translate/issue-<N>` in a separate
     worktree `/tmp/wt_branch_<N>` rebased onto `origin/pages`:
     ```bash
     git fetch origin "+refs/heads/translate/issue-<N>:refs/remotes/origin/translate/issue-<N>"
     git worktree add -B "translate/issue-<N>" "/tmp/wt_branch_<N>" "origin/translate/issue-<N>"
     git -C "/tmp/wt_branch_<N>" rebase origin/pages
     ```
   - Read `/tmp/wt_branch_<N>/.wt_capture/issue-<N>/request.json` and run
     **Step 2 (`extract`)** on `snapshot.html`, followed by Steps 3–6 (Pass
     1/2/3 `audit --strict`, `inject`, offline Playwright `verify`, and
     `publish --repo-dir /tmp/wt_branch_<N>`).
   - Remove staging files (`git -C /tmp/wt_branch_<N> rm -rf .wt_capture`),
     validate with
     `bilingual_web.py check-pages --pages-dir /tmp/wt_branch_<N>/pages --changed-from origin/pages --patches-dir "$REPO/patches" --strict`
     and `build_site.py`, push `translate/issue-<N>`, open a PR targeting
     **`--base pages`** with `--label auto-merge` and `Closes #<N>`, swap
     `snapshot-ready` -> `in-review`, and remove the temporary worktree.
5. GitHub Actions (`Pages PR Quality Gate` -> `content-gate-reusable.yml@main`)
   automatically merges high-confidence PRs (0 errors, 0 warnings) into `pages`,
   explicitly closes linked issues (`published` -> Project #3 `Done`), and
   triggers `deploy-pages.yml` on `main`. PRs with soft warnings are labeled
   `needs-review` and moved to `Manual Review`.
6. On unrecoverable extraction/snapshot failures, do not push low-quality pages;
   comment diagnostic details on `#N`, swap `snapshot-ready` -> `needs-manual`,
   and move on to the next issue.

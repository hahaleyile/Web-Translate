# 自动化翻译队列、Kanban 看板与 PR 分级门禁配置指南

本指南帮助你用 3 分钟完成整套「**一键收藏投递 → GitHub Issues/Projects 看板管理 → Antigravity `/automation` 定期无人值守翻译 → PR 质量门禁分级自动合并 → GitHub Pages 自动上线**」闭环。

## 整体流程

```text
浏览网页 ──▶ Violentmonkey 一键投递（Alt+Shift+T / 静默投递）
                │  POST /repos/hahaleyile/Web-Translate/issues (label: to-translate)
                ▼
     GitHub Actions: Capture Queue Snapshot（有公网，仅做多策略 capture，不跑 extract）
     ├─ 查重已归档 → 自动评论链接并关单 (published)
     ├─ 抓取失败（登录墙/反爬/空页）→ 标 needs-manual → 看板自动移至 Manual Review
     └─ 成功 → 推原始 snapshot.html 到临时分支 translate/issue-<N>/.wt_capture/
               并将 Issue 换标为 snapshot-ready
                │
                ▼
     Antigravity 云端 /automation（零外网依赖，仅访问 github.com + 本地离线 vendor/wheels）
     ├─ 检出 translate/issue-<N>，亲自执行 extract（可按 DOM 调 --selector 或补 .wpatch）
     ├─ Pass 1 术语锁定 → Pass 2 精翻 → Pass 3 audit --strict → inject → Playwright verify → publish
     └─ 清理 .wt_capture/ → 提 PR（auto-merge + Closes #<N>）→ Issue 换标 in-review（进 In Progress）
                │
                ▼
     GitHub Actions: PR Quality Gate (~20s)
     ├─ ❌ 阻塞错误（外链/空白图/残留 .wt_capture/单测失败）── 阻止合并
     ├─ 🟡 软告警（新域名无 .wpatch / >3MB / 改动代码）── 标 needs-review → 看板自动移至 Manual Review
     └─ 🟢 高置信度（0 错误 · 0 告警 · 已知域名或命中补丁）── 自动 Squash 合并 ──▶ 部署 Pages + 关单进 Done
```

---

## 第一步：安装 Violentmonkey 一键投递脚本

1. 在浏览器中安装 [Violentmonkey（暴力猴）](https://violentmonkey.github.io/) 扩展。
2. 点击下方原始链接直接触发 Violentmonkey 安装界面：
   - **一键安装链接**：https://raw.githubusercontent.com/hahaleyile/Web-Translate/main/userscript/web-translate-queue.user.js
3. 为实现**一键静默投递**（不跳转页面、直接后台创建 Issue），创建一个最小权限的 **Fine-Grained Personal Access Token**：
   - 打开 GitHub → **Settings** → **Developer settings** → **Personal access tokens** → **Fine-grained tokens** → **Generate new token**。
   - **Repository access**：选择 **Only select repositories** → 仅勾选 `hahaleyile/Web-Translate`。
   - **Permissions → Repository permissions**：
     - **Issues**：`Read and write`
     - **Metadata**：`Read-only`（自动勾选）
     - 其他全部保持 `No access`。
   - 生成后复制 `github_pat_...`。
4. 在任意网页按 **`Alt + Shift + T`**（或点击 Violentmonkey 扩展图标 → `⚙️ 配置 GitHub Token / 仓库`），粘贴 Token 并保存即可。

> **免 Token 兜底**：如果暂不配置 Token，按 `Alt + Shift + T` 依然可以打开悬浮窗并点击「免 Token 预填提交 ↗」，自动跳转到预填好标题、清洗后 URL、标签和备注的 GitHub Issue 表单页。

### 常用投递方式
- **`Alt + Shift + T`**：打开悬浮弹窗，可填写可选的 `期望标签`、`术语提示`、`备注`，并自动实时检测该链接是否已归档或已在队列中。
- **Violentmonkey 菜单 → `⚡ 静默一键投递（跳过弹窗）`**：不弹窗，自动查重后直接投递当前页面。
- **手动网页提交**：直接打开 https://github.com/hahaleyile/Web-Translate/issues/new/choose 选择「网页双语翻译请求」模板。

---

## 第二步：搭建 GitHub Projects Kanban 看板（约 1 分钟）

仓库已预置好队列与 PR 标签：`to-translate`、`in-review`、`published`、`needs-manual`、`auto-merge`、`needs-review`。你可以用 GitHub Projects 给它们套上可视化的 Kanban 看板：

1. 打开 https://github.com/hahaleyile/Web-Translate/projects → **New project** → 选择 **Board（看板）** 模板，命名为 `Web-Translate 翻译队列`。
2. 将默认状态列调整为 4 列：
   - `📥 待翻译`
   - `👀 待审核`
   - `✅ 已上线`
   - `⚠️ 需人工处理`
3. 点击看板右上角 `···` → **Workflows**，启用内置自动化规则：
   - **Auto-add to project**：选择仓库 `hahaleyile/Web-Translate`，筛选条件填 `is:issue label:to-translate`，目标列设为 `Todo`（或 `📥 待翻译`）。
   - **Pull request linked to issue**：当 Automation 提 PR 并带 `Closes #<N>` 时自动移到 `In Progress`（或 `👀 待审核`）。
   - **Item closed**：当 PR 合并触发 `Closes #<N>` 自动关单时，卡片自动滑入 `Done`（或 `✅ 已上线`）。
4. **开启 `Manual Review` 列自动流转（[`.github/workflows/project-board-sync.yml`](../.github/workflows/project-board-sync.yml)）**：
   - GitHub Projects 内置 Workflows 无法按标签自动改列，本仓库已内置 [`project-board-sync.yml`](../.github/workflows/project-board-sync.yml)（并联动 [`pr-check.yml`](../.github/workflows/pr-check.yml)），在 Issue 被打 `needs-manual` 标签或关联 PR 命中软告警被打 `needs-review` 时，自动将 Project `#3` 中的卡片移到 **`Manual Review`** 列（并在打 `in-review` / `to-translate` / `published` 时同步状态）。
   - 要激活此同步，只需配置 1 个 Actions Secret：
     1. 打开 [GitHub Tokens (classic) → Generate new token](https://github.com/settings/tokens/new)，**只需勾选 `project` 这一项权限**（公开仓库无需勾 `repo`）。
     2. 打开仓库 **Settings → Secrets and variables → Actions → New repository secret**，名称填 `PROJECT_TOKEN`，粘贴该 Token 即可（未配置时脚本会安全跳过，不影响 PR 门禁与 Pages 部署）。

---

## 第三步：PR 质量门禁与分级自动合并规则

每次提交 PR 到 `main` 时，[`.github/workflows/pr-check.yml`](../.github/workflows/pr-check.yml) 会自动运行（约 20 秒）并在 PR 下方维护一条固定评论（`<!-- web-translate-pr-check -->`）：

| 检查等级 | 触发条件 | CI 状态 | 合并行为 |
|---|---|---|---|
| **❌ 阻塞错误** | 单元测试失败、`build_site.py` 构建失败、缺 `index.html`/`meta.json`、存在未内联外链（图片/CSS/JS）、存在空白 SVG 占位图、缺少悬浮阅读条、`source_url` 与书库重复、单文件 `> 10 MB` | 红色失败 | **阻止合并** |
| **🟡 分级告警** | 硬性检查全绿，但命中任一项：① 首次归档的**新域名**且未命中 `patches/*.wpatch`；② 单文件体积 `> 3 MB`；③ 双语段落 `< 3` 段；④ 长文（`>= 8` 段）但 `glossary_count == 0`；⑤ PR 修改了 `pages/` 以外的代码/补丁或删除了旧归档 | 绿色通过 | 自动加贴 `needs-review` 标签，**保留 PR 等你抽查后手动点击 Merge** |
| **🟢 高置信度** | 硬性检查全绿、**0 告警**、同仓非草稿 PR、且带有 `auto-merge` 标签（已知域名或命中 `.wpatch` 补丁的纯页面归档） | 绿色通过 | 自动 `squash` 合并并删除分支 → 自动把关联 Issue 换标为 `published` 并关单 → [`deploy-pages.yml`](../.github/workflows/deploy-pages.yml) 通过 `workflow_run` 自动部署到 GitHub Pages |

---

## 第四步：配置 Antigravity `/automation` 定时巡检

> **为什么拆成两段（Actions 只抓快照，AGY 负责 `extract` 到 `publish`）？**
> Antigravity Cloud Remote Automations 默认禁止向未登记的外部域名发起 HTTP/HTTPS 出站请求（仅放行已连接的 `github.com`），因此由拥有完整公网的 [`.github/workflows/capture-snapshot.yml`](../.github/workflows/capture-snapshot.yml) 专门负责多策略抓取原始 `snapshot.html` 并推到临时分支 `translate/issue-<N>`，同时仓库内置 364 KB 纯 Python 离线包 [`vendor/wheels/`](../vendor/wheels/)（含 `bs4`/`soupsieve`/`typing-extensions`/`html5lib`/`webencodings`/`six`，无 `lxml` 时自动使用符合 WHATWG HTML5 规范的 `html5lib`，彻底避免 `html.parser` 在省略闭合标签表格上的嵌套误解析）。
> 这样 AGY 云端 `/automation` **全程只需访问 `github.com`**、**0 外网白名单维护**，同时保留了 AGY 亲自执行 `extract`、现场分析 DOM、调 `--selector` 甚至编写新 `.wpatch` 与本地 Playwright 截图验证的全部容错能力。

1. 在 Antigravity 中打开（或创建）关联了 `hahaleyile/Web-Translate` 仓库和 **GitHub 插件** 的 Project（仓库已内置 [`.agents/environment.json`](../.agents/environment.json) 自动从 `vendor/wheels/` 离线安装依赖）。
2. 新建一个 `/automation`（建议频率：**每 6 小时** 或 **每日 2 次**，例如 `0 9,21 * * *`，时区 `CRON_TZ=Asia/Shanghai`）。
3. **先手动试跑一次（Test Run）** 确认权限与流程通畅。
4. 将下方完整 Prompt 直接复制粘贴到 Automation 指令框中：

````markdown
你是 `hahaleyile/Web-Translate` 仓库的定期双语网页归档自动化代理。请先阅读工作区技能 `.agents/skills/bilingual-webpage/SKILL.md` 并严格遵守其中的三阶段翻译、术语锁定与验证规范。

说明：GitHub Actions (`Capture Queue Snapshot`) 已在公网环境完成网页抓取，并将原始 `snapshot.html` 与 `request.json` 暂存在独立分支 `translate/issue-<N>` 的 `.wt_capture/issue-<N>/` 目录中，同时将 Issue 标签从 `to-translate` 改为 `snapshot-ready`。本任务全程无需访问除 `github.com` 外的任何外网，也无需运行 `npm install` 或联网 `pip install`。

请按以下步骤执行本次队列巡检：

1. **同步主干并离线安装 Python 依赖**
   - 切换到 `main` 分支并执行 `git fetch origin && git checkout main && git pull --rebase origin main`。
   - 检查 `bs4` 与 `html5lib` 是否可用；若未安装，执行**纯离线安装**（0 外网请求，约 0.5 秒）：
     ```bash
     python3 -c "import bs4, html5lib" 2>/dev/null || pip install -q --no-index --find-links vendor/wheels beautifulsoup4 soupsieve typing-extensions html5lib webencodings six
     ```
   - 拉取已备好快照的待翻译队列（FIFO 顺序，每次最多处理 3 篇）：
     ```bash
     gh issue list -R hahaleyile/Web-Translate --label snapshot-ready --state open --limit 50 --json number,title,body,url > /tmp/wt_issues.json
     python3 scripts/bilingual_web.py queue --issues-json /tmp/wt_issues.json --pages-dir pages --limit 3
     ```
   - 若 `pending_count == 0` 且 `duplicate_count == 0`，直接结束并简要汇报“当前无 `snapshot-ready` 待处理任务”。

2. **清理重复 Issue**
   - 对 `duplicates` 中已归档的 Issue：评论现有在线阅读链接（`existing_live_url`），移除 `snapshot-ready`、加上 `published` 标签并关闭该 Issue。
   - 对 `duplicates` 中队列内重复的 Issue：评论指出重复的早期 Issue 编号并关闭。

3. **逐篇处理 `pending` 中的快照（最多 3 篇，每篇独立分支与独立 PR）**
   对每条任务（记 Issue 编号为 `N`）：
   - 检出 Actions 预备好的暂存分支并变基到最新 `origin/main`（使用完整 refspec 兼容单分支浅克隆）：
     ```bash
     git fetch origin "+refs/heads/translate/issue-${N}:refs/remotes/origin/translate/issue-${N}"
     git checkout -B "translate/issue-${N}" "origin/translate/issue-${N}"
     git rebase origin/main
     ```
   - 读取 `.wt_capture/issue-${N}/request.json`（获取 `url`、`tags`、`glossary_hint`、`note`）并确认 `.wt_capture/issue-${N}/snapshot.html` 存在。
   - 在 `/tmp/wt_work_${N}` 中完成全流程：
     1. **`extract`（你来掌控 DOM 质量）**：
        - 运行 `python3 scripts/bilingual_web.py extract ".wt_capture/issue-${N}/snapshot.html" --source-url "<url>" -o "$WORK/blocks.json" --marked-html "$WORK/marked.html"`（若 `request.json` 含 `glossary_hint`，先写为临时 JSON 通过 `--glossary` 传入）。
        - 仔细检查抽出的 `block_count` 和开头/结尾段落：若新站点默认选择器漏掉正文、混入导航/侧栏或弹窗噪点，你可以直接检查 `snapshot.html` 的 DOM 结构，用 `--selector` 精调或补充新的 `patches/<site>.wpatch` 后重新 `extract`（新增 `.wpatch` 时 PR 门禁会自动标 `needs-review` 供人工确认）。
     2. **三阶段翻译**：
        - Pass 1 通读全文完成 `translation_context` 术语锁定（尊重用户 `glossary_hint` 与 `note`）→ Pass 2 上下文感知精翻写入 `$WORK/translated.json` → Pass 3 执行 `python3 scripts/bilingual_web.py audit "$WORK/translated.json" --strict`，必须 `"passed": true`（若有漏翻/术语漂移/丢占位符，原地修复直至全绿）。
     3. **注入、离线验证与归档**：
        - `python3 scripts/bilingual_web.py inject "$WORK/marked.html" "$WORK/translated.json" -o "$WORK/bilingual.html"`
        - `python3 scripts/bilingual_web.py verify "$WORK/bilingual.html" --translations "$WORK/translated.json" --screenshots "$WORK/shots"`（确认 `external_* == 0`、`blank_placeholder_images == 0`、`audit.passed == true`、`browser_errors == []`，并核对截图无明显遮挡错位）。
        - `python3 scripts/bilingual_web.py publish "$WORK/bilingual.html" --translations "$WORK/translated.json" --repo-dir .`（若 `request.json` 含 `tags`，通过 `--tags` 传入）。
     4. **清理暂存快照并执行本地门禁自检**：
        ```bash
        git rm -rf ".wt_capture"
        python3 scripts/bilingual_web.py check-pages --pages-dir pages --changed-from origin/main --strict
        python3 scripts/build_site.py --pages-dir pages --output-dir /tmp/_site_check --repo-url "https://github.com/hahaleyile/Web-Translate"
        ```
   - 若自检全部通过：
     - 提交 `pages/<slug>/`（以及如有必要的 `.wpatch`）与 `.wt_capture` 删除记录，强制推送（因已 rebase）到分支 `translate/issue-${N}`：
       ```bash
       git add -A
       git commit -m "feat(page): <title_en> (#${N})"
       git push --force-with-lease origin "translate/issue-${N}"
       ```
     - 创建 PR（标题 `feat(page): <中文标题> (#${N})`，正文包含中文摘要、术语表数量、质检结果及 `Closes #${N}`），并打上 `auto-merge` 标签：
       ```bash
       gh pr create -R hahaleyile/Web-Translate --base main --head "translate/issue-${N}" --label auto-merge --title "..." --body "..."
       ```
     - 更新原 Issue `#N`：移除 `snapshot-ready`、添加 `in-review` 标签，并评论附上 PR 链接。
   - 若抽取或校验遇到无法修复的问题（如快照本身是登录墙/残缺正文）：
     - 清理未提交改动并切回 `main`，不要强行提低质量 PR；
     - 在 Issue `#N` 下评论具体诊断原因，移除 `snapshot-ready` 并添加 `needs-manual` 标签（看板将自动移入 `Manual Review`），继续处理下一篇。

4. **结束汇报**
   - 切回 `main` 分支，输出本次处理的简要汇总表（已建 PR / 已去重 / 需人工处理 / 顺延剩余数）。
````

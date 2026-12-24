# 自动化翻译队列、Kanban 看板与 PR 分级门禁配置指南

本指南帮助你用 3 分钟完成整套「**一键收藏投递 → GitHub Issues/Projects 看板管理 → Antigravity `/automation` 定期无人值守翻译 → PR 质量门禁分级自动合并 → GitHub Pages 自动上线**」闭环。

## 整体流程（代码 `main` 与归档 `pages` 双分支解耦）

```text
浏览网页 ──▶ 浏览器一键投递（Chrome MV3 扩展原生右键一级菜单 / Violentmonkey v1.2.0 / Alt+Shift+S）
                │  POST /repos/hahaleyile/Web-Translate/issues (label: to-translate)
                ▼
     GitHub Actions: Capture Queue Snapshot（在 main 运行，仅做多策略 capture，不跑 extract）
     ├─ 对照 pages 分支查重（已归档直接关单 published；无效链接标 needs-manual）
     ├─ 抓取失败（登录墙/反爬/限流）→ 标 needs-manual → 看板自动移至 Manual Review
     └─ 成功 → 基于 pages 分支切出 translate/issue-<N>，推送 .wt_capture/issue-<N>/snapshot.html
               并将 Issue 换标为 snapshot-ready
                │
                ▼
     Antigravity 云端 /automation（零外网依赖，仅访问 github.com + 离线 vendor/wheels）
     ├─ main 保持纯代码，用 git worktree 检出 translate/issue-<N>（基于 pages）
     ├─ 亲自执行 extract（html5lib 规范解析，可按 DOM 调 --selector）→ Pass 1/2/3 → inject → Playwright verify → publish
     └─ 清理 .wt_capture/ → 提 PR 到 --base pages（auto-merge + Closes #<N>）→ Issue 换标 in-review
                │
                ▼
     GitHub Actions: Pages PR Quality Gate（复用 main 门禁逻辑，~20s）
     ├─ ❌ 阻塞错误（外链/空白图/残留 .wt_capture/单测失败）── 阻止合并
     ├─ 🟡 软告警（新域名无 .wpatch / >3MB / 修改非 pages 文件）── 标 needs-review → 看板自动移至 Manual Review
     └─ 🟢 高置信度（0 错误 · 0 告警）── 自动 Squash 合并至 pages + 显式关单进 Done
                │
                ▼
     GitHub Actions: Deploy Bilingual Pages（在 main 运行，拼合 main 代码 + pages 归档 → 上线 GitHub Pages）
```

---

## 第一步：安装一键投递客户端（二选一）

两种方式共用同一枚最小权限的 GitHub **Fine-Grained Personal Access Token**：
- 打开 GitHub → **Settings** → **Developer settings** → **Personal access tokens** → **Fine-grained tokens** → **Generate new token**。
- **Repository access**：选择 **Only select repositories** → 仅勾选 `hahaleyile/Web-Translate`。
- **Permissions → Repository permissions**：
  - **Issues**：`Read and write`
  - **Metadata**：`Read-only`（自动勾选）
  - 其他全部保持 `No access`。
- 生成后复制 `github_pat_...`（仅保存在浏览器本地扩展存储，不上传第三方）。

### 方式 A（推荐）：Chrome / Edge MV3 原生扩展（右键菜单一级入口）

无需依赖油猴，直接像 `SingleFile` / `Save to Zotero` 一样出现在**浏览器原生右键菜单一级**（零子菜单折叠、零双菜单冲突）：

1. 获取本仓库中的 [`extension/`](../extension/) 目录（例如 `git clone --depth=1 https://github.com/hahaleyile/Web-Translate.git` 后保留本地路径，或在 GitHub 下载仓库 ZIP 解压出 `extension/` 文件夹放到固定位置）。
2. 在 Chrome / Edge / Brave 打开 `chrome://extensions/`（Edge 为 `edge://extensions/`）。
3. 打开右上角 **开发者模式（Developer mode）**。
4. 点击 **加载已解压的扩展程序（Load unpacked）**，选中 `extension/` 文件夹即可完成安装。
5. 点击浏览器右上角扩展图标 → 切到 **配置** 页粘贴 Fine-Grained PAT 并保存。

**交互方式**：
- **原生右键一级入口**：
  - 在网页正文/空白处右键 → 点 **`静默投递当前页到 Web-Translate`**；
  - 在任意超链接上右键 → 点 **`静默投递此链接到 Web-Translate`**（无需先打开链接）；
  - 后台自动清理追踪参数、对照书库和待翻译队列查重，通过扩展角标（`✓` / `已存` / `队列` / `!`）与可点击的桌面通知反馈结果（可在配置页关闭桌面通知，仅保留角标静默提示）。
- **工具栏 Popup**：点击扩展图标可打开详细投递窗（填写 `期望标签`、`术语提示`、`备注`，或点击 `免 Token 预填 ↗`）。
- **浏览器原生快捷键**：`Alt + Shift + S` 静默一键投递当前页，`Alt + Shift + T` 打开详细弹窗（可在 `chrome://extensions/shortcuts` 自定义）。

### 方式 B（轻量备选）：Violentmonkey 油猴脚本（`v1.2.0`）

适合不方便加载本地扩展的设备，零页面弹窗干扰：

1. 在浏览器中安装 [Violentmonkey（暴力猴）](https://violentmonkey.github.io/) 扩展。
2. 点击下方原始链接直接安装/更新：
   - **一键安装 / 更新链接**：https://raw.githubusercontent.com/hahaleyile/Web-Translate/main/userscript/web-translate-queue.user.js
3. 按 **`Alt + Shift + T`**（或点 Violentmonkey 图标 → `⚙️ 配置 GitHub Token / 仓库`），粘贴 Token 并保存。
4. **可选开启 Violentmonkey 原生右键菜单**（`v2.48+`）：在 Violentmonkey **设置 → 弹出菜单（Popup）** 勾选 **`Show script commands in page menu`**，即可在原生右键菜单的 `Violentmonkey → Web-Translate` 中触发 `⚡ 静默一键投递当前页`；或直接按 **`Alt + Shift + S`** 静默投递。

> **手动网页兜底**：无需安装任何插件，也可直接打开 https://github.com/hahaleyile/Web-Translate/issues/new/choose 选择「网页双语翻译请求」模板提交。

---

## 第二步：搭建 GitHub Projects Kanban 看板（约 1 分钟）

仓库已预置好队列与 PR 标签：`to-translate`、`snapshot-ready`、`in-review`、`published`、`needs-manual`、`auto-merge`、`needs-review`。你可以用 GitHub Projects 给它们套上可视化的 Kanban 看板：

1. 打开 https://github.com/hahaleyile/Web-Translate/projects → **New project** → 选择 **Board（看板）** 模板，命名为 `双语翻译待翻译队列追踪`。
2. 将默认状态列调整为 4 列：
   - `Todo`（待翻译）
   - `In Progress`（待审核）
   - `Done`（已上线）
   - `Manual Review`（需人工处理）
3. 点击看板右上角 `···` → **Workflows**，启用内置自动化规则：
   - **Auto-add to project**：选择仓库 `hahaleyile/Web-Translate`，筛选条件填 `is:issue label:to-translate`，目标列设为 `Todo`。
   - **Pull request linked to issue**：当 Automation 提 PR 并带 `Closes #<N>` 时自动移到 `In Progress`。
   - **Item closed**：当 PR 合并触发关单时，卡片自动滑入 `Done`（建议同时开启 **Auto-archive items** 定期归档 `Done` 列历史卡片）。
4. **开启 `Manual Review` / `Done` 自动同步（[`.github/workflows/project-board-sync.yml`](../.github/workflows/project-board-sync.yml)）**：
   - 本仓库已内置 [`project-board-sync.yml`](../.github/workflows/project-board-sync.yml)（并联动 [`content-gate-reusable.yml`](../.github/workflows/content-gate-reusable.yml) 与 [`capture-snapshot.yml`](../.github/workflows/capture-snapshot.yml)），在 Issue 被打 `needs-manual` 标签或关联 PR 命中软告警被打 `needs-review` 时，自动将 Project `#3` 中的卡片移到 **`Manual Review`** 列；自动合并上线后显式关单并推进到 **`Done`** 列。
   - 激活方式：在 [GitHub Tokens (classic)](https://github.com/settings/tokens/new) 生成仅勾选 **`project`** 权限的 Token，添加到仓库 **Settings → Secrets and variables → Actions**，命名为 `PROJECT_TOKEN`（未配置时脚本安全跳过）。

---

## 第三步：双分支门禁与分级自动合并规则

- **功能代码 PR（目标分支 `main`）**：由 [`.github/workflows/pr-check.yml`](../.github/workflows/pr-check.yml) 运行单元测试、拦截误提交到 `main` 的 `pages/` 文件，并拼合 `pages` 分支验证全站构建；始终保留人工审核。
- **双语归档 PR（目标分支 `pages`）**：由 `pages` 分支的 `pages-pr-gate.yml` 复用 `main` 的 [`.github/workflows/content-gate-reusable.yml`](../.github/workflows/content-gate-reusable.yml) 运行（约 20 秒）并发表固定质检评论（`<!-- web-translate-pr-check -->`）：

| 检查等级 | 触发条件 | CI 状态 | 合并行为 |
|---|---|---|---|
| **❌ 阻塞错误** | 单元测试失败、`build_site.py` 构建失败、残留 `.wt_capture/`、缺 `index.html`/`meta.json`、存在未内联外链、空白 SVG 占位图、缺少悬浮阅读条、`source_url` 跨库重复、单文件 `> 10 MB` | 红色失败 | **阻止合并** |
| **🟡 分级告警** | 硬性检查全绿，但命中任一项：① 首次归档的**新域名**且未命中 `patches/*.wpatch`；② 单文件体积 `> 3 MB`；③ 双语段落 `< 3` 段；④ 长文（`>= 8` 段）但 `glossary_count == 0`；⑤ PR 修改了 `pages/` 以外的文件或删除了旧归档 | 绿色通过 | 自动加贴 `needs-review` 标签并将看板移至 `Manual Review`，**保留 PR 等你抽查后手动点击 Merge 至 `pages`** |
| **🟢 高置信度** | 硬性检查全绿、**0 告警**、同仓非草稿 PR、且带有 `auto-merge` 标签（已知域名或命中 `.wpatch` 补丁的纯页面归档） | 绿色通过 | 自动 `squash` 合并至 `pages` 并删分支 → 显式关闭关联 Issue 并标 `published`、推进看板至 `Done` → [`deploy-pages.yml`](../.github/workflows/deploy-pages.yml) 在 `main` 上拼合最新代码与 `pages` 部署上线 |

---

## 第四步：配置 Antigravity `/automation` 定时巡检

> **为什么拆成双分支 + 两段式？**
> 1. **零外网白名单**：Antigravity Cloud Remote Automations 默认拦截除 `github.com` 外的全部出站请求，因此由公网 GitHub Actions（[`capture-snapshot.yml`](../.github/workflows/capture-snapshot.yml)）只负责多策略抓原始 `snapshot.html`，仓库内置 364 KB 纯 Python 离线包 [`vendor/wheels/`](../vendor/wheels/)（含 `bs4` + WHATWG HTML5 规范解析器 `html5lib`），AGY 云端全程仅访问 `github.com` 即可完成 `extract` 到 `publish` 全部流程。
> 2. **代码与内容彻底解耦**：`main` 分支仅存放功能性代码，所有双语网页归档存放在独立 orphan 分支 `pages`；AGY 在 `main` 上直接用 `git worktree` 检出基于 `pages` 的 `translate/issue-<N>` 分支，零分支切换摩擦、永不污染 `main` 历史。

1. 在 Antigravity 中打开（或创建）关联了 `hahaleyile/Web-Translate` 仓库和 **GitHub 插件** 的 Project（仓库已内置 [`.agents/environment.json`](../.agents/environment.json) 自动从 `vendor/wheels/` 离线安装依赖）。
2. 新建一个 `/automation`（建议频率：**每 6 小时** 或 **每日 2 次**，例如 `0 9,21 * * *`，时区 `CRON_TZ=Asia/Shanghai`）。
3. 将下方完整 Prompt 直接复制粘贴到 Automation 指令框中：

````markdown
你是 `hahaleyile/Web-Translate` 仓库的定期双语网页归档自动化代理。请先阅读工作区技能 `.agents/skills/bilingual-webpage/SKILL.md` 并严格遵守其中的三阶段翻译、术语锁定与验证规范。

说明：
- 本仓库采用双分支解耦：`main` 仅存放功能性代码（`scripts/`、`web/`、`patches/`、`vendor/wheels/` 等，不含 `pages/`），所有双语网页归档存放在独立的 orphan 分支 `pages` 中。
- GitHub Actions (`Capture Queue Snapshot`) 已在公网环境完成网页抓取，并将原始 `snapshot.html` 与 `request.json` 暂存在基于 `pages` 切出的分支 `translate/issue-<N>` 的 `.wt_capture/issue-<N>/` 目录中，同时将 Issue 标签从 `to-translate` 改为 `snapshot-ready`。
- 本任务全程无需访问除 `github.com` 外的任何外网，也无需运行 `npm install` 或联网 `pip install`。

请按以下步骤执行本次队列巡检：

1. **同步代码主干、获取 `pages` 归档基线并离线安装依赖**
   - 确保当前工作区位于最新 `main`：
     ```bash
     git fetch origin "+refs/heads/main:refs/remotes/origin/main" "+refs/heads/pages:refs/remotes/origin/pages"
     git checkout main && git pull --rebase origin main
     ```
   - 离线检查并安装 `bs4` + `html5lib`（0 外网请求，约 0.5 秒）：
     ```bash
     python3 -c "import bs4, html5lib" 2>/dev/null || pip install -q --no-index --find-links vendor/wheels beautifulsoup4 soupsieve typing-extensions html5lib webencodings six
     ```
   - 在 `/tmp/wt_pages_base` 建立只读临时 worktree 指向 `origin/pages`，拉取 `snapshot-ready` 队列并去重（FIFO，每次最多 3 篇）：
     ```bash
     git worktree remove --force /tmp/wt_pages_base 2>/dev/null || rm -rf /tmp/wt_pages_base
     git worktree add --detach /tmp/wt_pages_base origin/pages
     gh issue list -R hahaleyile/Web-Translate --label snapshot-ready --state open --limit 50 --json number,title,body,url > /tmp/wt_issues.json
     python3 scripts/bilingual_web.py queue --issues-json /tmp/wt_issues.json --pages-dir /tmp/wt_pages_base/pages --limit 3
     ```
   - 若 `pending_count == 0` 且 `duplicate_count == 0`，清理 `/tmp/wt_pages_base` 后直接结束并简要汇报“当前无 `snapshot-ready` 待处理任务”。

2. **清理重复 Issue**
   - 对 `duplicates` 中已归档的 Issue：评论现有在线阅读链接（`existing_live_url`），移除 `snapshot-ready`、加上 `published` 标签并关闭该 Issue。
   - 对 `duplicates` 中队列内重复的 Issue：评论指出重复的早期 Issue 编号并关闭。

3. **逐篇处理 `pending` 中的快照（最多 3 篇，每篇独立 worktree 与独立 PR，目标分支 `--base pages`）**
   对每条任务（记 Issue 编号为 `N`）：
   - 保持主工作区停在 `main` 不动，在 `/tmp/wt_branch_${N}` 检出 Actions 预备好的分支并变基到最新 `origin/pages`：
     ```bash
     git fetch origin "+refs/heads/translate/issue-${N}:refs/remotes/origin/translate/issue-${N}"
     git worktree remove --force "/tmp/wt_branch_${N}" 2>/dev/null || rm -rf "/tmp/wt_branch_${N}"
     git worktree add -B "translate/issue-${N}" "/tmp/wt_branch_${N}" "origin/translate/issue-${N}"
     git -C "/tmp/wt_branch_${N}" rebase origin/pages
     ```
   - 读取 `/tmp/wt_branch_${N}/.wt_capture/issue-${N}/request.json`（获取 `url`、`tags`、`glossary_hint`、`note`）并确认 `snapshot.html` 存在。
   - 在 `WORK="/tmp/wt_work_${N}"` 中用 `main` 的脚本与补丁完成全流程：
     1. **`extract`（你来掌控 DOM 质量）**：
        - 运行 `python3 scripts/bilingual_web.py extract "/tmp/wt_branch_${N}/.wt_capture/issue-${N}/snapshot.html" --source-url "<url>" -o "$WORK/blocks.json" --marked-html "$WORK/marked.html"`（若含 `glossary_hint`，写为临时 JSON 通过 `--glossary` 传入）。
        - 检查 `block_count` 和首尾段落；若新站点默认选择器未命中正文或混入噪点，可直接分析 `snapshot.html` 并用 `--selector` 精调后重抽（注意：页面 PR 合入 `pages` 分支，不要在 `pages` 分支里改代码；若确实需要新增 `.wpatch`，可在 PR 说明里记录建议或另行向 `main` 提代码 PR）。
     2. **三阶段翻译**：
        - Pass 1 全文通读与 `translation_context` 术语锁定（尊重用户 `glossary_hint` 与 `note`）→ Pass 2 上下文感知精翻写入 `$WORK/translated.json` → Pass 3 执行 `python3 scripts/bilingual_web.py audit "$WORK/translated.json" --strict`，必须 `"passed": true`。
     3. **注入、离线验证与归档到 `pages` worktree**：
        - `python3 scripts/bilingual_web.py inject "$WORK/marked.html" "$WORK/translated.json" -o "$WORK/bilingual.html"`
        - `python3 scripts/bilingual_web.py verify "$WORK/bilingual.html" --translations "$WORK/translated.json" --screenshots "$WORK/shots"`（确认 `external_* == 0`、`blank_placeholder_images == 0`、`audit.passed == true`、`browser_errors == []`，并核对截图）。
        - `python3 scripts/bilingual_web.py publish "$WORK/bilingual.html" --translations "$WORK/translated.json" --repo-dir "/tmp/wt_branch_${N}"`（若含 `tags`，通过 `--tags` 传入）。
     4. **清理暂存快照并执行本地门禁自检**：
        ```bash
        git -C "/tmp/wt_branch_${N}" rm -rf ".wt_capture"
        python3 scripts/bilingual_web.py check-pages --pages-dir "/tmp/wt_branch_${N}/pages" --changed-from origin/pages --patches-dir patches --strict
        python3 scripts/build_site.py --pages-dir "/tmp/wt_branch_${N}/pages" --output-dir /tmp/_site_check --repo-url "https://github.com/hahaleyile/Web-Translate"
        ```
   - 若自检全部通过：
     - 在 `/tmp/wt_branch_${N}` 提交 `pages/<slug>/` 与 `.wt_capture` 删除记录并推送至 `translate/issue-${N}`：
       ```bash
       git -C "/tmp/wt_branch_${N}" add -A
       git -C "/tmp/wt_branch_${N}" commit -m "feat(page): <title_en> (#${N})"
       git -C "/tmp/wt_branch_${N}" push --force-with-lease origin "translate/issue-${N}"
       ```
     - 创建指向 **`--base pages`** 的 PR（标题 `feat(page): <中文标题> (#${N})`，正文包含摘要、术语表数、质检结果及 `Closes #${N}`），并打上 `auto-merge` 标签：
       ```bash
       gh pr create -R hahaleyile/Web-Translate --base pages --head "translate/issue-${N}" --label auto-merge --title "..." --body "..."
       ```
     - 更新原 Issue `#N`：移除 `snapshot-ready`、添加 `in-review` 标签，并评论附上 PR 链接。
   - 若抽取或校验遇到无法修复的问题：
     - 不要推送低质量 PR；在 Issue `#N` 下评论诊断原因，移除 `snapshot-ready` 并添加 `needs-manual` 标签，继续处理下一篇。
   - 每篇处理完毕后移除临时 worktree：`git worktree remove --force "/tmp/wt_branch_${N}"`。

4. **结束清理与汇报**
   - 清理 `/tmp/wt_pages_base`（`git worktree remove --force /tmp/wt_pages_base`），确认主工作区仍在干净的 `main` 分支，输出本次处理的简要汇总表（已建 PR / 已去重 / 需人工处理 / 顺延剩余数）。
````

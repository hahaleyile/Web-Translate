# 自动化翻译队列、Kanban 看板与 PR 分级门禁配置指南

本指南帮助你用 3 分钟完成整套「**一键收藏投递 → GitHub Issues/Projects 看板管理 → Antigravity `/automation` 定期无人值守翻译 → PR 质量门禁分级自动合并 → GitHub Pages 自动上线**」闭环。

## 整体流程

```text
浏览网页 ──▶ Violentmonkey 一键投递（Alt+Shift+T / 静默投递）
                │  POST /repos/hahaleyile/Web-Translate/issues (label: to-translate)
                ▼
     GitHub Issues + Projects 看板
     ┌──────────────────┬──────────────────┬──────────────────┬────────────────────┐
     │ 📥 待翻译         │ 👀 待审核         │ ✅ 已上线         │ ⚠️ 需人工处理       │
     │ (to-translate)   │ (in-review)      │ (closed/published)│ (needs-manual)     │
     └────────┬─────────┴────────▲─────────┴────────▲─────────┴─────────▲──────────┘
              │                  │                  │                   │
   Antigravity /automation 定时拉取                 │           登录墙/防爬/异常熔断
   (FIFO, 每次最多 3 篇 + URL 去重)                 │           (评论报错 + 贴标签)
              │                                     │
              ▼                                     │
   单篇独立分支 translate/issue-<N>-<slug>           │
   提交 PR（带 auto-merge 标签 + Closes #<N>）───────┤
              │                                     │
              ▼                                     │
   GitHub Actions: PR Quality Gate (~20s)           │
   ├─ ❌ 阻塞错误（外链/空白图/元数据缺漏/单测失败）─┴── 阻止合并，等待修复
   ├─ 🟡 软告警（新域名无 .wpatch / >3MB / 改动代码）── 标 needs-review，保留人工点击 Merge
   └─ 🟢 高置信度（0 错误 · 0 告警 · 已知域名或命中补丁）── 自动 Squash 合并 ──▶ 触发 Pages 上线 + 关闭 Issue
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

1. 在 Antigravity 中打开（或创建）关联了 `hahaleyile/Web-Translate` 仓库和 **GitHub 插件** 的 Project。
   - **重要（云端 Remote Agents 网络与环境配置）**：
     - 仓库已内置 [`.agents/environment.json`](../.agents/environment.json)，新启动的云端 VM 会在初始化阶段自动执行 `npm install --no-audit --no-fund && pip install -q -r requirements.txt`。
     - 在非 **Turbo** 模式下（例如 **Request Review**），Antigravity 云端 VM 默认会阻断除已连接插件（`github.com`）与白名单外的全部外网请求，导致无法安装依赖或抓取外部目标网页。请确认 **Settings → Permissions → Remote**（以及该 Project 的 **Project Settings → Permissions**）设为 **Turbo（Always proceed）**；如果希望保留严格白名单模式，则需在 Network Access Rules (`read_url`) 中放行 `registry.npmjs.org`、`pypi.org`、`files.pythonhosted.org` 及目标站点域名，或者改用 **Antigravity 桌面 App 本地 `/automation`**（直接使用本机网络与本地环境，无需反复冷启动装包）。
2. 新建一个 `/automation`（建议频率：**每 6 小时** 或 **每日 2 次**，例如 `0 9,21 * * *`，时区 `CRON_TZ=Asia/Shanghai`）。
3. **先手动试跑一次（Test Run）** 以便验证外网抓取与工具权限。
4. 将下方完整 Prompt 直接复制粘贴到 Automation 指令框中：

````markdown
你是 `hahaleyile/Web-Translate` 仓库的定期双语网页归档自动化代理。请先阅读工作区技能 `.agents/skills/bilingual-webpage/SKILL.md` 并严格遵守其中的三阶段翻译、术语锁定与验证规范。

请按以下步骤执行本次队列巡检：

1. **同步主干并读取待翻译队列**
   - 切换到 `main` 分支并执行 `git pull --rebase origin main`。
   - 确保依赖已安装（若缺少 `node_modules/single-file-cli` 或 `bs4`/`lxml`，执行 `npm install && pip install -q -r requirements.txt`）。
   - 使用 `gh` 拉取队列：
     ```bash
     gh issue list -R hahaleyile/Web-Translate --label to-translate --state open --limit 50 --json number,title,body,url > /tmp/wt_issues.json
     python3 scripts/bilingual_web.py queue --issues-json /tmp/wt_issues.json --pages-dir pages --limit 3
     ```
   - 若 `pending_count == 0` 且 `duplicate_count == 0` 且 `invalid_count == 0`，直接结束并简要汇报“队列为空”。

2. **先清理重复与无效 Issue**
   - 对 `duplicates` 中已归档的 Issue：在 Issue 下评论现有在线阅读链接（`existing_live_url`），移除 `to-translate`、加上 `published` 标签并关闭该 Issue。
   - 对 `duplicates` 中队列内重复的 Issue：评论指出重复的早期 Issue 编号并关闭。
   - 对 `invalid` Issue：评论提示未解析到有效 http/https 链接，移除 `to-translate` 并加上 `needs-manual` 标签。

3. **逐篇处理 `pending` 中的网页（最多 3 篇，每篇独立分支与独立 PR）**
   对每条待处理任务（记 Issue 编号为 `N`，目标链接为 `URL`，用户可选提示为 `tags` / `glossary_hint` / `note`）：
   - 先回到最新 `main` 并新建独立分支：`git checkout -B translate/issue-<N>-<short-slug> origin/main`。
   - 按 `bilingual-webpage` 技能完成全流程：
     1. `capture`（抓取纯 HTML；若目标返回登录墙/403/反爬/空正文，跳过推送，直接熔断处理）。
     2. `extract`（若 Issue 提供了 `glossary_hint`，整理为临时 JSON 并通过 `--glossary` 传入）。
     3. Pass 1 全文通读与术语锁定（尊重用户 `glossary_hint` 与 `note`）→ Pass 2 上下文感知翻译 → Pass 3 `audit --strict` 必须通过。
     4. `inject` → `verify`（检查 `external_* == 0`、`blank_placeholder_images == 0`、`audit.passed == true`、`browser_errors == []`；如可能同时核对截图）。
     5. `publish` 到 `pages/<slug>/`（如 Issue 提供了 `tags`，通过 `--tags` 传入）。
     6. 本地门禁自检：
        ```bash
        python3 scripts/bilingual_web.py check-pages --pages-dir pages --slugs <slug> --strict
        python3 scripts/build_site.py --pages-dir pages --output-dir /tmp/_site_check --repo-url "https://github.com/hahaleyile/Web-Translate"
        ```
   - 若自检全部通过：
     - 仅提交 `pages/<slug>/`，推送分支 `translate/issue-<N>-<short-slug>`。
     - 创建 PR（标题 `feat(page): <中文标题> (#<N>)`，正文包含摘要、术语表数、质检概览，以及 `Closes #<N>`），并打上 `auto-merge` 标签：
       ```bash
       gh pr create -R hahaleyile/Web-Translate --base main --head translate/issue-<N>-<short-slug> --label auto-merge --title "..." --body "..."
       ```
     - 更新原 Issue #<N>：移除 `to-translate`、添加 `in-review` 标签，并评论附上 PR 链接。
   - 若任意步骤失败且无法自动修复（例如登录墙、Cloudflare 挑战、原站 404 或抽取正文不足）：
     - 清理未提交改动并切回 `main`，不要强行提交低质量页面。
     - 在 Issue #<N> 下评论失败原因与建议（例如“建议使用 ArchiveWeb.page 手动录制或补充 `.wpatch`”），移除 `to-translate` 并添加 `needs-manual` 标签，然后继续处理下一篇。

4. **结束汇报**
   - 切回 `main` 分支，输出本次处理的简要汇总表（已建 PR / 已去重 / 需人工处理 / 顺延至下次巡检的剩余数量）。
````

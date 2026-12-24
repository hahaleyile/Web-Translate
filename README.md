# Web-Translate — 双语网页离线归档与 GitHub Pages 书库

基于 **`single-file-cli`（纯 HTML 单文件模式）** + **三阶段全文上下文与术语锁定翻译** + **GitHub Actions 自动发布 GitHub Pages** 的双语网页归档系统。

- **在线双语书库（GitHub Pages）**：https://hahaleyile.github.io/Web-Translate/

## 核心特性

1. **原汁原味离线单文件**：借助 `single-file-cli` + 无头 Chrome 渲染并内联 CSS、字体、图片、MathJax/KaTeX 公式与代码高亮，自动清理冻结的 Cookie 同意弹窗与广告 iframe。
2. **类 CSS 站点补丁 DSL（`patches/*.wpatch`）**：支持按 URL 正则/通配符自动生效的声明式补丁语言，集中管理主容器选择（`extract: main`）、弹窗与噪点清理（`dom: remove` / `unwrap` / `class-add` / `style-remove`）、视觉保留跳过（`extract: skip`）、导读块纳入（`extract: block`）、行内角标/回链保护（`inline: keep` / `unwrap`）与附加阅读样式（`@inject-css`），内置 `wikipedia.wpatch` 与 `stackexchange.wpatch`，无需改 Python 代码即可扩展新站点。
3. **沉浸式红线双语排版与阅读内嵌收藏**：在正文主内容区各段落下方注入 `#ee1f11` 细红下划线中文译文，保留行内链接、强调、代码块与公式；右下角悬浮条一键切换 **双语 / 原文 / 译文**、**红线 / 虚线 / 无线**、**← 书库** 返回链接，以及 **☆ 收藏** 面板（阅读时随手收藏、勾选/新增层级分类与撰写自动保存的个人备注）。
4. **三阶段全文感知 + 术语一致性审计**：
   - **Pass 1 (`plan-context`)**：通读全文生成领域、风格、摘要、强制术语表与保留英文词表（支持 `--glossary custom.json` 覆盖）。
   - **Pass 2 (`translate-api` 或 Agent 精翻)**：缓存友好型 System Prompt（短中篇内嵌全文，长文内嵌目录大纲）+ 当前小节 + 前 3 块 / 后 2 块滑动上下文窗口。
   - **Pass 3 (`audit --strict`)**：确定性检查漏翻、丢链、丢失占位符（MathJax/脚注/SVG）以及术语表漂移（长词优先掩码）。
5. **层级多标签收藏、备注检索与 JSON 备份**：
   - **层级多标签（`父分类/子分类`）**：一篇文章可同时归属多个层级路径（如 `PL/类型论`、`工具/Agda`），书库左侧边栏自动渲染为可折叠的树形目录并按父节点聚合统计去重文章数，支持新建、前缀批量重命名与删除。
   - **个人备注与全文检索**：每篇文章支持写入阅读心得与关键摘录，卡片直接展示备注预览，搜索框同时检索标题、摘要、域名、收藏分类与个人备注。
   - **零登录离线存储 + JSON 迁移**：数据保存在浏览器 `localStorage`（书库首页与所有文章阅读页同源实时同步），支持一键 **导出 JSON** 与 **导入 JSON（智能合并 / 完全替换）**。
6. **双分支解耦 + CI/CD 自动构建与发布**：
   - **`main` 分支**：仅存放功能性代码、前端源码、`.wpatch` 补丁、离线依赖与工作流，历史永远干净、克隆体积极小；
   - **`pages` 分支（独立 orphan 分支）**：专门存放归档双语网页 `pages/<slug>/{index.html,meta.json}`；
   - 无论 `main` 更新代码还是 `pages` 合入新文章，GitHub Actions（[deploy-pages.yml](.github/workflows/deploy-pages.yml)）都会自动拼合「`main` 代码 + `pages` 内容」，调用 `scripts/build_site.py` 重建书库首页、注入内嵌收藏条并部署到 GitHub Pages。
7. **自动化翻译队列、原生右键一级投递与 PR 分级门禁**：
   - **Chrome / Edge MV3 原生扩展（[`extension/`](extension/) `v1.0.0`，推荐）**：在浏览器原生右键菜单直接提供**一级入口**（正文右键投当前页、链接右键直投该链接，零子菜单/零双菜单冲突），支持扩展角标与可点击通知反馈、工具栏详细弹窗与 `Alt + Shift + S/T` 原生快捷键；同时保留极简 Violentmonkey 油猴脚本（[`userscript/web-translate-queue.user.js`](userscript/web-translate-queue.user.js) `v1.2.0`）作轻量备选。
   - **两段式零外网云端闭环**：公网 GitHub Actions（[capture-snapshot.yml](.github/workflows/capture-snapshot.yml)）仅负责多策略抓原始快照并基于 `pages` 切出暂存分支；Antigravity 云端 `/automation` 离线装入 [`vendor/wheels/`](vendor/wheels/)（含 `bs4` + `html5lib`）完成 `extract` 到 `publish` 提 PR 到 `pages`；门禁（[content-gate-reusable.yml](.github/workflows/content-gate-reusable.yml)）高置信度自动合并、显式关单并推进看板至 `Done`，新域名/大文件则标 `needs-review` 移入 `Manual Review`。
   - 详细配置与 Antigravity `/automation` 定时巡检 Prompt 见 [docs/automation-setup.md](docs/automation-setup.md)。

## 目录结构（`main` 纯代码分支）

```text
Web-Translate/ (main)
├── .agents/
│   ├── environment.json                # Antigravity Remote Agents 离线 wheel 初始化配置
│   └── skills/bilingual-webpage/
│       └── SKILL.md                    # Antigravity 工作区 Skill（自动发现与版本管理）
├── .github/
│   ├── ISSUE_TEMPLATE/translate.yml    # GitHub Issue 表单模板（自动带 to-translate 标签）
│   └── workflows/
│       ├── capture-snapshot.yml        # 多策略抓网页快照（仅 capture，基于 pages 切分支）
│       ├── content-gate-reusable.yml   # 可复用内容门禁（供 pages 分支 PR 质检、自动合并与关单）
│       ├── pr-check.yml                # main 代码 PR 检查（单测、全站构建与防 pages/ 泄漏守卫）
│       ├── project-board-sync.yml      # GitHub Projects v2 看板列（Manual Review 等）自动同步
│       └── deploy-pages.yml            # GitHub Pages CI/CD（拼合 main 代码 + pages 归档部署）
├── docs/
│   └── automation-setup.md             # 扩展安装、看板、Violentmonkey 与 /automation 定时巡检指南
├── extension/                          # Chrome / Edge MV3 原生扩展（右键一级菜单静默投递，零依赖）
│   ├── manifest.json / background.js
│   ├── popup.html / popup.css / popup.js
│   ├── lib/queue_core.js
│   └── icons/icon{16,32,48,128}.png
├── userscript/
│   └── web-translate-queue.user.js     # Violentmonkey 静默一键投递脚本 (v1.2.0，轻量备选)
├── vendor/
│   └── wheels/                         # 纯 Python 离线依赖包（bs4/soupsieve/html5lib 等，约 364 KB）
├── patches/                            # 类 CSS 站点补丁 DSL 规则目录（按 URL 自动匹配）
│   ├── wikipedia.wpatch                # Wikipedia：筹款弹窗、惰性 MathML、导航盒、引用与文献正体
│   └── stackexchange.wpatch            # Stack Exchange / Stack Overflow / MathOverflow 多容器问答
├── web/                                # 原生模块化前端源码（零前端打包器）
│   ├── shared/
│   │   └── bookmark_store.js           # 书库首页与阅读页共用的 localStorage 状态存储
│   ├── library/                        # 书库首页（构建后输出至 _site/assets/ 可缓存）
│   │   ├── template.html
│   │   ├── library.css
│   │   └── library.js
│   └── reader/                         # 双语阅读页内联样式、控制条与收藏浮窗
│       ├── bilingual.css / bilingual.js
│       └── bookmark.css / bookmark.js / panel.html
├── scripts/
│   ├── bilingual_web.py                # 统一 CLI 入口（11 个子命令）
│   ├── build_site.py                   # 静态书库构建器（读取 web/ 模板与静态资源）
│   ├── capture_issue_snapshot.py       # 多策略容错抓快照脚本（供 Actions 调用）
│   ├── sync_project_status.py          # GitHub Projects v2 状态列同步脚本（纯标准库）
│   ├── single-file-wrapper.mjs         # single-file-cli Node 22+ 封装
│   └── pipeline/                       # 按阶段拆分的纯 Python 流水线模块
│       ├── capture.py / extract.py / patch_dsl.py / context.py
│       └── translate.py / audit.py / inject.py / verify.py / publish.py / queue_check.py
├── tests/
│   ├── test_pipeline_unit.py           # 流水线、.wpatch DSL、质检队列与站点构建单元测试
│   └── test_bookmarks_e2e.py           # Playwright 全流程收藏/分类树/备份 E2E 测试（自动读取 pages 分支）
├── package.json
└── requirements.txt

# 独立 orphan 分支 `pages`：
# ├── pages/<slug>/{index.html,meta.json}     # 全部已归档的双语静态网页
# └── .github/workflows/{pages-pr-gate,pages-updated}.yml  # 薄壳转发器，复用 main 逻辑
```

## 快速使用

### 安装依赖
```bash
npm install
pip install -r requirements.txt
```

### 完整流程
```bash
# 0. 可选：查看/校验已加载的 .wpatch 站点补丁或测试 URL 匹配
python3 scripts/bilingual_web.py patches --url "https://en.wikipedia.org/wiki/Cook%E2%80%93Levin_theorem"

# 1. 抓取自包含纯 HTML（自动应用匹配补丁的 wait-delay）
python3 scripts/bilingual_web.py capture "<URL>" -o work/snapshot.html

# 2. 抽取正文块（自动应用匹配的 patches/*.wpatch，可用 --patch / --no-site-patch 覆盖）
python3 scripts/bilingual_web.py extract work/snapshot.html -o work/blocks.json --marked-html work/marked.html

# 3. 翻译（二选一：AI Agent 直接填写 translation_context & translation_html，或调用 API）
OPENAI_API_KEY=... python3 scripts/bilingual_web.py translate-api work/blocks.json -o work/translated.json --auto-fix-glossary

# 4. 严格术语与标签审计
python3 scripts/bilingual_web.py audit work/translated.json --strict

# 5. 注入双语排版与悬浮阅读条（自动追加补丁中的 @inject-css）
python3 scripts/bilingual_web.py inject work/marked.html work/translated.json -o work/bilingual.html

# 6. 通过 worktree 归档到独立的 `pages` 分支并本地验证站点构建（不污染 main）
git fetch origin "+refs/heads/pages:refs/remotes/origin/pages"
git worktree add -B pages /tmp/wt_pages origin/pages
python3 scripts/bilingual_web.py publish work/bilingual.html --translations work/translated.json --repo-dir /tmp/wt_pages
python3 scripts/build_site.py --pages-dir /tmp/wt_pages/pages --output-dir _site --repo-url "https://github.com/hahaleyile/Web-Translate"

# 7. 提交并推送至 `pages` 分支，自动触发 GitHub Pages 构建上线
git -C /tmp/wt_pages add pages/ && git -C /tmp/wt_pages commit -m "Add bilingual page: <title>" && git -C /tmp/wt_pages push origin pages
git worktree remove --force /tmp/wt_pages
```

### 运行测试
```bash
# 单元测试（CI 自动执行）
python3 -m unittest discover -s tests -p "test_*_unit.py" -v

# Playwright 端到端测试（验证收藏、层级分类树、备注检索与 JSON 导入导出）
python3 tests/test_bookmarks_e2e.py
```

## Roadmap / Milestones

### Milestone：WARC / WACZ 离线底片接入（规划中）

将 **WARC / WACZ（原始网络流量“底片”）** 与现有的 **SingleFile 双语静态网页（轻量化“阅读版”）** 分层解耦，不在 WARC 流量层直接篡改翻译，而是通过“离线回放 + DOM 定格”接入现有流水线：

```text
ArchiveWeb.page / Browsertrix 录制 ──▶ WARC / WACZ（本地冷备底片）
                                            │
            [本地离线回放 Replay + single-file-cli 定格 + 回放链接清洗]
                                            ▼
                                    静态自包含 HTML（中间表示）
                                            │
            [完全复用现有流程：extract → 3-Pass 翻译 → audit → inject → publish]
                                            ▼
                                    双语归档网页（托管至 GitHub Pages）
```

计划项：
- [ ] **`capture` 支持从本地 WARC / WACZ 定格输入**：新增 `--from-wacz` / `--from-warc` 选项，启动临时离线回放器（如 `pywb`）执行 JS 并渲染完成后，用 `single-file-cli` 定格为静态 HTML，同时自动清洗回放代理重写前缀（如 Wombat URL）还原真实外链。
- [ ] **支持复杂/需登录页面的手动录制闭环**：允许先通过 ArchiveWeb.page 浏览器插件手动登录、过验证或展开折叠区录制 `.wacz`，再交由本仓库流水线离线翻译与归档；同时保留原站 404 后可随时用新模型/新 `.wpatch` 规则重新定格与重翻的能力（大体积 WACZ 留作本地或对象存储冷备，GitHub 仓库仍仅存放轻量双语 HTML）。
- [ ] **按原站 URL 路径/正则筛选书库（借鉴 Browsertrix 1.27 元数据索引思路）**：利用 `meta.json` / `manifest.json` 中已有的 `source_url`，在书库首页前端支持按域名目录路径或正则表达式快速筛选归档页面。


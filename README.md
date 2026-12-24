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
6. **CI/CD 自动构建与发布**：每次向 `main` 推送或通过 PR 合并新的 `pages/<slug>/{index.html,meta.json}`，GitHub Actions（[deploy-pages.yml](.github/workflows/deploy-pages.yml)）自动调用 `scripts/build_site.py` 重建书库首页、为所有历史与新增页面注入内嵌收藏条并部署到 GitHub Pages。
7. **自动化翻译队列、Violentmonkey 一键投递与 PR 分级门禁**：
   - **一键投递脚本（[`userscript/web-translate-queue.user.js`](userscript/web-translate-queue.user.js)）**：在任意网页按 `Alt+Shift+T` 或点击菜单静默投递至 GitHub Issues（自动打标 `to-translate`，带书库/队列双查重与免 Token 预填表单兜底）。
   - **PR 质量门禁与分级自动合并（[pr-check.yml](.github/workflows/pr-check.yml)）**：每个归档 PR 自动运行单元测试、`check-pages` 离线自包含与去重质检、`build_site.py` 全站构建验证，并发表固定格式质检报告；高置信度页面（0 错误 0 告警且为已知域名或命中 `.wpatch`）自动 Squash 合并并触发 Pages 部署，新域名/大文件/代码改动则自动打 `needs-review` 标签保留人工审核。
   - 详细配置与 Antigravity `/automation` 定时巡检 Prompt 见 [docs/automation-setup.md](docs/automation-setup.md)。

## 目录结构

```text
Web-Translate/
├── .agents/
│   ├── environment.json                # Antigravity Remote Agents 离线 wheel 初始化配置
│   └── skills/bilingual-webpage/
│       └── SKILL.md                    # Antigravity 工作区 Skill（自动发现与版本管理）
├── .github/
│   ├── ISSUE_TEMPLATE/translate.yml    # GitHub Issue 表单模板（自动带 to-translate 标签）
│   └── workflows/
│       ├── capture-snapshot.yml        # 多策略抓网页快照（仅 capture，不跑 extract）
│       ├── pr-check.yml                # PR 质量门禁、质检评论报告与分级自动合并
│       ├── project-board-sync.yml      # GitHub Projects v2 看板列（Manual Review 等）自动同步
│       └── deploy-pages.yml            # GitHub Pages CI/CD（push 与自动合并后自动部署）
├── docs/
│   └── automation-setup.md             # 看板、Violentmonkey 与 /automation 定时巡检配置指南
├── userscript/
│   └── web-translate-queue.user.js     # Violentmonkey 浏览器一键投递翻译队列脚本
├── vendor/
│   └── wheels/                         # 纯 Python 离线依赖包（bs4/soupsieve/typing-extensions，约 228 KB）
├── patches/                            # 类 CSS 站点补丁 DSL 规则目录（按 URL 自动匹配）
│   ├── wikipedia.wpatch                # Wikipedia：筹款弹窗、惰性 MathML、导航盒、引用与文献正体
│   └── stackexchange.wpatch            # Stack Exchange / Stack Overflow / MathOverflow 多容器问答
├── pages/
│   └── <slug>/
│       ├── index.html                  # 自包含双语单文件网页
│       └── meta.json                   # 标题、原链接、摘要、标签与统计元数据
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
│   └── test_bookmarks_e2e.py           # Playwright 全流程收藏/分类树/备份 E2E 测试
├── package.json
└── requirements.txt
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

# 6. 归档到 pages/ 并本地验证站点构建
python3 scripts/bilingual_web.py publish work/bilingual.html --translations work/translated.json --repo-dir .
python3 scripts/build_site.py --pages-dir pages --output-dir _site --repo-url "https://github.com/hahaleyile/Web-Translate"

# 7. 提交并推送至 main，自动运行单元测试并部署 GitHub Pages
git add pages/ && git commit -m "Add bilingual page: <title>" && git push origin main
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


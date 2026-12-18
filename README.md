# Web-Translate — 双语网页离线归档与 GitHub Pages 书库

基于 **`single-file-cli`（纯 HTML 单文件模式）** + **三阶段全文上下文与术语锁定翻译** + **GitHub Actions 自动发布 GitHub Pages** 的双语网页归档系统。

- **在线双语书库（GitHub Pages）**：https://hahaleyile.github.io/Web-Translate/

## 核心特性

1. **原汁原味离线单文件**：借助 `single-file-cli` + 无头 Chrome 渲染并内联 CSS、字体、图片、MathJax/KaTeX 公式与代码高亮，自动清理冻结的 Cookie 同意弹窗与广告 iframe。
2. **沉浸式红线双语排版**：在正文主内容区各段落下方注入 `#ee1f11` 细红下划线中文译文，保留行内链接、强调、代码块与公式，右下角提供悬浮条一键切换 **双语 / 原文 / 译文**、**红线 / 虚线 / 无线** 及 **← 书库** 返回链接。
3. **三阶段全文感知 + 术语一致性审计**：
   - **Pass 1 (`plan-context`)**：通读全文生成领域、风格、摘要、强制术语表与保留英文词表（支持 `--glossary custom.json` 覆盖）。
   - **Pass 2 (`translate-api` 或 Agent 精翻)**：缓存友好型 System Prompt（短中篇内嵌全文，长文内嵌目录大纲）+ 当前小节 + 前 3 块 / 后 2 块滑动上下文窗口。
   - **Pass 3 (`audit --strict`)**：确定性检查漏翻、丢链、丢失占位符（MathJax/脚注/SVG）以及术语表漂移（长词优先掩码）。
4. **CI/CD 自动构建与发布**：每次向 `main` 推送新的 `pages/<slug>/{index.html,meta.json}`，GitHub Actions（[deploy-pages.yml](.github/workflows/deploy-pages.yml)）自动调用 `scripts/build_site.py` 重建可搜索、按标签筛选的书库首页并部署到 GitHub Pages。

## 目录结构

```text
Web-Translate/
├── .agents/skills/bilingual-webpage/
│   └── SKILL.md                        # Antigravity 工作区 Skill（自动发现与版本管理）
├── .github/workflows/deploy-pages.yml  # GitHub Pages CI/CD 工作流
├── pages/
│   └── <slug>/
│       ├── index.html                  # 自包含双语单文件网页
│       └── meta.json                   # 标题、原链接、摘要、标签与统计元数据
├── scripts/
│   ├── single-file-wrapper.mjs         # single-file-cli Node 22+ 封装
│   ├── bilingual_web.py                # capture / extract / plan-context / translate-api / audit / inject / verify / publish
│   └── build_site.py                   # 静态书库首页生成器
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
# 1. 抓取自包含纯 HTML
python3 scripts/bilingual_web.py capture "<URL>" -o work/snapshot.html --wait-delay 2000

# 2. 抽取正文块（支持博客、文档及 Stack Exchange 多容器 Q&A）
python3 scripts/bilingual_web.py extract work/snapshot.html -o work/blocks.json --marked-html work/marked.html

# 3. 翻译（二选一：AI Agent 直接填写 translation_context & translation_html，或调用 API）
OPENAI_API_KEY=... python3 scripts/bilingual_web.py translate-api work/blocks.json -o work/translated.json --auto-fix-glossary

# 4. 严格术语与标签审计
python3 scripts/bilingual_web.py audit work/translated.json --strict

# 5. 注入双语排版与悬浮阅读条
python3 scripts/bilingual_web.py inject work/marked.html work/translated.json -o work/bilingual.html

# 6. 归档到 pages/ 并本地验证站点构建
python3 scripts/bilingual_web.py publish work/bilingual.html --translations work/translated.json --repo-dir .
python3 scripts/build_site.py --pages-dir pages --output-dir _site --repo-url "https://github.com/hahaleyile/Web-Translate"

# 7. 提交并推送至 main，自动触发 GitHub Pages 部署
git add pages/ && git commit -m "Add bilingual page: <title>" && git push origin main
```

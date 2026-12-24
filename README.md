# Web-Translate — 双语网页归档内容分支 (`pages`)

本分支为独立的 orphan 内容分支，专门存放归档后的双语静态网页（`pages/<slug>/{index.html,meta.json}`），与 `main` 分支的功能性代码完全解耦：

- **功能性代码、脚本、前端源码、`.wpatch` 补丁与文档**：见 [`main`](../../tree/main) 分支
- **在线双语书库（GitHub Pages）**：https://hahaleyile.github.io/Web-Translate/

归档新网页请提交 PR 至本分支（`--base pages`）；本分支上的两个极简 Workflow 会自动调用 `main` 分支的门禁与 Pages 构建部署逻辑。

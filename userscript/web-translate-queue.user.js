// ==UserScript==
// @name         Web-Translate 一键投递翻译队列
// @namespace    https://github.com/hahaleyile/Web-Translate
// @version      1.1.0
// @description  支持页面右键静默一键投递、Alt+右键菜单、Alt+Shift+S 静默快捷键与 Alt+Shift+T 详细弹窗，将当前网页或右键链接投递到 hahaleyile/Web-Translate 翻译队列
// @author       hahaleyile
// @match        *://*/*
// @exclude      https://hahaleyile.github.io/Web-Translate/*
// @grant        GM_xmlhttpRequest
// @grant        GM_getValue
// @grant        GM_setValue
// @grant        GM_registerMenuCommand
// @connect      api.github.com
// @connect      hahaleyile.github.io
// @downloadURL  https://raw.githubusercontent.com/hahaleyile/Web-Translate/main/userscript/web-translate-queue.user.js
// @updateURL    https://raw.githubusercontent.com/hahaleyile/Web-Translate/main/userscript/web-translate-queue.user.js
// @run-at       document-idle
// @noframes
// ==/UserScript==

(function () {
  "use strict";

  const DEFAULT_REPO = "hahaleyile/Web-Translate";
  const DEFAULT_PAGES_BASE = "https://hahaleyile.github.io/Web-Translate";
  const DEFAULT_LABEL = "to-translate";

  const STORE_KEYS = {
    token: "wt_github_token",
    repo: "wt_github_repo",
    pagesBase: "wt_pages_base",
    rightClickBar: "wt_right_click_bar",
  };

  const TRACKING_KEYS = new Set([
    "fbclid",
    "gclid",
    "dclid",
    "msclkid",
    "mc_cid",
    "mc_eid",
    "spm",
    "from",
    "isappinstalled",
  ]);

  let manifestCache = { fetchedAt: 0, entries: null };
  let activeHost = null;
  let toastHost = null;
  let toastTimer = null;
  let contextMenuHost = null;
  let contextMenuTimer = null;

  // ---------------------------------------------------------------------------
  // Config & URL helpers
  // ---------------------------------------------------------------------------

  function getConfig() {
    const repo = (GM_getValue(STORE_KEYS.repo, DEFAULT_REPO) || DEFAULT_REPO)
      .trim()
      .replace(/^https?:\/\/github\.com\//i, "")
      .replace(/\/+$/, "");
    const pagesBase = (GM_getValue(STORE_KEYS.pagesBase, DEFAULT_PAGES_BASE) || DEFAULT_PAGES_BASE)
      .trim()
      .replace(/\/+$/, "");
    const token = (GM_getValue(STORE_KEYS.token, "") || "").trim();
    const rightClickBar = GM_getValue(STORE_KEYS.rightClickBar, true) !== false;
    return {
      repo: repo || DEFAULT_REPO,
      pagesBase: pagesBase || DEFAULT_PAGES_BASE,
      token,
      rightClickBar,
    };
  }

  function saveConfig({ repo, pagesBase, token, rightClickBar }) {
    GM_setValue(STORE_KEYS.repo, (repo || DEFAULT_REPO).trim());
    GM_setValue(STORE_KEYS.pagesBase, (pagesBase || DEFAULT_PAGES_BASE).trim().replace(/\/+$/, ""));
    GM_setValue(STORE_KEYS.token, (token || "").trim());
    if (typeof rightClickBar === "boolean") {
      GM_setValue(STORE_KEYS.rightClickBar, rightClickBar);
    }
  }

  function cleanUrlForDisplay(rawUrl) {
    try {
      const u = new URL(rawUrl);
      u.hash = "";
      const kept = [];
      for (const [k, v] of u.searchParams.entries()) {
        const lower = k.toLowerCase();
        if (lower.startsWith("utm_") || TRACKING_KEYS.has(lower)) continue;
        kept.push([k, v]);
      }
      u.search = "";
      for (const [k, v] of kept) u.searchParams.append(k, v);
      return u.toString();
    } catch {
      return (rawUrl || "").trim();
    }
  }

  function normalizeUrl(rawUrl) {
    try {
      const u = new URL((rawUrl || "").trim());
      const scheme = u.protocol.replace(/:$/, "").toLowerCase();
      const host = u.hostname.toLowerCase();
      const port =
        (scheme === "http" && u.port === "80") || (scheme === "https" && u.port === "443")
          ? ""
          : u.port;
      let path = u.pathname || "/";
      if (path !== "/" && path.endsWith("/")) path = path.replace(/\/+$/, "");

      const params = [];
      for (const [k, v] of u.searchParams.entries()) {
        const lower = k.toLowerCase();
        if (!v) continue;
        if (lower.startsWith("utm_") || TRACKING_KEYS.has(lower)) continue;
        params.push([k, v]);
      }
      params.sort((a, b) => (a[0] === b[0] ? a[1].localeCompare(b[1]) : a[0].localeCompare(b[0])));
      const qs = new URLSearchParams(params).toString();
      const netloc = port ? `${host}:${port}` : host;
      return `${scheme}://${netloc}${path}${qs ? `?${qs}` : ""}`;
    } catch {
      return (rawUrl || "").trim().toLowerCase();
    }
  }

  function gmRequest({ method = "GET", url, headers = {}, data = null, timeout = 15000 }) {
    return new Promise((resolve, reject) => {
      GM_xmlhttpRequest({
        method,
        url,
        headers,
        data,
        timeout,
        onload: (res) => resolve(res),
        onerror: (err) => reject(new Error(err?.error || "网络请求失败")),
        ontimeout: () => reject(new Error("请求超时")),
      });
    });
  }

  // ---------------------------------------------------------------------------
  // Deduplication checks (live Pages manifest + open GitHub queue issues)
  // ---------------------------------------------------------------------------

  async function fetchManifestEntries(pagesBase) {
    const now = Date.now();
    if (manifestCache.entries && now - manifestCache.fetchedAt < 5 * 60 * 1000) {
      return manifestCache.entries;
    }
    try {
      const res = await gmRequest({
        url: `${pagesBase}/manifest.json`,
        headers: { Accept: "application/json" },
        timeout: 8000,
      });
      if (res.status >= 200 && res.status < 300) {
        const parsed = JSON.parse(res.responseText);
        const list = Array.isArray(parsed) ? parsed : Array.isArray(parsed.pages) ? parsed.pages : [];
        manifestCache = { fetchedAt: now, entries: list };
        return list;
      }
    } catch {
      // Non-fatal: manifest fetch failure shouldn't block queueing
    }
    return [];
  }

  async function fetchOpenQueueIssues(cfg) {
    try {
      const headers = {
        Accept: "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
      };
      if (cfg.token) headers.Authorization = `Bearer ${cfg.token}`;
      const res = await gmRequest({
        url: `https://api.github.com/repos/${cfg.repo}/issues?state=open&per_page=100`,
        headers,
        timeout: 8000,
      });
      if (res.status >= 200 && res.status < 300) {
        const list = JSON.parse(res.responseText);
        if (Array.isArray(list)) {
          return list.filter((it) => {
            const labels = (it.labels || []).map((l) => (typeof l === "string" ? l : l.name));
            return (
              labels.includes("to-translate") ||
              labels.includes("snapshot-ready") ||
              labels.includes("in-review")
            );
          });
        }
      }
    } catch {
      // Non-fatal
    }
    return [];
  }

  async function checkDuplicates(targetUrl, cfg) {
    const norm = normalizeUrl(targetUrl);
    const result = { archived: null, queued: null };

    const [entries, openIssues] = await Promise.all([
      fetchManifestEntries(cfg.pagesBase),
      fetchOpenQueueIssues(cfg),
    ]);

    for (const item of entries) {
      if (item.source_url && normalizeUrl(item.source_url) === norm) {
        result.archived = {
          slug: item.slug,
          title: item.title_zh || item.title_en || item.slug,
          liveUrl: `${cfg.pagesBase}/pages/${item.slug}/index.html`,
        };
        break;
      }
    }

    const urlRe = /https?:\/\/[^\s<>"')\]]+/g;
    for (const issue of openIssues) {
      if (issue.pull_request) continue;
      const text = `${issue.title || ""}\n${issue.body || ""}`;
      const matches = text.match(urlRe) || [];
      for (const m of matches) {
        const cleaned = m.replace(/[.,;:]+$/, "");
        if (normalizeUrl(cleaned) === norm) {
          result.queued = {
            number: issue.number,
            title: issue.title,
            htmlUrl: issue.html_url,
          };
          break;
        }
      }
      if (result.queued) break;
    }

    return result;
  }

  // ---------------------------------------------------------------------------
  // Issue formatting & submission
  // ---------------------------------------------------------------------------

  function buildIssueBody({ url, tags, glossary, note }) {
    const sections = [`### 网页 URL\n\n${url.trim()}`];
    if (tags && tags.trim()) sections.push(`### 期望标签\n\n${tags.trim()}`);
    if (glossary && glossary.trim()) sections.push(`### 术语提示\n\n${glossary.trim()}`);
    if (note && note.trim()) sections.push(`### 备注\n\n${note.trim()}`);
    return sections.join("\n\n") + "\n";
  }

  function buildIssueTitle(rawTitle, url) {
    const base = (rawTitle || "").trim().replace(/\s+/g, " ");
    const safeTitle = base || url;
    const clipped = safeTitle.length > 90 ? safeTitle.slice(0, 89) + "…" : safeTitle;
    return clipped.startsWith("[翻译]") ? clipped : `[翻译] ${clipped}`;
  }

  function buildPrefilledNewIssueUrl(cfg, { title, url, tags, glossary, note }) {
    const params = new URLSearchParams();
    params.set("template", "translate.yml");
    params.set("title", buildIssueTitle(title, url));
    params.set("url", url.trim());
    if (tags && tags.trim()) params.set("tags", tags.trim());
    if (glossary && glossary.trim()) params.set("glossary", glossary.trim());
    if (note && note.trim()) params.set("note", note.trim());
    return `https://github.com/${cfg.repo}/issues/new?${params.toString()}`;
  }

  async function createQueueIssue(cfg, payload) {
    if (!cfg.token) {
      throw new Error("尚未配置 GitHub Fine-Grained PAT");
    }
    const res = await gmRequest({
      method: "POST",
      url: `https://api.github.com/repos/${cfg.repo}/issues`,
      headers: {
        Accept: "application/vnd.github+json",
        "Content-Type": "application/json",
        Authorization: `Bearer ${cfg.token}`,
        "X-GitHub-Api-Version": "2022-11-28",
      },
      data: JSON.stringify({
        title: buildIssueTitle(payload.title, payload.url),
        body: buildIssueBody(payload),
        labels: [DEFAULT_LABEL],
      }),
    });

    let bodyJson = {};
    try {
      bodyJson = JSON.parse(res.responseText || "{}");
    } catch {
      bodyJson = {};
    }

    if (res.status === 201) {
      return {
        number: bodyJson.number,
        htmlUrl: bodyJson.html_url,
      };
    }

    if (res.status === 401) {
      throw new Error("Token 无效或已过期（HTTP 401），请在设置中更新 PAT");
    }
    if (res.status === 403) {
      throw new Error(
        `权限不足（HTTP 403）：请确认 Fine-Grained PAT 已授予 ${cfg.repo} 的 Issues: Read and write 权限`
      );
    }
    if (res.status === 404) {
      throw new Error(`找不到仓库 ${cfg.repo}（HTTP 404），请检查仓库名或 Token 权限`);
    }
    throw new Error(`提交失败（HTTP ${res.status}）：${bodyJson.message || "未知错误"}`);
  }

  // ---------------------------------------------------------------------------
  // Shadow DOM Toast Notification
  // ---------------------------------------------------------------------------

  function showToast(message, { type = "info", linkUrl = "", linkText = "", duration = 5500 } = {}) {
    if (toastTimer) {
      clearTimeout(toastTimer);
      toastTimer = null;
    }
    if (toastHost) {
      toastHost.remove();
      toastHost = null;
    }

    toastHost = document.createElement("div");
    toastHost.id = "wt-queue-toast-host";
    toastHost.style.cssText =
      "position:fixed;right:20px;bottom:20px;z-index:2147483647;pointer-events:auto;";
    const shadow = toastHost.attachShadow({ mode: "open" });

    const colors = {
      success: { bg: "#0f2f24", border: "#10b981", text: "#ecfdf5", accent: "#6ee7b7" },
      warn: { bg: "#33220a", border: "#f59e0b", text: "#fffbeb", accent: "#fcd34d" },
      error: { bg: "#351218", border: "#ef4444", text: "#fef2f2", accent: "#fca5a5" },
      info: { bg: "#172033", border: "#3b82f6", text: "#f8fafc", accent: "#93c5fd" },
    }[type] || { bg: "#172033", border: "#3b82f6", text: "#f8fafc", accent: "#93c5fd" };

    const style = document.createElement("style");
    style.textContent = `
      .toast {
        font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "PingFang SC", "Microsoft YaHei", sans-serif;
        font-size: 13.5px;
        line-height: 1.5;
        background: ${colors.bg};
        color: ${colors.text};
        border: 1px solid ${colors.border};
        border-radius: 10px;
        padding: 11px 14px;
        box-shadow: 0 12px 28px rgba(0, 0, 0, 0.35);
        max-width: 390px;
        display: flex;
        align-items: center;
        gap: 10px;
      }
      .msg { flex: 1; word-break: break-word; }
      a {
        color: ${colors.accent};
        text-decoration: underline;
        font-weight: 600;
        white-space: nowrap;
      }
      button {
        background: transparent;
        border: none;
        color: ${colors.text};
        opacity: 0.7;
        cursor: pointer;
        font-size: 16px;
        line-height: 1;
        padding: 0 2px;
      }
      button:hover { opacity: 1; }
    `;

    const box = document.createElement("div");
    box.className = "toast";

    const msgSpan = document.createElement("span");
    msgSpan.className = "msg";
    msgSpan.textContent = message;
    box.appendChild(msgSpan);

    if (linkUrl) {
      const a = document.createElement("a");
      a.href = linkUrl;
      a.target = "_blank";
      a.rel = "noopener noreferrer";
      a.textContent = linkText || "查看 ↗";
      box.appendChild(a);
    }

    const closeBtn = document.createElement("button");
    closeBtn.type = "button";
    closeBtn.textContent = "×";
    closeBtn.title = "关闭";
    closeBtn.addEventListener("click", () => {
      if (toastHost) {
        toastHost.remove();
        toastHost = null;
      }
    });
    box.appendChild(closeBtn);

    shadow.appendChild(style);
    shadow.appendChild(box);
    document.documentElement.appendChild(toastHost);

    if (duration > 0) {
      toastTimer = setTimeout(() => {
        if (toastHost) {
          toastHost.remove();
          toastHost = null;
        }
      }, duration);
    }
  }

  // ---------------------------------------------------------------------------
  // Shadow DOM Modal (Submit + Settings)
  // ---------------------------------------------------------------------------

  function closeModal() {
    if (activeHost) {
      activeHost.remove();
      activeHost = null;
    }
  }

  function createModalShell(titleText) {
    closeContextMenu();
    closeModal();
    const host = document.createElement("div");
    host.id = "wt-queue-modal-host";
    host.style.cssText =
      "position:fixed;inset:0;z-index:2147483646;display:block;pointer-events:auto;";
    const shadow = host.attachShadow({ mode: "open" });

    const style = document.createElement("style");
    style.textContent = `
      * { box-sizing: border-box; }
      .backdrop {
        position: fixed;
        inset: 0;
        background: rgba(15, 23, 42, 0.58);
        backdrop-filter: blur(2px);
        display: flex;
        align-items: center;
        justify-content: center;
        padding: 16px;
        font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "PingFang SC", "Microsoft YaHei", sans-serif;
      }
      .card {
        width: 100%;
        max-width: 500px;
        background: #ffffff;
        color: #0f172a;
        border-radius: 14px;
        box-shadow: 0 24px 60px rgba(15, 23, 42, 0.35);
        border: 1px solid #e2e8f0;
        overflow: hidden;
      }
      .header {
        display: flex;
        align-items: center;
        justify-content: space-between;
        padding: 14px 18px;
        border-bottom: 1px solid #e2e8f0;
        background: #f8fafc;
      }
      .title {
        font-size: 15px;
        font-weight: 700;
        margin: 0;
        color: #0f172a;
      }
      .close-btn {
        background: transparent;
        border: none;
        font-size: 20px;
        line-height: 1;
        color: #64748b;
        cursor: pointer;
        padding: 2px 6px;
        border-radius: 6px;
      }
      .close-btn:hover { background: #e2e8f0; color: #0f172a; }
      .body { padding: 16px 18px; display: flex; flex-direction: column; gap: 12px; max-height: 75vh; overflow-y: auto; }
      .field { display: flex; flex-direction: column; gap: 5px; }
      .check-row {
        display: flex;
        align-items: flex-start;
        gap: 8px;
        font-size: 13px;
        color: #1e293b;
        line-height: 1.45;
        cursor: pointer;
        padding: 6px 8px;
        border-radius: 8px;
        background: #f8fafc;
        border: 1px solid #e2e8f0;
      }
      .check-row input[type="checkbox"] {
        width: auto;
        margin-top: 2px;
        cursor: pointer;
      }
      label { font-size: 12.5px; font-weight: 600; color: #334155; }
      .hint { font-size: 11.5px; color: #64748b; }
      input, textarea {
        width: 100%;
        border: 1px solid #cbd5e1;
        border-radius: 8px;
        padding: 8px 10px;
        font-size: 13.5px;
        font-family: inherit;
        color: #0f172a;
        background: #ffffff;
      }
      input:focus, textarea:focus {
        outline: none;
        border-color: #2563eb;
        box-shadow: 0 0 0 3px rgba(37, 99, 235, 0.14);
      }
      textarea { resize: vertical; min-height: 62px; }
      .banner {
        border-radius: 8px;
        padding: 9px 12px;
        font-size: 12.5px;
        line-height: 1.5;
        display: none;
      }
      .banner.show { display: block; }
      .banner.warn { background: #fffbeb; border: 1px solid #fcd34d; color: #92400e; }
      .banner.info { background: #eff6ff; border: 1px solid #93c5fd; color: #1e40af; }
      .banner.error { background: #fef2f2; border: 1px solid #fca5a5; color: #991b1b; }
      .banner a { color: inherit; font-weight: 700; text-decoration: underline; }
      .footer {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 8px;
        padding: 12px 18px;
        border-top: 1px solid #e2e8f0;
        background: #f8fafc;
        flex-wrap: wrap;
      }
      .actions { display: flex; gap: 8px; margin-left: auto; flex-wrap: wrap; }
      button.btn {
        border-radius: 8px;
        padding: 8px 14px;
        font-size: 13px;
        font-weight: 600;
        cursor: pointer;
        border: 1px solid transparent;
        font-family: inherit;
      }
      button.btn-primary { background: #2563eb; color: #ffffff; }
      button.btn-primary:hover { background: #1d4ed8; }
      button.btn-primary:disabled { opacity: 0.6; cursor: not-allowed; }
      button.btn-secondary { background: #ffffff; color: #334155; border-color: #cbd5e1; }
      button.btn-secondary:hover { background: #f1f5f9; }
      button.btn-link { background: transparent; color: #475569; padding: 6px 8px; font-weight: 500; }
      button.btn-link:hover { color: #0f172a; text-decoration: underline; }
    `;

    const backdrop = document.createElement("div");
    backdrop.className = "backdrop";
    backdrop.addEventListener("click", (e) => {
      if (e.target === backdrop) closeModal();
    });

    const card = document.createElement("div");
    card.className = "card";

    const header = document.createElement("div");
    header.className = "header";

    const h = document.createElement("h3");
    h.className = "title";
    h.textContent = titleText;

    const closeBtn = document.createElement("button");
    closeBtn.className = "close-btn";
    closeBtn.type = "button";
    closeBtn.textContent = "×";
    closeBtn.addEventListener("click", closeModal);

    header.appendChild(h);
    header.appendChild(closeBtn);

    const body = document.createElement("div");
    body.className = "body";

    const footer = document.createElement("div");
    footer.className = "footer";

    card.appendChild(header);
    card.appendChild(body);
    card.appendChild(footer);
    backdrop.appendChild(card);
    shadow.appendChild(style);
    shadow.appendChild(backdrop);

    document.documentElement.appendChild(host);
    activeHost = host;

    const onEsc = (e) => {
      if (e.key === "Escape") {
        closeModal();
        window.removeEventListener("keydown", onEsc, true);
      }
    };
    window.addEventListener("keydown", onEsc, true);

    return { host, shadow, body, footer };
  }

  function makeField(labelText, inputEl, hintText = "") {
    const wrap = document.createElement("div");
    wrap.className = "field";
    const lbl = document.createElement("label");
    lbl.textContent = labelText;
    wrap.appendChild(lbl);
    wrap.appendChild(inputEl);
    if (hintText) {
      const hint = document.createElement("div");
      hint.className = "hint";
      hint.textContent = hintText;
      wrap.appendChild(hint);
    }
    return wrap;
  }

  function openSettingsModal(returnToSubmit = false) {
    const cfg = getConfig();
    const { body, footer } = createModalShell("⚙️ Web-Translate 投递配置");

    const repoInput = document.createElement("input");
    repoInput.type = "text";
    repoInput.value = cfg.repo;
    repoInput.placeholder = DEFAULT_REPO;

    const pagesInput = document.createElement("input");
    pagesInput.type = "text";
    pagesInput.value = cfg.pagesBase;
    pagesInput.placeholder = DEFAULT_PAGES_BASE;

    const tokenInput = document.createElement("input");
    tokenInput.type = "password";
    tokenInput.value = cfg.token;
    tokenInput.placeholder = "github_pat_...";
    tokenInput.autocomplete = "off";

    const rcLabel = document.createElement("label");
    rcLabel.className = "check-row";
    const rcCheckbox = document.createElement("input");
    rcCheckbox.type = "checkbox";
    rcCheckbox.checked = cfg.rightClickBar;
    const rcText = document.createElement("span");
    rcText.textContent =
      "普通右键页面时在光标旁显示「⚡ 静默投递」快捷条（不屏蔽浏览器原生右键菜单；关闭后仍可用 Alt+右键 或 Alt+Shift+S）";
    rcLabel.appendChild(rcCheckbox);
    rcLabel.appendChild(rcText);

    body.appendChild(
      makeField("目标 GitHub 仓库（owner/repo）", repoInput, "默认：hahaleyile/Web-Translate")
    );
    body.appendChild(
      makeField("GitHub Pages 地址（用于查重）", pagesInput, "默认：https://hahaleyile.github.io/Web-Translate")
    );
    body.appendChild(
      makeField(
        "Fine-Grained PAT（仅需单仓 Issues: Read and write）",
        tokenInput,
        "仅保存在本地 Violentmonkey 扩展存储中；留空则可在投递弹窗使用「免 Token 跳转预填」"
      )
    );
    body.appendChild(rcLabel);

    const actions = document.createElement("div");
    actions.className = "actions";

    const cancelBtn = document.createElement("button");
    cancelBtn.type = "button";
    cancelBtn.className = "btn btn-secondary";
    cancelBtn.textContent = "取消";
    cancelBtn.addEventListener("click", () => {
      if (returnToSubmit) openSubmitModal();
      else closeModal();
    });

    const saveBtn = document.createElement("button");
    saveBtn.type = "button";
    saveBtn.className = "btn btn-primary";
    saveBtn.textContent = "保存配置";
    saveBtn.addEventListener("click", () => {
      saveConfig({
        repo: repoInput.value,
        pagesBase: pagesInput.value,
        token: tokenInput.value,
        rightClickBar: rcCheckbox.checked,
      });
      showToast("✅ 配置已保存", { type: "success", duration: 2500 });
      if (returnToSubmit) openSubmitModal();
      else closeModal();
    });

    actions.appendChild(cancelBtn);
    actions.appendChild(saveBtn);
    footer.appendChild(actions);
  }

  function openSubmitModal({ initialUrl = "", initialTitle = "" } = {}) {
    const cfg = getConfig();
    const cleanedUrl = cleanUrlForDisplay(initialUrl || window.location.href);
    const { body, footer } = createModalShell("📥 投递到 Web-Translate 翻译队列");

    const dupBanner = document.createElement("div");
    dupBanner.className = "banner";
    body.appendChild(dupBanner);

    const errBanner = document.createElement("div");
    errBanner.className = "banner error";
    body.appendChild(errBanner);

    const titleInput = document.createElement("input");
    titleInput.type = "text";
    titleInput.value = (initialTitle || document.title || "").trim();

    const urlInput = document.createElement("input");
    urlInput.type = "url";
    urlInput.value = cleanedUrl;

    const tagsInput = document.createElement("input");
    tagsInput.type = "text";
    tagsInput.placeholder = "如：PLT/类型论, 证明助手（逗号分隔，可选）";

    const glossaryInput = document.createElement("textarea");
    glossaryInput.placeholder = "如：deep embedding -> 深层嵌入（每行一条，可选）";

    const noteInput = document.createElement("textarea");
    noteInput.placeholder = "可选：备注背景或需要重点关注的区域";

    body.appendChild(makeField("文章标题", titleInput));
    body.appendChild(makeField("网页 URL（已自动清理追踪参数）", urlInput));
    body.appendChild(makeField("期望标签（可选）", tagsInput));
    body.appendChild(makeField("术语提示（可选）", glossaryInput));
    body.appendChild(makeField("备注（可选）", noteInput));

    const settingsBtn = document.createElement("button");
    settingsBtn.type = "button";
    settingsBtn.className = "btn btn-link";
    settingsBtn.textContent = cfg.token ? "⚙️ 配置" : "⚙️ 配置 Token";
    settingsBtn.addEventListener("click", () => openSettingsModal(true));
    footer.appendChild(settingsBtn);

    const actions = document.createElement("div");
    actions.className = "actions";

    const fallbackBtn = document.createElement("button");
    fallbackBtn.type = "button";
    fallbackBtn.className = "btn btn-secondary";
    fallbackBtn.textContent = cfg.token ? "GitHub 表单打开 ↗" : "免 Token 预填提交 ↗";
    fallbackBtn.addEventListener("click", () => {
      const target = buildPrefilledNewIssueUrl(cfg, {
        title: titleInput.value,
        url: urlInput.value,
        tags: tagsInput.value,
        glossary: glossaryInput.value,
        note: noteInput.value,
      });
      window.open(target, "_blank", "noopener,noreferrer");
      closeModal();
    });
    actions.appendChild(fallbackBtn);

    const submitBtn = document.createElement("button");
    submitBtn.type = "button";
    submitBtn.className = "btn btn-primary";
    submitBtn.textContent = cfg.token ? "提交到翻译队列" : "配置 Token 后一键提交";
    submitBtn.addEventListener("click", async () => {
      errBanner.className = "banner error";
      errBanner.textContent = "";

      const payload = {
        title: titleInput.value.trim(),
        url: urlInput.value.trim(),
        tags: tagsInput.value.trim(),
        glossary: glossaryInput.value.trim(),
        note: noteInput.value.trim(),
      };
      if (!/^https?:\/\//i.test(payload.url)) {
        errBanner.textContent = "请输入有效的 http:// 或 https:// 网页地址";
        errBanner.classList.add("show");
        return;
      }
      if (!cfg.token) {
        openSettingsModal(true);
        return;
      }

      submitBtn.disabled = true;
      submitBtn.textContent = "正在提交...";
      try {
        const created = await createQueueIssue(cfg, payload);
        closeModal();
        showToast(`✅ 已加入翻译队列 #${created.number}`, {
          type: "success",
          linkUrl: created.htmlUrl,
          linkText: "查看 Issue ↗",
        });
      } catch (err) {
        errBanner.textContent = err.message || "提交失败";
        errBanner.classList.add("show");
        submitBtn.disabled = false;
        submitBtn.textContent = "提交到翻译队列";
      }
    });
    actions.appendChild(submitBtn);
    footer.appendChild(actions);

    // Async non-blocking duplicate check against live library & open queue
    checkDuplicates(cleanedUrl, cfg).then((dup) => {
      if (!activeHost) return;
      if (dup.archived) {
        dupBanner.className = "banner warn show";
        dupBanner.textContent = `⚠️ 书库中已归档此网页：《${dup.archived.title}》 `;
        const a = document.createElement("a");
        a.href = dup.archived.liveUrl;
        a.target = "_blank";
        a.rel = "noopener noreferrer";
        a.textContent = "直接阅读 ↗";
        dupBanner.appendChild(a);
      } else if (dup.queued) {
        dupBanner.className = "banner info show";
        dupBanner.textContent = `ℹ️ 该网页已在待翻译队列中（#${dup.queued.number}） `;
        const a = document.createElement("a");
        a.href = dup.queued.htmlUrl;
        a.target = "_blank";
        a.rel = "noopener noreferrer";
        a.textContent = "查看 Issue ↗";
        dupBanner.appendChild(a);
      }
    });
  }

  async function quickSilentSubmit({ targetUrl = "", targetTitle = "" } = {}) {
    closeContextMenu();
    const cfg = getConfig();
    const cleanedUrl = cleanUrlForDisplay(targetUrl || window.location.href);
    const resolvedTitle = (targetTitle || (targetUrl ? "" : document.title) || "").trim();

    if (!/^https?:\/\//i.test(cleanedUrl)) {
      showToast("❌ 当前地址不是有效的 http/https 网页链接", { type: "error", duration: 4000 });
      return;
    }
    if (!cfg.token) {
      openSubmitModal({ initialUrl: cleanedUrl, initialTitle: resolvedTitle });
      return;
    }

    showToast("⏳ 正在查重并静默投递到翻译队列...", { type: "info", duration: 4000 });
    try {
      const dup = await checkDuplicates(cleanedUrl, cfg);
      if (dup.archived) {
        showToast(`⚠️ 书库已归档：《${dup.archived.title}》`, {
          type: "warn",
          linkUrl: dup.archived.liveUrl,
          linkText: "直接阅读 ↗",
          duration: 7000,
        });
        return;
      }
      if (dup.queued) {
        showToast(`ℹ️ 已在待翻译队列中（#${dup.queued.number}）`, {
          type: "info",
          linkUrl: dup.queued.htmlUrl,
          linkText: "查看 Issue ↗",
          duration: 7000,
        });
        return;
      }
      const created = await createQueueIssue(cfg, {
        title: resolvedTitle || cleanedUrl,
        url: cleanedUrl,
        tags: "",
        glossary: "",
        note: "",
      });
      showToast(`✅ 已静默加入翻译队列 #${created.number}`, {
        type: "success",
        linkUrl: created.htmlUrl,
        linkText: "查看 Issue ↗",
      });
    } catch (err) {
      showToast(`❌ ${err.message || "投递失败"}`, { type: "error", duration: 7000 });
    }
  }

  // ---------------------------------------------------------------------------
  // Page Right-Click Quick Bar (non-hijacking) & Alt+Right-Click Context Menu
  // ---------------------------------------------------------------------------

  function closeContextMenu() {
    if (contextMenuTimer) {
      clearTimeout(contextMenuTimer);
      contextMenuTimer = null;
    }
    if (contextMenuHost) {
      contextMenuHost.remove();
      contextMenuHost = null;
    }
  }

  function extractClickedLink(target) {
    const el = target && target.nodeType === 3 ? target.parentElement : target;
    if (!el || typeof el.closest !== "function") return null;
    const anchor = el.closest("a[href]");
    if (!anchor) return null;
    try {
      const resolved = new URL(anchor.getAttribute("href"), window.location.href);
      if (resolved.protocol !== "http:" && resolved.protocol !== "https:") return null;
      const cleanHref = cleanUrlForDisplay(resolved.toString());
      if (normalizeUrl(cleanHref) === normalizeUrl(window.location.href)) return null;
      const text = (anchor.innerText || anchor.getAttribute("title") || anchor.getAttribute("aria-label") || "")
        .trim()
        .replace(/\s+/g, " ");
      return { url: cleanHref, title: text };
    } catch {
      return null;
    }
  }

  function showPageContextMenu({ clientX, clientY, clickedLink, fullMenu = false }) {
    closeContextMenu();

    const host = document.createElement("div");
    host.id = "wt-queue-context-host";
    host.style.cssText =
      "position:fixed;left:0;top:0;z-index:2147483647;pointer-events:auto;";
    const shadow = host.attachShadow({ mode: "open" });

    const style = document.createElement("style");
    style.textContent = `
      * { box-sizing: border-box; }
      .bar {
        position: fixed;
        display: flex;
        flex-direction: ${fullMenu ? "column" : "row"};
        align-items: ${fullMenu ? "stretch" : "center"};
        gap: ${fullMenu ? "2px" : "4px"};
        padding: ${fullMenu ? "6px" : "4px 6px"};
        background: rgba(15, 23, 42, 0.94);
        color: #f8fafc;
        border: 1px solid rgba(148, 163, 184, 0.35);
        border-radius: ${fullMenu ? "10px" : "999px"};
        box-shadow: 0 10px 28px rgba(0, 0, 0, 0.35);
        backdrop-filter: blur(8px);
        font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "PingFang SC", "Microsoft YaHei", sans-serif;
        font-size: 12.5px;
        user-select: none;
        min-width: ${fullMenu ? "210px" : "auto"};
      }
      .menu-title {
        font-size: 11px;
        font-weight: 600;
        color: #94a3b8;
        padding: 4px 10px 5px;
        border-bottom: 1px solid rgba(148, 163, 184, 0.2);
        margin-bottom: 3px;
      }
      button {
        border: none;
        background: transparent;
        color: #f8fafc;
        font-family: inherit;
        font-size: 12.5px;
        font-weight: 500;
        padding: ${fullMenu ? "7px 10px" : "4px 9px"};
        border-radius: ${fullMenu ? "6px" : "999px"};
        cursor: pointer;
        text-align: left;
        white-space: nowrap;
        display: flex;
        align-items: center;
        gap: 5px;
      }
      button:hover {
        background: rgba(59, 130, 246, 0.28);
        color: #ffffff;
      }
      button.primary {
        background: ${fullMenu ? "transparent" : "rgba(37, 99, 235, 0.85)"};
        font-weight: 600;
      }
      button.primary:hover {
        background: ${fullMenu ? "rgba(59, 130, 246, 0.28)" : "#2563eb"};
      }
      .sep {
        width: ${fullMenu ? "100%" : "1px"};
        height: ${fullMenu ? "1px" : "14px"};
        background: rgba(148, 163, 184, 0.28);
        margin: ${fullMenu ? "3px 0" : "0 2px"};
      }
    `;

    const bar = document.createElement("div");
    bar.className = "bar";
    // Prevent right-click/mousedown inside our menu from dismissing itself prematurely
    bar.addEventListener("mousedown", (ev) => ev.stopPropagation());
    bar.addEventListener("contextmenu", (ev) => {
      ev.preventDefault();
      ev.stopPropagation();
    });

    if (fullMenu) {
      const hdr = document.createElement("div");
      hdr.className = "menu-title";
      hdr.textContent = "Web-Translate 翻译队列";
      bar.appendChild(hdr);
    }

    const silentBtn = document.createElement("button");
    silentBtn.type = "button";
    silentBtn.className = "primary";
    silentBtn.textContent = fullMenu ? "⚡ 静默一键投递当前页" : "⚡ 静默投递";
    silentBtn.addEventListener("click", () => quickSilentSubmit());
    bar.appendChild(silentBtn);

    if (clickedLink) {
      const linkBtn = document.createElement("button");
      linkBtn.type = "button";
      linkBtn.textContent = fullMenu ? "🔗 静默投递此链接" : "🔗 投递此链接";
      linkBtn.title = clickedLink.url;
      linkBtn.addEventListener("click", () =>
        quickSilentSubmit({ targetUrl: clickedLink.url, targetTitle: clickedLink.title })
      );
      bar.appendChild(linkBtn);
    }

    if (!fullMenu) {
      const sep = document.createElement("span");
      sep.className = "sep";
      bar.appendChild(sep);
    }

    const modalBtn = document.createElement("button");
    modalBtn.type = "button";
    modalBtn.textContent = fullMenu ? "📥 弹窗投递（填标签/术语/备注）" : "📥 详细";
    modalBtn.addEventListener("click", () => openSubmitModal());
    bar.appendChild(modalBtn);

    if (fullMenu) {
      const sep2 = document.createElement("span");
      sep2.className = "sep";
      bar.appendChild(sep2);

      const cfgBtn = document.createElement("button");
      cfgBtn.type = "button";
      cfgBtn.textContent = "⚙️ 配置 Token / 仓库 / 右键菜单";
      cfgBtn.addEventListener("click", () => openSettingsModal(false));
      bar.appendChild(cfgBtn);
    }

    shadow.appendChild(style);
    shadow.appendChild(bar);
    document.documentElement.appendChild(host);
    contextMenuHost = host;

    // Position cleanly: non-hijacking quick bar sits slightly above cursor so it never covers browser's native right-click menu
    const rect = bar.getBoundingClientRect();
    const pad = 8;
    let left = fullMenu ? clientX + 2 : clientX - 8;
    let top = fullMenu ? clientY + 2 : clientY - rect.height - 12;

    if (left + rect.width + pad > window.innerWidth) {
      left = Math.max(pad, window.innerWidth - rect.width - pad);
    }
    if (left < pad) left = pad;
    if (top < pad) {
      top = fullMenu ? pad : Math.min(window.innerHeight - rect.height - pad, clientY + 14);
    }
    if (top + rect.height + pad > window.innerHeight) {
      top = Math.max(pad, window.innerHeight - rect.height - pad);
    }

    bar.style.left = `${Math.round(left)}px`;
    bar.style.top = `${Math.round(top)}px`;

    contextMenuTimer = setTimeout(closeContextMenu, fullMenu ? 12000 : 6500);
  }

  document.addEventListener(
    "contextmenu",
    (e) => {
      if (activeHost) return;
      const target = e.target;
      const tag = (target && target.tagName) || "";
      if (tag === "INPUT" || tag === "TEXTAREA" || (target && target.isContentEditable)) {
        return;
      }

      const clickedLink = extractClickedLink(target);
      if (e.altKey && !e.ctrlKey && !e.metaKey) {
        // Alt + Right-Click opens full custom Web-Translate context menu
        e.preventDefault();
        showPageContextMenu({
          clientX: e.clientX,
          clientY: e.clientY,
          clickedLink,
          fullMenu: true,
        });
        return;
      }

      const cfg = getConfig();
      if (!cfg.rightClickBar) return;
      // Normal right-click: NEVER block browser native context menu; float a quick silent-submit pill above cursor
      showPageContextMenu({
        clientX: e.clientX,
        clientY: e.clientY,
        clickedLink,
        fullMenu: false,
      });
    },
    true
  );

  window.addEventListener(
    "mousedown",
    (ev) => {
      if (!contextMenuHost) return;
      const path = typeof ev.composedPath === "function" ? ev.composedPath() : [];
      if (ev.target === contextMenuHost || path.includes(contextMenuHost)) return;
      closeContextMenu();
    },
    true
  );
  window.addEventListener("scroll", () => closeContextMenu(), true);
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) closeContextMenu();
  });

  // ---------------------------------------------------------------------------
  // Register menu commands & keyboard shortcuts
  // ---------------------------------------------------------------------------

  if (typeof GM_registerMenuCommand === "function") {
    GM_registerMenuCommand("⚡ 静默一键投递当前页 (Alt+Shift+S)", () => quickSilentSubmit());
    GM_registerMenuCommand("📥 弹窗投递（填标签/术语/备注） (Alt+Shift+T)", () => openSubmitModal());
    GM_registerMenuCommand("⚙️ 配置 GitHub Token / 仓库 / 右键菜单", () => openSettingsModal(false));
  }

  window.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      closeContextMenu();
      return;
    }
    if (!e.altKey || !e.shiftKey || e.ctrlKey || e.metaKey) return;
    const tag = (e.target && e.target.tagName) || "";
    if (tag === "INPUT" || tag === "TEXTAREA" || (e.target && e.target.isContentEditable)) return;

    if (e.code === "KeyS") {
      e.preventDefault();
      quickSilentSubmit();
    } else if (e.code === "KeyT") {
      e.preventDefault();
      openSubmitModal();
    }
  });
})();

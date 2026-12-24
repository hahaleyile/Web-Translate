/**
 * Pure ES module shared by background.js and popup.js for Web-Translate MV3 extension.
 * Keeps URL normalization, deduplication, and GitHub Issue formatting identical to
 * scripts/pipeline/queue_check.py and userscript/web-translate-queue.user.js.
 */

export const DEFAULT_REPO = "hahaleyile/Web-Translate";
export const DEFAULT_PAGES_BASE = "https://hahaleyile.github.io/Web-Translate";
export const DEFAULT_LABEL = "to-translate";

export const STORE_KEYS = {
  token: "wt_github_token",
  repo: "wt_github_repo",
  pagesBase: "wt_pages_base",
  notifications: "wt_show_notifications",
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

let manifestCache = { pagesBase: "", fetchedAt: 0, entries: null };

export function resetManifestCache() {
  manifestCache = { pagesBase: "", fetchedAt: 0, entries: null };
}

export function sanitizeRepo(raw) {
  const s = String(raw || DEFAULT_REPO)
    .trim()
    .replace(/^https?:\/\/github\.com\//i, "")
    .replace(/\/+$/, "");
  return s || DEFAULT_REPO;
}

export function sanitizePagesBase(raw) {
  const s = String(raw || DEFAULT_PAGES_BASE)
    .trim()
    .replace(/\/+$/, "");
  return s || DEFAULT_PAGES_BASE;
}

export async function getConfig(storageArea = globalThis.chrome?.storage?.local) {
  if (!storageArea) {
    return {
      repo: DEFAULT_REPO,
      pagesBase: DEFAULT_PAGES_BASE,
      token: "",
      notifications: true,
    };
  }
  const data = await storageArea.get([
    STORE_KEYS.repo,
    STORE_KEYS.pagesBase,
    STORE_KEYS.token,
    STORE_KEYS.notifications,
  ]);
  return {
    repo: sanitizeRepo(data[STORE_KEYS.repo]),
    pagesBase: sanitizePagesBase(data[STORE_KEYS.pagesBase]),
    token: String(data[STORE_KEYS.token] || "").trim(),
    notifications: data[STORE_KEYS.notifications] !== false,
  };
}

export async function saveConfig(
  { repo, pagesBase, token, notifications },
  storageArea = globalThis.chrome?.storage?.local
) {
  const next = {
    [STORE_KEYS.repo]: sanitizeRepo(repo),
    [STORE_KEYS.pagesBase]: sanitizePagesBase(pagesBase),
    [STORE_KEYS.token]: String(token || "").trim(),
    [STORE_KEYS.notifications]: notifications !== false,
  };
  if (storageArea) {
    await storageArea.set(next);
  }
  resetManifestCache();
  return {
    repo: next[STORE_KEYS.repo],
    pagesBase: next[STORE_KEYS.pagesBase],
    token: next[STORE_KEYS.token],
    notifications: next[STORE_KEYS.notifications],
  };
}

export function cleanUrlForDisplay(rawUrl) {
  try {
    const u = new URL(String(rawUrl || "").trim());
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
    return String(rawUrl || "").trim();
  }
}

export function normalizeUrl(rawUrl) {
  try {
    const u = new URL(String(rawUrl || "").trim());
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
    return String(rawUrl || "").trim().toLowerCase();
  }
}

export function deriveTitleFromUrl(rawUrl) {
  try {
    const u = new URL(rawUrl);
    const segments = u.pathname
      .split("/")
      .map((s) => s.trim())
      .filter(Boolean);
    if (segments.length > 0) {
      const last = decodeURIComponent(segments[segments.length - 1])
        .replace(/\.(html?|php|aspx?|md)$/i, "")
        .replace(/[_-]+/g, " ")
        .trim();
      if (last && last.length >= 2) {
        return `${last} (${u.hostname})`;
      }
    }
    return u.hostname || rawUrl;
  } catch {
    return String(rawUrl || "").trim();
  }
}

export function buildIssueTitle(rawTitle, url) {
  const base = String(rawTitle || "").trim().replace(/\s+/g, " ");
  const safeTitle = base || deriveTitleFromUrl(url) || url;
  const clipped = safeTitle.length > 90 ? `${safeTitle.slice(0, 89)}…` : safeTitle;
  return clipped.startsWith("[翻译]") ? clipped : `[翻译] ${clipped}`;
}

export function buildIssueBody({ url, tags = "", glossary = "", note = "" }) {
  const sections = [`### 网页 URL\n\n${String(url || "").trim()}`];
  if (tags && String(tags).trim()) sections.push(`### 期望标签\n\n${String(tags).trim()}`);
  if (glossary && String(glossary).trim()) {
    sections.push(`### 术语提示\n\n${String(glossary).trim()}`);
  }
  if (note && String(note).trim()) sections.push(`### 备注\n\n${String(note).trim()}`);
  return `${sections.join("\n\n")}\n`;
}

export function buildPrefilledNewIssueUrl(cfg, { title, url, tags, glossary, note }) {
  const params = new URLSearchParams();
  params.set("template", "translate.yml");
  params.set("title", buildIssueTitle(title, url));
  params.set("url", String(url || "").trim());
  if (tags && String(tags).trim()) params.set("tags", String(tags).trim());
  if (glossary && String(glossary).trim()) params.set("glossary", String(glossary).trim());
  if (note && String(note).trim()) params.set("note", String(note).trim());
  return `https://github.com/${sanitizeRepo(cfg.repo)}/issues/new?${params.toString()}`;
}

export function isSelfLibraryUrl(targetUrl, pagesBase) {
  try {
    const t = new URL(targetUrl);
    const b = new URL(sanitizePagesBase(pagesBase));
    if (t.origin.toLowerCase() !== b.origin.toLowerCase()) return false;
    const basePath = b.pathname.replace(/\/+$/, "");
    return !basePath || t.pathname === basePath || t.pathname.startsWith(`${basePath}/`);
  } catch {
    return false;
  }
}

async function fetchWithTimeout(fetchImpl, url, options = {}, timeoutMs = 10000) {
  const controller = typeof AbortController === "function" ? new AbortController() : null;
  const timer = controller ? setTimeout(() => controller.abort(), timeoutMs) : null;
  try {
    return await fetchImpl(url, controller ? { ...options, signal: controller.signal } : options);
  } finally {
    if (timer) clearTimeout(timer);
  }
}

export async function fetchManifestEntries(pagesBase, fetchImpl = globalThis.fetch) {
  const base = sanitizePagesBase(pagesBase);
  const now = Date.now();
  if (
    manifestCache.entries &&
    manifestCache.pagesBase === base &&
    now - manifestCache.fetchedAt < 5 * 60 * 1000
  ) {
    return manifestCache.entries;
  }
  try {
    const res = await fetchWithTimeout(
      fetchImpl,
      `${base}/manifest.json`,
      { headers: { Accept: "application/json" }, cache: "no-store" },
      8000
    );
    if (res.ok) {
      const parsed = await res.json();
      const list = Array.isArray(parsed) ? parsed : Array.isArray(parsed.pages) ? parsed.pages : [];
      manifestCache = { pagesBase: base, fetchedAt: now, entries: list };
      return list;
    }
  } catch {
    // Non-fatal: manifest fetch failure shouldn't block queueing
  }
  return [];
}

export async function fetchOpenQueueIssues(cfg, fetchImpl = globalThis.fetch) {
  try {
    const headers = {
      Accept: "application/vnd.github+json",
      "X-GitHub-Api-Version": "2022-11-28",
    };
    if (cfg.token) headers.Authorization = `Bearer ${cfg.token}`;
    const res = await fetchWithTimeout(
      fetchImpl,
      `https://api.github.com/repos/${sanitizeRepo(cfg.repo)}/issues?state=open&per_page=100`,
      { headers, cache: "no-store" },
      8000
    );
    if (res.ok) {
      const list = await res.json();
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

export async function checkDuplicates(targetUrl, cfg, fetchImpl = globalThis.fetch) {
  const norm = normalizeUrl(targetUrl);
  const result = { archived: null, queued: null };
  const base = sanitizePagesBase(cfg.pagesBase);

  const [entries, openIssues] = await Promise.all([
    fetchManifestEntries(base, fetchImpl),
    fetchOpenQueueIssues(cfg, fetchImpl),
  ]);

  for (const item of entries) {
    if (item.source_url && normalizeUrl(item.source_url) === norm) {
      result.archived = {
        slug: item.slug,
        title: item.title_zh || item.title_en || item.slug,
        liveUrl: `${base}/pages/${item.slug}/index.html`,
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

export async function createQueueIssue(cfg, payload, fetchImpl = globalThis.fetch) {
  if (!cfg.token) {
    throw new Error("尚未配置 GitHub Fine-Grained PAT");
  }
  const repo = sanitizeRepo(cfg.repo);
  const res = await fetchWithTimeout(
    fetchImpl,
    `https://api.github.com/repos/${repo}/issues`,
    {
      method: "POST",
      headers: {
        Accept: "application/vnd.github+json",
        "Content-Type": "application/json",
        Authorization: `Bearer ${cfg.token}`,
        "X-GitHub-Api-Version": "2022-11-28",
      },
      body: JSON.stringify({
        title: buildIssueTitle(payload.title, payload.url),
        body: buildIssueBody(payload),
        labels: [DEFAULT_LABEL],
      }),
    },
    15000
  );

  let bodyJson = {};
  try {
    bodyJson = await res.json();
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
    throw new Error("Token 无效或已过期（HTTP 401），请在配置页更新 PAT");
  }
  if (res.status === 403) {
    throw new Error(
      `权限不足（HTTP 403）：请确认 Fine-Grained PAT 已授予 ${repo} 的 Issues: Read and write 权限`
    );
  }
  if (res.status === 404) {
    throw new Error(`找不到仓库 ${repo}（HTTP 404），请检查仓库名或 Token 权限`);
  }
  throw new Error(`提交失败（HTTP ${res.status}）：${bodyJson.message || "未知错误"}`);
}

export async function silentSubmitUrl({
  url,
  title = "",
  cfg,
  fetchImpl = globalThis.fetch,
}) {
  const cleanedUrl = cleanUrlForDisplay(url);
  if (!/^https?:\/\//i.test(cleanedUrl)) {
    return {
      status: "invalid_url",
      message: "仅支持 http:// 或 https:// 网页链接",
    };
  }
  if (isSelfLibraryUrl(cleanedUrl, cfg.pagesBase)) {
    return {
      status: "self_library",
      url: cleanedUrl,
      message: "当前页面已在 Web-Translate 双语书库中",
    };
  }
  if (!cfg.token) {
    return {
      status: "no_token",
      url: cleanedUrl,
      message: "尚未配置 GitHub PAT，点击通知或扩展图标即可配置",
    };
  }

  try {
    const dup = await checkDuplicates(cleanedUrl, cfg, fetchImpl);
    if (dup.archived) {
      return {
        status: "archived",
        url: cleanedUrl,
        title: dup.archived.title,
        liveUrl: dup.archived.liveUrl,
        message: `书库已归档：《${dup.archived.title}》（点击查看）`,
      };
    }
    if (dup.queued) {
      return {
        status: "queued",
        url: cleanedUrl,
        issueNumber: dup.queued.number,
        htmlUrl: dup.queued.htmlUrl,
        message: `已在待翻译队列中（#${dup.queued.number}，点击查看）`,
      };
    }

    const created = await createQueueIssue(
      cfg,
      {
        title: String(title || "").trim() || deriveTitleFromUrl(cleanedUrl),
        url: cleanedUrl,
        tags: "",
        glossary: "",
        note: "",
      },
      fetchImpl
    );
    return {
      status: "created",
      url: cleanedUrl,
      issueNumber: created.number,
      htmlUrl: created.htmlUrl,
      message: `已静默加入翻译队列 #${created.number}（点击查看 Issue）`,
    };
  } catch (err) {
    return {
      status: "error",
      url: cleanedUrl,
      message: err?.message || "投递失败",
    };
  }
}

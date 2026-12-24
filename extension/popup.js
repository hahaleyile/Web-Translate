import {
  buildPrefilledNewIssueUrl,
  checkDuplicates,
  cleanUrlForDisplay,
  createQueueIssue,
  getConfig,
  isSelfLibraryUrl,
  saveConfig,
} from "./lib/queue_core.js";

const tabSubmit = document.getElementById("tab-submit");
const tabSettings = document.getElementById("tab-settings");
const viewSubmit = document.getElementById("view-submit");
const viewSettings = document.getElementById("view-settings");

const dupBanner = document.getElementById("dup-banner");
const submitStatus = document.getElementById("submit-status");
const settingsStatus = document.getElementById("settings-status");

const inputTitle = document.getElementById("input-title");
const inputUrl = document.getElementById("input-url");
const inputTags = document.getElementById("input-tags");
const inputGlossary = document.getElementById("input-glossary");
const inputNote = document.getElementById("input-note");
const linkLibrary = document.getElementById("link-library");
const btnFallback = document.getElementById("btn-fallback");
const btnSubmit = document.getElementById("btn-submit");

const cfgRepo = document.getElementById("cfg-repo");
const cfgPages = document.getElementById("cfg-pages");
const cfgToken = document.getElementById("cfg-token");
const cfgNotif = document.getElementById("cfg-notif");
const btnToggleToken = document.getElementById("btn-toggle-token");
const btnShortcuts = document.getElementById("btn-shortcuts");
const btnSaveCfg = document.getElementById("btn-save-cfg");

let currentConfig = null;

function setBanner(el, type, text, linkHref = "", linkLabel = "") {
  el.textContent = "";
  if (!text) {
    el.className = "banner";
    return;
  }
  el.className = `banner ${type} show`;
  el.appendChild(document.createTextNode(text));
  if (linkHref) {
    el.appendChild(document.createTextNode(" "));
    const a = document.createElement("a");
    a.href = linkHref;
    a.target = "_blank";
    a.rel = "noopener noreferrer";
    a.textContent = linkLabel || "查看 ↗";
    el.appendChild(a);
  }
}

function switchTab(target) {
  const isSettings = target === "settings";
  tabSubmit.classList.toggle("active", !isSettings);
  tabSubmit.setAttribute("aria-selected", String(!isSettings));
  tabSettings.classList.toggle("active", isSettings);
  tabSettings.setAttribute("aria-selected", String(isSettings));
  viewSubmit.classList.toggle("active", !isSettings);
  viewSettings.classList.toggle("active", isSettings);
}

function applyConfigToUi(cfg) {
  currentConfig = cfg;
  cfgRepo.value = cfg.repo;
  cfgPages.value = cfg.pagesBase;
  cfgToken.value = cfg.token;
  cfgNotif.checked = cfg.notifications;
  linkLibrary.href = `${cfg.pagesBase}/`;
  btnFallback.textContent = cfg.token ? "GitHub 表单 ↗" : "免 Token 预填 ↗";
  btnSubmit.textContent = cfg.token ? "提交到队列" : "去配置 Token";
}

async function runDuplicateCheck(url) {
  setBanner(dupBanner, "", "");
  if (!/^https?:\/\//i.test(url)) return;
  if (isSelfLibraryUrl(url, currentConfig.pagesBase)) {
    setBanner(dupBanner, "info", "ℹ️ 当前页面本身就在 Web-Translate 双语书库中。");
    return;
  }
  const dup = await checkDuplicates(url, currentConfig);
  if (dup.archived) {
    setBanner(
      dupBanner,
      "warn",
      `⚠️ 书库中已归档此网页：《${dup.archived.title}》`,
      dup.archived.liveUrl,
      "直接阅读 ↗"
    );
  } else if (dup.queued) {
    setBanner(
      dupBanner,
      "info",
      `ℹ️ 该网页已在待翻译队列中（#${dup.queued.number}）`,
      dup.queued.htmlUrl,
      "查看 Issue ↗"
    );
  }
}

async function init() {
  const cfg = await getConfig();
  applyConfigToUi(cfg);

  const params = new URLSearchParams(window.location.search);
  const inOptionsFrame = window.top !== window.self;
  if (params.get("view") === "settings" || inOptionsFrame) {
    switchTab("settings");
  }

  try {
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    if (tab?.url && /^https?:\/\//i.test(tab.url)) {
      const cleaned = cleanUrlForDisplay(tab.url);
      inputUrl.value = cleaned;
      inputTitle.value = (tab.title || "").trim();
      runDuplicateCheck(cleaned);
    } else if (!cfg.token) {
      switchTab("settings");
    }
  } catch {
    if (!cfg.token) switchTab("settings");
  }
}

tabSubmit.addEventListener("click", () => switchTab("submit"));
tabSettings.addEventListener("click", () => switchTab("settings"));

btnToggleToken.addEventListener("click", () => {
  cfgToken.type = cfgToken.type === "password" ? "text" : "password";
});

btnShortcuts.addEventListener("click", () => {
  if (chrome?.tabs?.create) {
    chrome.tabs.create({ url: "chrome://extensions/shortcuts" });
  }
});

btnSaveCfg.addEventListener("click", async () => {
  const saved = await saveConfig({
    repo: cfgRepo.value,
    pagesBase: cfgPages.value,
    token: cfgToken.value,
    notifications: cfgNotif.checked,
  });
  applyConfigToUi(saved);
  setBanner(settingsStatus, "success", "✅ 配置已保存，原生右键一级菜单已就绪。");
  if (inputUrl.value.trim()) {
    runDuplicateCheck(inputUrl.value.trim());
  }
});

btnFallback.addEventListener("click", () => {
  const target = buildPrefilledNewIssueUrl(currentConfig, {
    title: inputTitle.value,
    url: inputUrl.value,
    tags: inputTags.value,
    glossary: inputGlossary.value,
    note: inputNote.value,
  });
  if (chrome?.tabs?.create) {
    chrome.tabs.create({ url: target });
  } else {
    window.open(target, "_blank", "noopener,noreferrer");
  }
});

btnSubmit.addEventListener("click", async () => {
  setBanner(submitStatus, "", "");
  const payload = {
    title: inputTitle.value.trim(),
    url: inputUrl.value.trim(),
    tags: inputTags.value.trim(),
    glossary: inputGlossary.value.trim(),
    note: inputNote.value.trim(),
  };

  if (!/^https?:\/\//i.test(payload.url)) {
    setBanner(submitStatus, "error", "请输入有效的 http:// 或 https:// 网页地址。");
    return;
  }

  if (!currentConfig.token) {
    switchTab("settings");
    setBanner(settingsStatus, "info", "请先填写 Fine-Grained PAT（或在投递页使用「免 Token 预填 ↗」）。");
    cfgToken.focus();
    return;
  }

  btnSubmit.disabled = true;
  btnSubmit.textContent = "正在提交...";
  try {
    const created = await createQueueIssue(currentConfig, payload);
    setBanner(
      submitStatus,
      "success",
      `✅ 已加入翻译队列 #${created.number}`,
      created.htmlUrl,
      "查看 Issue ↗"
    );
    btnSubmit.textContent = "再次提交";
  } catch (err) {
    setBanner(submitStatus, "error", err?.message || "提交失败");
    btnSubmit.textContent = "提交到队列";
  } finally {
    btnSubmit.disabled = false;
  }
});

init();

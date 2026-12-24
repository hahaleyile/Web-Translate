import { getConfig, normalizeUrl, silentSubmitUrl } from "./lib/queue_core.js";

const MENU_PAGE_ID = "wt-submit-page";
const MENU_LINK_ID = "wt-submit-link";
const NOTIF_STORAGE_KEY = "wt_notif_urls";

let badgeResetTimer = null;

function registerContextMenus() {
  chrome.contextMenus.removeAll(() => {
    // Disjoint contexts keep exactly 1 visible item at once, so Chrome displays
    // it directly at the top level of the native right-click menu (no submenu).
    chrome.contextMenus.create(
      {
        id: MENU_PAGE_ID,
        title: "静默投递当前页到 Web-Translate",
        contexts: ["page", "selection"],
        documentUrlPatterns: ["http://*/*", "https://*/*"],
      },
      () => void chrome.runtime.lastError
    );

    chrome.contextMenus.create(
      {
        id: MENU_LINK_ID,
        title: "静默投递此链接到 Web-Translate",
        contexts: ["link"],
        targetUrlPatterns: ["http://*/*", "https://*/*"],
        documentUrlPatterns: ["http://*/*", "https://*/*"],
      },
      () => void chrome.runtime.lastError
    );
  });
}

chrome.runtime.onInstalled.addListener(() => {
  registerContextMenus();
});

chrome.runtime.onStartup.addListener(() => {
  registerContextMenus();
});

async function setBadge(text, color, autoClearMs = 4500) {
  if (badgeResetTimer) {
    clearTimeout(badgeResetTimer);
    badgeResetTimer = null;
  }
  try {
    await chrome.action.setBadgeText({ text });
    if (color) {
      await chrome.action.setBadgeBackgroundColor({ color });
    }
    if (chrome.action.setBadgeTextColor) {
      await chrome.action.setBadgeTextColor({ color: "#ffffff" });
    }
    if (autoClearMs > 0) {
      badgeResetTimer = setTimeout(() => {
        chrome.action.setBadgeText({ text: "" }).catch(() => {});
        badgeResetTimer = null;
      }, autoClearMs);
    }
  } catch {
    // Non-fatal
  }
}

async function rememberNotificationAction(notifId, action) {
  if (!action) return;
  const store = chrome.storage.session || chrome.storage.local;
  try {
    const data = await store.get(NOTIF_STORAGE_KEY);
    const map = data[NOTIF_STORAGE_KEY] || {};
    map[notifId] = action;
    // Keep only latest 20 notification mappings
    const keys = Object.keys(map);
    if (keys.length > 20) {
      for (const oldKey of keys.slice(0, keys.length - 20)) {
        delete map[oldKey];
      }
    }
    await store.set({ [NOTIF_STORAGE_KEY]: map });
  } catch {
    // Non-fatal
  }
}

async function notifyUser(cfg, { title, message, action = null }) {
  if (!cfg.notifications) return;
  const notifId = `wt-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
  await rememberNotificationAction(notifId, action);
  try {
    chrome.notifications.create(
      notifId,
      {
        type: "basic",
        iconUrl: chrome.runtime.getURL("icons/icon128.png"),
        title,
        message,
        priority: 1,
      },
      () => void chrome.runtime.lastError
    );
  } catch {
    // Non-fatal
  }
}

async function runSilentSubmit({ url, title, isLink = false }) {
  const cfg = await getConfig();
  await setBadge("…", "#2563eb", 0);

  const res = await silentSubmitUrl({ url, title, cfg });
  if (res.status === "created") {
    await setBadge("✓", "#10b981", 4500);
    await notifyUser(cfg, {
      title: isLink ? "Web-Translate · 链接已入队" : "Web-Translate · 投递成功",
      message: res.message,
      action: { type: "url", url: res.htmlUrl },
    });
    return;
  }

  if (res.status === "archived") {
    await setBadge("已存", "#f59e0b", 4500);
    await notifyUser(cfg, {
      title: "Web-Translate · 书库已归档",
      message: res.message,
      action: { type: "url", url: res.liveUrl },
    });
    return;
  }

  if (res.status === "queued") {
    await setBadge("队列", "#3b82f6", 4500);
    await notifyUser(cfg, {
      title: "Web-Translate · 已在队列中",
      message: res.message,
      action: { type: "url", url: res.htmlUrl },
    });
    return;
  }

  if (res.status === "self_library") {
    await setBadge("已存", "#64748b", 3500);
    await notifyUser(cfg, {
      title: "Web-Translate",
      message: res.message,
    });
    return;
  }

  if (res.status === "no_token") {
    await setBadge("!", "#f59e0b", 5500);
    await notifyUser(cfg, {
      title: "Web-Translate · 需配置 Token",
      message: res.message,
      action: { type: "settings" },
    });
    return;
  }

  await setBadge("!", "#ef4444", 5500);
  await notifyUser(cfg, {
    title: "Web-Translate · 投递失败",
    message: res.message,
  });
}

chrome.contextMenus.onClicked.addListener((info, tab) => {
  if (info.menuItemId === MENU_LINK_ID && info.linkUrl) {
    const sameAsTab = tab?.url && normalizeUrl(info.linkUrl) === normalizeUrl(tab.url);
    const linkTitle = sameAsTab ? tab?.title || "" : info.selectionText || "";
    runSilentSubmit({ url: info.linkUrl, title: linkTitle, isLink: !sameAsTab });
    return;
  }

  if (info.menuItemId === MENU_PAGE_ID) {
    const pageUrl = tab?.url || info.pageUrl || "";
    const pageTitle = tab?.title || "";
    runSilentSubmit({ url: pageUrl, title: pageTitle, isLink: false });
  }
});

chrome.commands.onCommand.addListener(async (command) => {
  if (command !== "silent-submit-current") return;
  try {
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    if (!tab?.url) return;
    await runSilentSubmit({ url: tab.url, title: tab.title || "", isLink: false });
  } catch {
    // Non-fatal
  }
});

chrome.notifications.onClicked.addListener(async (notifId) => {
  chrome.notifications.clear(notifId);
  const store = chrome.storage.session || chrome.storage.local;
  try {
    const data = await store.get(NOTIF_STORAGE_KEY);
    const map = data[NOTIF_STORAGE_KEY] || {};
    const action = map[notifId];
    if (!action) return;
    delete map[notifId];
    await store.set({ [NOTIF_STORAGE_KEY]: map });

    if (action.type === "url" && action.url) {
      await chrome.tabs.create({ url: action.url });
    } else if (action.type === "settings") {
      await chrome.runtime.openOptionsPage();
    }
  } catch {
    // Non-fatal
  }
});

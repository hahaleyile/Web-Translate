(function (global) {
  "use strict";

  var STORAGE_KEY = "web-translate-bookmarks-v1";
  var COLLAPSE_KEY = "web-translate-tree-collapsed-v1";

  function normCat(raw) {
    return String(raw || "")
      .split("/")
      .map(function (s) { return s.trim(); })
      .filter(Boolean)
      .join("/");
  }

  function catMatchesPrefix(cat, prefix) {
    var c = String(cat || "").toLowerCase();
    var p = String(prefix || "").toLowerCase();
    return c === p || c.indexOf(p + "/") === 0;
  }

  function loadStore() {
    try {
      var raw = localStorage.getItem(STORAGE_KEY);
      if (raw) {
        var parsed = JSON.parse(raw);
        if (parsed && typeof parsed === "object") {
          return {
            version: 1,
            updatedAt: parsed.updatedAt || "",
            categories: Array.isArray(parsed.categories) ? parsed.categories.map(normCat).filter(Boolean) : [],
            items: parsed.items && typeof parsed.items === "object" && !Array.isArray(parsed.items) ? parsed.items : {}
          };
        }
      }
    } catch (e) {}
    return { version: 1, updatedAt: "", categories: [], items: {} };
  }

  function saveStore(store) {
    store.updatedAt = new Date().toISOString();
    var seen = {};
    var cats = [];
    (store.categories || []).forEach(function (c) {
      var n = normCat(c);
      if (n && !seen[n.toLowerCase()]) {
        seen[n.toLowerCase()] = true;
        cats.push(n);
      }
    });
    Object.keys(store.items || {}).forEach(function (slug) {
      var it = store.items[slug];
      if (!it) return;
      (it.categories || []).forEach(function (c) {
        var n = normCat(c);
        if (n && !seen[n.toLowerCase()]) {
          seen[n.toLowerCase()] = true;
          cats.push(n);
        }
      });
    });
    cats.sort(function (a, b) { return a.localeCompare(b, "zh-CN"); });
    store.categories = cats;
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(store));
    } catch (e) {}
  }

  function getItem(store, slug) {
    var it = (store.items || {})[slug];
    if (!it) return { starred: false, categories: [], note: "", updatedAt: "" };
    return {
      starred: Boolean(it.starred),
      categories: Array.isArray(it.categories) ? it.categories.map(normCat).filter(Boolean) : [],
      note: typeof it.note === "string" ? it.note : "",
      updatedAt: it.updatedAt || ""
    };
  }

  function setItem(store, slug, item) {
    var cleanCats = (item.categories || []).map(normCat).filter(Boolean);
    var hasNote = Boolean((item.note || "").trim());
    if (!item.starred && !hasNote && cleanCats.length === 0) {
      delete store.items[slug];
    } else {
      store.items[slug] = {
        starred: Boolean(item.starred),
        categories: cleanCats,
        note: item.note || "",
        updatedAt: new Date().toISOString()
      };
    }
    saveStore(store);
  }

  function loadCollapsed() {
    try {
      var parsed = JSON.parse(localStorage.getItem(COLLAPSE_KEY) || "{}");
      return parsed && typeof parsed === "object" ? parsed : {};
    } catch (e) {
      return {};
    }
  }

  function saveCollapsed(map) {
    try {
      localStorage.setItem(COLLAPSE_KEY, JSON.stringify(map));
    } catch (e) {}
  }

  global.WebTranslateStore = {
    STORAGE_KEY: STORAGE_KEY,
    COLLAPSE_KEY: COLLAPSE_KEY,
    normCat: normCat,
    catMatchesPrefix: catMatchesPrefix,
    loadStore: loadStore,
    saveStore: saveStore,
    getItem: getItem,
    setItem: setItem,
    loadCollapsed: loadCollapsed,
    saveCollapsed: saveCollapsed
  };
})(window);

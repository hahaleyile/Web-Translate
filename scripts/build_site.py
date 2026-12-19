#!/usr/bin/env python3
"""
Static site builder for the Web-Translate GitHub Pages bilingual library.

Scans `pages/<slug>/{index.html,meta.json}`, validates every entry, copies pages
into `<output_dir>/pages/<slug>/` (injecting a lightweight "← 书库" back-link and
a CSS-isolated "☆ 收藏 / 层级分类 / 备注" popover synced via localStorage), and
generates a searchable library homepage with collapsible hierarchical category
tree, bookmarks, notes, and JSON import/export at `<output_dir>/index.html`.
"""

from __future__ import annotations

import argparse
import html
import json
import re
import shutil
import sys
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

STORAGE_KEY = "web-translate-bookmarks-v1"


# ==========================================================================
# In-Page Bookmark, Hierarchical Category & Note Widget (injected into pages)
# ==========================================================================

PAGE_BOOKMARK_CSS = r"""
/* === Web-Translate In-Page Bookmark & Note Popover (CSS-isolated) === */
.bi-reader-bar__bm-btn {
  all: unset;
  cursor: pointer !important;
  display: inline-flex !important;
  align-items: center !important;
  gap: 4px !important;
  padding: 5px 8px !important;
  border-radius: 999px !important;
  color: #393e46 !important;
  font-size: 12px !important;
  font-weight: 600 !important;
  white-space: nowrap !important;
  transition: background 0.15s ease, color 0.15s ease !important;
}
.bi-reader-bar__bm-btn:hover {
  background: #eceef1 !important;
  color: #d97706 !important;
}
.bi-reader-bar__bm-btn.is-starred {
  color: #d97706 !important;
  background: rgba(245, 158, 11, 0.14) !important;
}
.bi-reader-bar__bm-dot {
  display: none !important;
  width: 6px !important;
  height: 6px !important;
  border-radius: 50% !important;
  background: #0092ca !important;
}
.bi-reader-bar__bm-btn.has-note .bi-reader-bar__bm-dot {
  display: inline-block !important;
}

.bi-bm-panel {
  all: initial;
  position: fixed !important;
  right: 16px !important;
  bottom: 62px !important;
  z-index: 2147483641 !important;
  width: 356px !important;
  max-width: calc(100vw - 24px) !important;
  max-height: calc(100vh - 96px) !important;
  display: none !important;
  flex-direction: column !important;
  background: rgba(255, 255, 255, 0.98) !important;
  backdrop-filter: blur(12px) !important;
  -webkit-backdrop-filter: blur(12px) !important;
  border: 1px solid rgba(15, 23, 42, 0.15) !important;
  border-radius: 14px !important;
  box-shadow: 0 12px 36px rgba(15, 23, 42, 0.22) !important;
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif !important;
  font-size: 13px !important;
  line-height: 1.5 !important;
  color: #1f242d !important;
  overflow: hidden !important;
  box-sizing: border-box !important;
}
.bi-bm-panel.is-open {
  display: flex !important;
}
.bi-bm-panel * {
  box-sizing: border-box !important;
  font-family: inherit !important;
}
.bi-bm-panel__head {
  display: flex !important;
  align-items: center !important;
  justify-content: space-between !important;
  gap: 8px !important;
  padding: 12px 14px !important;
  border-bottom: 1px solid #e5e7eb !important;
  background: #f8fafc !important;
}
.bi-bm-panel__title {
  font-size: 13px !important;
  font-weight: 700 !important;
  color: #1f242d !important;
  overflow: hidden !important;
  text-overflow: ellipsis !important;
  white-space: nowrap !important;
}
.bi-bm-panel__head-actions {
  display: flex !important;
  align-items: center !important;
  gap: 6px !important;
  flex-shrink: 0 !important;
}
.bi-bm-star-toggle {
  all: unset;
  cursor: pointer !important;
  display: inline-flex !important;
  align-items: center !important;
  gap: 4px !important;
  padding: 4px 10px !important;
  border-radius: 999px !important;
  border: 1px solid #d1d5db !important;
  background: #ffffff !important;
  color: #374151 !important;
  font-size: 12px !important;
  font-weight: 600 !important;
}
.bi-bm-star-toggle.is-starred {
  border-color: #f59e0b !important;
  background: #fef3c7 !important;
  color: #b45309 !important;
}
.bi-bm-close {
  all: unset;
  cursor: pointer !important;
  width: 24px !important;
  height: 24px !important;
  border-radius: 6px !important;
  display: inline-flex !important;
  align-items: center !important;
  justify-content: center !important;
  color: #6b7280 !important;
  font-size: 16px !important;
  font-weight: 600 !important;
}
.bi-bm-close:hover {
  background: #e5e7eb !important;
  color: #111827 !important;
}
.bi-bm-panel__body {
  padding: 12px 14px !important;
  overflow-y: auto !important;
  display: flex !important;
  flex-direction: column !important;
  gap: 12px !important;
}
.bi-bm-section__label {
  display: flex !important;
  align-items: center !important;
  justify-content: space-between !important;
  font-size: 12px !important;
  font-weight: 700 !important;
  color: #4b5563 !important;
  margin-bottom: 6px !important;
}
.bi-bm-section__hint {
  font-weight: 400 !important;
  font-size: 11px !important;
  color: #6b7280 !important;
}
.bi-bm-chips {
  display: flex !important;
  flex-wrap: wrap !important;
  gap: 6px !important;
  margin-bottom: 8px !important;
}
.bi-bm-chip {
  all: unset;
  cursor: pointer !important;
  display: inline-flex !important;
  align-items: center !important;
  gap: 4px !important;
  padding: 3px 9px !important;
  border-radius: 999px !important;
  border: 1px solid #d1d5db !important;
  background: #f3f4f6 !important;
  color: #374151 !important;
  font-size: 12px !important;
  transition: all 0.12s ease !important;
}
.bi-bm-chip:hover {
  border-color: #0092ca !important;
  color: #0077a8 !important;
}
.bi-bm-chip.is-selected {
  background: #0092ca !important;
  border-color: #0092ca !important;
  color: #ffffff !important;
}
.bi-bm-empty-cats {
  font-size: 12px !important;
  color: #9ca3af !important;
}
.bi-bm-add-row {
  display: flex !important;
  gap: 6px !important;
}
.bi-bm-input {
  all: unset;
  flex: 1 !important;
  min-width: 0 !important;
  padding: 6px 10px !important;
  border: 1px solid #d1d5db !important;
  border-radius: 8px !important;
  background: #ffffff !important;
  color: #1f242d !important;
  font-size: 12.5px !important;
  text-align: left !important;
  cursor: text !important;
}
.bi-bm-input:focus {
  border-color: #0092ca !important;
  box-shadow: 0 0 0 2px rgba(0, 146, 202, 0.18) !important;
}
.bi-bm-add-btn {
  all: unset;
  cursor: pointer !important;
  padding: 6px 12px !important;
  border-radius: 8px !important;
  background: #0092ca !important;
  color: #ffffff !important;
  font-size: 12px !important;
  font-weight: 600 !important;
  white-space: nowrap !important;
}
.bi-bm-add-btn:hover {
  background: #0077a8 !important;
}
.bi-bm-textarea {
  all: unset;
  display: block !important;
  width: 100% !important;
  min-height: 86px !important;
  max-height: 220px !important;
  padding: 8px 10px !important;
  border: 1px solid #d1d5db !important;
  border-radius: 8px !important;
  background: #ffffff !important;
  color: #1f242d !important;
  font-size: 12.5px !important;
  line-height: 1.55 !important;
  text-align: left !important;
  cursor: text !important;
  white-space: pre-wrap !important;
  overflow-y: auto !important;
  resize: vertical !important;
}
.bi-bm-textarea:focus {
  border-color: #0092ca !important;
  box-shadow: 0 0 0 2px rgba(0, 146, 202, 0.18) !important;
}
.bi-bm-panel__foot {
  display: flex !important;
  align-items: center !important;
  justify-content: space-between !important;
  padding: 8px 14px !important;
  border-top: 1px solid #e5e7eb !important;
  background: #f8fafc !important;
  font-size: 11.5px !important;
  color: #6b7280 !important;
}
.bi-bm-status {
  color: #059669 !important;
  font-weight: 600 !important;
}
.bi-bm-manage-link {
  all: unset;
  cursor: pointer !important;
  color: #0092ca !important;
  font-weight: 600 !important;
}
.bi-bm-manage-link:hover {
  text-decoration: underline !important;
}
@media (max-width: 520px) {
  .bi-reader-bar__home-text,
  .bi-reader-bar__bm-text,
  .bi-reader-bar__link-text {
    display: none !important;
  }
  .bi-bm-panel {
    left: 10px !important;
    right: 10px !important;
    bottom: 56px !important;
    width: auto !important;
  }
}
@media print {
  .bi-bm-panel { display: none !important; }
}
""".strip()

PAGE_BOOKMARK_JS = r"""
(function () {
  var STORAGE_KEY = "__STORAGE_KEY__";
  var SLUG = "__SLUG__";

  function normCat(raw) {
    return String(raw || "")
      .split("/")
      .map(function (s) { return s.trim(); })
      .filter(Boolean)
      .join("/");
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
            items: parsed.items && typeof parsed.items === "object" ? parsed.items : {}
          };
        }
      }
    } catch (e) {}
    return { version: 1, updatedAt: "", categories: [], items: {} };
  }

  function saveStore(store) {
    store.updatedAt = new Date().toISOString();
    var catSet = {};
    var uniqueCats = [];
    (store.categories || []).forEach(function (c) {
      var n = normCat(c);
      if (n && !catSet[n.toLowerCase()]) {
        catSet[n.toLowerCase()] = true;
        uniqueCats.push(n);
      }
    });
    Object.keys(store.items || {}).forEach(function (slug) {
      var it = store.items[slug];
      if (!it) return;
      (it.categories || []).forEach(function (c) {
        var n = normCat(c);
        if (n && !catSet[n.toLowerCase()]) {
          catSet[n.toLowerCase()] = true;
          uniqueCats.push(n);
        }
      });
    });
    uniqueCats.sort(function (a, b) { return a.localeCompare(b, "zh-CN"); });
    store.categories = uniqueCats;
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(store));
    } catch (e) {}
  }

  function getItem(store) {
    var it = store.items[SLUG];
    if (!it) return { starred: false, categories: [], note: "", updatedAt: "" };
    return {
      starred: Boolean(it.starred),
      categories: Array.isArray(it.categories) ? it.categories.map(normCat).filter(Boolean) : [],
      note: typeof it.note === "string" ? it.note : "",
      updatedAt: it.updatedAt || ""
    };
  }

  function setItem(store, item) {
    var cleanNote = (item.note || "").trim();
    var cleanCats = (item.categories || []).map(normCat).filter(Boolean);
    if (!item.starred && !cleanNote && cleanCats.length === 0) {
      delete store.items[SLUG];
    } else {
      store.items[SLUG] = {
        starred: Boolean(item.starred),
        categories: cleanCats,
        note: item.note || "",
        updatedAt: new Date().toISOString()
      };
    }
    saveStore(store);
  }

  var toggleBtn = document.getElementById("bi-bm-open-btn");
  var panel = document.getElementById("bi-bm-panel");
  var starBtn = document.getElementById("bi-bm-star-toggle");
  var closeBtn = document.getElementById("bi-bm-close");
  var chipsWrap = document.getElementById("bi-bm-chips");
  var catInput = document.getElementById("bi-bm-cat-input");
  var catDatalist = document.getElementById("bi-bm-cat-datalist");
  var addCatBtn = document.getElementById("bi-bm-add-cat");
  var noteArea = document.getElementById("bi-bm-note");
  var statusEl = document.getElementById("bi-bm-status");
  if (!toggleBtn || !panel) return;

  var statusTimer = null;
  function flashStatus(msg) {
    if (!statusEl) return;
    statusEl.textContent = msg;
    clearTimeout(statusTimer);
    statusTimer = setTimeout(function () {
      statusEl.textContent = "本地自动保存";
    }, 1800);
  }

  function render() {
    var store = loadStore();
    var item = getItem(store);

    toggleBtn.classList.toggle("is-starred", item.starred);
    toggleBtn.classList.toggle("has-note", Boolean((item.note || "").trim()));
    var iconSpan = toggleBtn.querySelector(".bi-bm-star-icon");
    var textSpan = toggleBtn.querySelector(".bi-reader-bar__bm-text");
    if (iconSpan) iconSpan.textContent = item.starred ? "★" : "☆";
    if (textSpan) textSpan.textContent = item.starred ? "已收藏" : "收藏";

    if (starBtn) {
      starBtn.classList.toggle("is-starred", item.starred);
      starBtn.textContent = item.starred ? "★ 已收藏" : "☆ 收藏本页";
    }

    if (chipsWrap) {
      chipsWrap.innerHTML = "";
      var allCats = store.categories || [];
      if (allCats.length === 0) {
        var empty = document.createElement("span");
        empty.className = "bi-bm-empty-cats";
        empty.textContent = "暂无分类，可在下方输入如 PL/类型论 或 工具/Agda";
        chipsWrap.appendChild(empty);
      } else {
        allCats.forEach(function (cat) {
          var selected = item.categories.some(function (c) { return c.toLowerCase() === cat.toLowerCase(); });
          var chip = document.createElement("button");
          chip.type = "button";
          chip.className = "bi-bm-chip" + (selected ? " is-selected" : "");
          chip.textContent = (selected ? "✓ " : "+ ") + cat;
          chip.addEventListener("click", function () {
            var s = loadStore();
            var cur = getItem(s);
            var idx = cur.categories.findIndex(function (c) { return c.toLowerCase() === cat.toLowerCase(); });
            if (idx >= 0) {
              cur.categories.splice(idx, 1);
            } else {
              cur.categories.push(cat);
              cur.starred = true;
            }
            setItem(s, cur);
            flashStatus("分类已保存");
            render();
          });
          chipsWrap.appendChild(chip);
        });
      }
    }

    if (catDatalist) {
      catDatalist.innerHTML = "";
      (store.categories || []).forEach(function (cat) {
        var opt = document.createElement("option");
        opt.value = cat;
        catDatalist.appendChild(opt);
      });
    }

    if (noteArea && document.activeElement !== noteArea) {
      noteArea.value = item.note || "";
    }
  }

  function addCategoryFromInput() {
    if (!catInput) return;
    var val = normCat(catInput.value);
    if (!val) return;
    var s = loadStore();
    var cur = getItem(s);
    if (!s.categories.some(function (c) { return c.toLowerCase() === val.toLowerCase(); })) {
      s.categories.push(val);
    }
    if (!cur.categories.some(function (c) { return c.toLowerCase() === val.toLowerCase(); })) {
      cur.categories.push(val);
    }
    cur.starred = true;
    setItem(s, cur);
    catInput.value = "";
    flashStatus("已添加分类 " + val);
    render();
  }

  toggleBtn.addEventListener("click", function () {
    var open = panel.classList.toggle("is-open");
    toggleBtn.setAttribute("aria-expanded", String(open));
    if (open) render();
  });

  if (closeBtn) {
    closeBtn.addEventListener("click", function () {
      panel.classList.remove("is-open");
      toggleBtn.setAttribute("aria-expanded", "false");
    });
  }

  if (starBtn) {
    starBtn.addEventListener("click", function () {
      var s = loadStore();
      var cur = getItem(s);
      cur.starred = !cur.starred;
      setItem(s, cur);
      flashStatus(cur.starred ? "已加入收藏" : "已取消收藏");
      render();
    });
  }

  if (addCatBtn) addCatBtn.addEventListener("click", addCategoryFromInput);
  if (catInput) {
    catInput.addEventListener("keydown", function (e) {
      if (e.key === "Enter") {
        e.preventDefault();
        addCategoryFromInput();
      }
    });
  }

  var noteTimer = null;
  function flushNoteSave() {
    if (!noteArea) return;
    clearTimeout(noteTimer);
    var s = loadStore();
    var cur = getItem(s);
    if (cur.note === noteArea.value) return;
    cur.note = noteArea.value;
    if (cur.note.trim() && !cur.starred) {
      cur.starred = true;
    }
    setItem(s, cur);
    flashStatus("备注已保存");
    render();
  }
  if (noteArea) {
    noteArea.addEventListener("input", function () {
      clearTimeout(noteTimer);
      noteTimer = setTimeout(flushNoteSave, 220);
    });
    noteArea.addEventListener("blur", flushNoteSave);
  }

  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape" && panel.classList.contains("is-open")) {
      flushNoteSave();
      panel.classList.remove("is-open");
      toggleBtn.setAttribute("aria-expanded", "false");
    }
  });

  document.addEventListener("click", function (e) {
    if (!panel.classList.contains("is-open")) return;
    if (panel.contains(e.target) || toggleBtn.contains(e.target)) return;
    flushNoteSave();
    panel.classList.remove("is-open");
    toggleBtn.setAttribute("aria-expanded", "false");
  });

  window.addEventListener("storage", function (e) {
    if (e.key === STORAGE_KEY) render();
  });

  render();
})();
""".strip()


def inject_page_enhancements(
    page_html: str,
    slug: str,
    title_display: str,
    back_href: str = "../../index.html",
) -> str:
    """
    Enhance each built bilingual page with:
      1) '← 书库' link at the start of .bi-reader-bar
      2) '☆ 收藏' toggle button inside .bi-reader-bar
      3) CSS-isolated floating bookmark/hierarchical-category/note panel
    """
    out = page_html

    # 1. Inject '← 书库' button at the beginning of .bi-reader-bar
    if "bi-reader-bar__home" not in out:
        home_snippet = (
            f'<a class="bi-reader-bar__link bi-reader-bar__home" href="{html.escape(back_href)}" '
            f'title="返回双语书库">←<span class="bi-reader-bar__home-text"> 书库</span></a>'
            '<span class="bi-reader-bar__sep" aria-hidden="true"></span>'
        )
        out, _ = re.subn(
            r'(<div\s+[^>]*class="[^"]*\bbi-reader-bar\b[^"]*"[^>]*>)',
            r"\1" + home_snippet,
            out,
            count=1,
        )

    # 2. Inject '☆ 收藏' button right after #bi-underline-toggle (attribute-order independent)
    if 'id="bi-bm-open-btn"' not in out:
        bm_btn_snippet = (
            '<span class="bi-reader-bar__sep" aria-hidden="true"></span>'
            '<button type="button" id="bi-bm-open-btn" class="bi-reader-bar__bm-btn" '
            'aria-expanded="false" aria-controls="bi-bm-panel" title="收藏、分类与备注">'
            '<span class="bi-bm-star-icon">☆</span>'
            '<span class="bi-reader-bar__bm-text">收藏</span>'
            '<span class="bi-reader-bar__bm-dot" aria-hidden="true"></span>'
            "</button>"
        )
        out, n_bm = re.subn(
            r'(<button\b[^>]*\bid="bi-underline-toggle"[^>]*>.*?</button>)',
            r"\1" + bm_btn_snippet,
            out,
            count=1,
            flags=re.S,
        )
        if n_bm == 0:
            out, n_bm = re.subn(
                r'(<a\b[^>]*\bclass="bi-reader-bar__link"[^>]*>)',
                bm_btn_snippet + '<span class="bi-reader-bar__sep" aria-hidden="true"></span>' + r"\1",
                out,
                count=1,
            )
        if n_bm == 0:
            print(f"[build_site] WARNING: could not inject bookmark button into {slug}", file=sys.stderr)

    # 3. Inject CSS into <head>
    if 'id="bi-bookmark-style"' not in out:
        style_tag = f'<style id="bi-bookmark-style">\n{PAGE_BOOKMARK_CSS}\n</style>'
        if "</head>" in out:
            out = out.replace("</head>", style_tag + "\n</head>", 1)
        else:
            out = style_tag + "\n" + out

    # 4. Inject panel markup + JS right before </body>
    if 'id="bi-bm-panel"' not in out:
        esc_title = html.escape(title_display)
        esc_back = html.escape(back_href)
        panel_html = f"""
<div id="bi-bm-panel" class="bi-bm-panel" role="dialog" aria-label="收藏、分类与备注">
  <div class="bi-bm-panel__head">
    <span class="bi-bm-panel__title" title="{esc_title}">{esc_title}</span>
    <div class="bi-bm-panel__head-actions">
      <button type="button" id="bi-bm-star-toggle" class="bi-bm-star-toggle">☆ 收藏本页</button>
      <button type="button" id="bi-bm-close" class="bi-bm-close" aria-label="关闭">×</button>
    </div>
  </div>
  <div class="bi-bm-panel__body">
    <div>
      <div class="bi-bm-section__label">
        <span>层级分类（多选）</span>
        <span class="bi-bm-section__hint">用 / 分层，如 PL/类型论</span>
      </div>
      <div id="bi-bm-chips" class="bi-bm-chips"></div>
      <div class="bi-bm-add-row">
        <input id="bi-bm-cat-input" class="bi-bm-input" type="text" list="bi-bm-cat-datalist" placeholder="新增分类路径，如 PL/类型论" />
        <datalist id="bi-bm-cat-datalist"></datalist>
        <button type="button" id="bi-bm-add-cat" class="bi-bm-add-btn">添加</button>
      </div>
    </div>
    <div>
      <div class="bi-bm-section__label">
        <span>个人备注</span>
        <span class="bi-bm-section__hint">自动保存</span>
      </div>
      <textarea id="bi-bm-note" class="bi-bm-textarea" placeholder="记录阅读心得、关键结论或待查问题…"></textarea>
    </div>
  </div>
  <div class="bi-bm-panel__foot">
    <span id="bi-bm-status" class="bi-bm-status">本地自动保存</span>
    <a class="bi-bm-manage-link" href="{esc_back}">前往书库管理 →</a>
  </div>
</div>
"""
        js_code = (
            PAGE_BOOKMARK_JS.replace("__STORAGE_KEY__", STORAGE_KEY)
            .replace("__SLUG__", slug.replace("\\", "\\\\").replace('"', '\\"'))
        )
        bundle = f'{panel_html}\n<script id="bi-bm-script">\n{js_code}\n</script>'
        if "</body>" in out:
            out = out.replace("</body>", bundle + "\n</body>", 1)
        else:
            out = out + "\n" + bundle

    return out


# ==========================================================================
# Library Homepage Styles & Interactive Script (Tree Sidebar + Notes + Backup)
# ==========================================================================

INDEX_CSS = r"""
:root {
  --bg: #f4f5f7;
  --surface: #ffffff;
  --surface-muted: #eef0f3;
  --border: #dcdfe4;
  --text: #1f242d;
  --text-muted: #5c6573;
  --accent: #0092ca;
  --accent-hover: #0072a0;
  --accent-btn: #0092ca;
  --accent-btn-hover: #0072a0;
  --accent-soft: rgba(0, 146, 202, 0.11);
  --gold: #d97706;
  --gold-soft: rgba(245, 158, 11, 0.14);
  --red-line: #ee1f11;
  --note-bg: #fffbeb;
  --note-border: #f59e0b;
  --shadow: 0 2px 10px rgba(17, 24, 39, 0.05);
  --shadow-hover: 0 8px 24px rgba(17, 24, 39, 0.10);
}
html.dark {
  --bg: #111419;
  --surface: #191e26;
  --surface-muted: #232a35;
  --border: #2c3543;
  --text: #e9edf3;
  --text-muted: #9aa5b5;
  --accent: #38bdf8;
  --accent-hover: #7dd3fc;
  --accent-btn: #0284c7;
  --accent-btn-hover: #0369a1;
  --accent-soft: rgba(56, 189, 248, 0.15);
  --gold: #fbbf24;
  --gold-soft: rgba(251, 191, 36, 0.15);
  --red-line: #f25144;
  --note-bg: rgba(245, 158, 11, 0.10);
  --note-border: #d97706;
  --shadow: 0 2px 10px rgba(0, 0, 0, 0.25);
  --shadow-hover: 0 10px 28px rgba(0, 0, 0, 0.40);
}
* { box-sizing: border-box; }
body {
  margin: 0;
  min-height: 100vh;
  background: var(--bg);
  color: var(--text);
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue",
    "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", "Noto Sans CJK SC", sans-serif;
  line-height: 1.6;
  -webkit-font-smoothing: antialiased;
}
.topbar {
  position: sticky;
  top: 0;
  z-index: 30;
  background: color-mix(in srgb, var(--surface) 90%, transparent);
  backdrop-filter: blur(10px);
  -webkit-backdrop-filter: blur(10px);
  border-bottom: 1px solid var(--border);
}
.topbar-inner {
  max-width: 1280px;
  margin: 0 auto;
  padding: 12px 20px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
.brand-wrap {
  display: flex;
  align-items: center;
  gap: 10px;
}
.mobile-sidebar-btn {
  display: none;
  font-size: 13px;
  font-weight: 600;
  color: var(--text);
  background: var(--surface-muted);
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 6px 10px;
  cursor: pointer;
}
.brand {
  display: flex;
  align-items: center;
  gap: 10px;
  text-decoration: none;
  color: var(--text);
}
.brand-mark {
  width: 32px;
  height: 32px;
  border-radius: 8px;
  background: var(--accent-btn);
  color: #fff;
  display: grid;
  place-items: center;
  font-weight: 800;
  font-size: 14px;
}
.brand-title {
  font-size: 16.5px;
  font-weight: 700;
  letter-spacing: -0.2px;
}
.brand-sub {
  font-size: 11.5px;
  color: var(--text-muted);
  display: block;
  line-height: 1.2;
}
.topbar-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.header-btn, .header-link {
  font-size: 12.5px;
  font-weight: 600;
  color: var(--text-muted);
  background: var(--surface-muted);
  border: 1px solid var(--border);
  border-radius: 999px;
  padding: 5px 11px;
  text-decoration: none;
  cursor: pointer;
  transition: all 0.15s ease;
  white-space: nowrap;
}
.header-btn:hover, .header-link:hover {
  color: var(--accent);
  border-color: var(--accent);
}

/* Main 2-column Shell */
.layout {
  max-width: 1280px;
  margin: 0 auto;
  padding: 24px 20px 64px;
  display: grid;
  grid-template-columns: 268px minmax(0, 1fr);
  gap: 24px;
  align-items: start;
}

/* Sidebar */
.sidebar {
  position: sticky;
  top: 74px;
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 14px;
  padding: 14px;
  box-shadow: var(--shadow);
  max-height: calc(100vh - 94px);
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.sidebar-backdrop {
  display: none;
}
.sb-section-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 12px;
  font-weight: 700;
  color: var(--text-muted);
  text-transform: uppercase;
  letter-spacing: 0.4px;
  margin-bottom: 6px;
  padding: 0 4px;
}
.sb-mini-btn {
  font-size: 11.5px;
  font-weight: 600;
  color: var(--accent);
  background: var(--accent-soft);
  border: 0;
  border-radius: 6px;
  padding: 2px 8px;
  cursor: pointer;
}
.sb-mini-btn:hover { opacity: 0.85; }
.sb-nav {
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.sb-item {
  width: 100%;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 7px 10px;
  border: 0;
  border-radius: 8px;
  background: transparent;
  color: var(--text);
  font-size: 13.5px;
  font-weight: 500;
  cursor: pointer;
  text-align: left;
  transition: background 0.12s ease, color 0.12s ease;
}
.sb-item:hover { background: var(--surface-muted); }
.sb-item.active {
  background: var(--accent-soft);
  color: var(--accent);
  font-weight: 700;
}
.sb-count {
  font-size: 11.5px;
  color: var(--text-muted);
  background: var(--surface-muted);
  padding: 1px 7px;
  border-radius: 999px;
  font-variant-numeric: tabular-nums;
}
.sb-item.active .sb-count {
  background: var(--accent-btn);
  color: #fff;
}

/* Inline new-category form inside sidebar */
.sb-new-cat {
  display: none;
  gap: 6px;
  margin-bottom: 8px;
}
.sb-new-cat.is-open { display: flex; }
.sb-new-cat input {
  flex: 1;
  min-width: 0;
  padding: 5px 8px;
  font-size: 12.5px;
  border-radius: 7px;
  border: 1px solid var(--border);
  background: var(--bg);
  color: var(--text);
  outline: none;
}
.sb-new-cat input:focus { border-color: var(--accent); }
.sb-new-cat button {
  padding: 5px 10px;
  border: 0;
  border-radius: 7px;
  background: var(--accent-btn);
  color: #fff;
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
}

/* Collapsible Hierarchical Category Tree */
.tree-root, .tree-children {
  list-style: none;
  margin: 0;
  padding: 0;
}
.tree-children {
  padding-left: 15px;
  margin-left: 8px;
  border-left: 1px dashed var(--border);
}
.tree-children.is-collapsed { display: none; }
.tree-row {
  display: flex;
  align-items: center;
  gap: 3px;
  border-radius: 7px;
  padding: 3px 4px;
  transition: background 0.12s ease;
}
.tree-row:hover { background: var(--surface-muted); }
.tree-row.active {
  background: var(--accent-soft);
  color: var(--accent);
}
.tree-caret {
  width: 18px;
  height: 22px;
  border: 0;
  background: transparent;
  color: var(--text-muted);
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 11px;
  flex-shrink: 0;
  padding: 0;
}
.tree-caret.is-leaf { visibility: hidden; }
.tree-label-btn {
  flex: 1;
  min-width: 0;
  border: 0;
  background: transparent;
  color: inherit;
  font-size: 13px;
  font-weight: 500;
  text-align: left;
  cursor: pointer;
  padding: 2px 3px;
  display: flex;
  align-items: center;
  gap: 5px;
  overflow: hidden;
}
.tree-row.active .tree-label-btn { font-weight: 700; }
.tree-name {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.tree-actions {
  display: none;
  align-items: center;
  gap: 2px;
  flex-shrink: 0;
}
.tree-row:hover .tree-actions { display: inline-flex; }
.tree-act-btn {
  border: 0;
  background: transparent;
  color: var(--text-muted);
  font-size: 11.5px;
  width: 20px;
  height: 20px;
  border-radius: 4px;
  cursor: pointer;
  padding: 0;
}
.tree-act-btn:hover { background: var(--border); color: var(--text); }
.tree-empty {
  font-size: 12.5px;
  color: var(--text-muted);
  padding: 8px 6px;
  line-height: 1.5;
}

.sb-backup {
  border-top: 1px solid var(--border);
  padding-top: 12px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.sb-backup-row {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px;
}
.sb-backup-btn {
  font-size: 12px;
  font-weight: 600;
  padding: 6px 8px;
  border-radius: 8px;
  border: 1px solid var(--border);
  background: var(--surface-muted);
  color: var(--text);
  cursor: pointer;
  text-align: center;
}
.sb-backup-btn:hover { border-color: var(--accent); color: var(--accent); }
.sb-backup-hint {
  font-size: 11px;
  color: var(--text-muted);
  line-height: 1.45;
}

/* Main Content Area */
.main-col { min-width: 0; }
.hero {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  justify-content: space-between;
  gap: 14px;
  margin-bottom: 18px;
}
.hero h1 {
  margin: 0 0 4px;
  font-size: 24px;
  line-height: 1.25;
}
.hero p {
  margin: 0;
  color: var(--text-muted);
  font-size: 13.5px;
}
.hero-stats {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}
.stat-pill {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 6px 12px;
  font-size: 12.5px;
  color: var(--text-muted);
}
.stat-pill strong {
  color: var(--text);
  font-size: 14px;
  margin-right: 3px;
}

.controls {
  display: flex;
  flex-direction: column;
  gap: 10px;
  margin-bottom: 18px;
}
.search-box {
  width: 100%;
  padding: 10px 14px;
  font-size: 14px;
  color: var(--text);
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 10px;
  outline: none;
}
.search-box:focus {
  border-color: var(--accent);
  box-shadow: 0 0 0 3px var(--accent-soft);
}
.active-bar {
  display: none;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  font-size: 12.5px;
}
.active-bar.is-visible { display: flex; }
.active-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 4px 10px;
  border-radius: 999px;
  background: var(--accent-soft);
  color: var(--accent);
  font-weight: 600;
}
.active-chip button {
  border: 0;
  background: transparent;
  color: inherit;
  font-weight: 700;
  cursor: pointer;
  padding: 0 2px;
}
.filters {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.filter-btn {
  font-size: 12px;
  font-weight: 600;
  padding: 4px 11px;
  border-radius: 999px;
  border: 1px solid var(--border);
  background: var(--surface);
  color: var(--text-muted);
  cursor: pointer;
}
.filter-btn:hover { border-color: var(--accent); color: var(--accent); }
.filter-btn.active {
  background: var(--accent-btn);
  border-color: var(--accent);
  color: #fff;
}

/* Cards */
.grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(360px, 1fr));
  gap: 16px;
}
.card {
  display: flex;
  flex-direction: column;
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 14px;
  padding: 16px 18px;
  box-shadow: var(--shadow);
  transition: transform 0.16s ease, box-shadow 0.16s ease, border-color 0.16s ease;
}
.card:hover {
  transform: translateY(-2px);
  box-shadow: var(--shadow-hover);
  border-color: color-mix(in srgb, var(--accent) 45%, var(--border));
}
.card.is-starred {
  border-color: color-mix(in srgb, var(--gold) 45%, var(--border));
}
.card-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 8px;
  font-size: 12px;
}
.card-top-left {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}
.source-badge {
  background: var(--surface-muted);
  color: var(--text-muted);
  padding: 2px 9px;
  border-radius: 999px;
  font-weight: 600;
  max-width: 190px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.card-date { color: var(--text-muted); font-variant-numeric: tabular-nums; white-space: nowrap; }
.card-star-btn {
  border: 1px solid var(--border);
  background: var(--surface-muted);
  color: var(--text-muted);
  border-radius: 999px;
  padding: 2px 9px;
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  gap: 3px;
  flex-shrink: 0;
  transition: all 0.14s ease;
}
.card-star-btn:hover { border-color: var(--gold); color: var(--gold); }
.card-star-btn.is-starred {
  border-color: var(--gold);
  background: var(--gold-soft);
  color: var(--gold);
}

.card-main-link {
  text-decoration: none;
  color: inherit;
  display: block;
  margin-bottom: 8px;
}
.card-en {
  margin: 0 0 5px;
  font-size: 16.5px;
  font-weight: 700;
  line-height: 1.35;
  color: var(--text);
}
.card-main-link:hover .card-en { color: var(--accent); }
.card-zh {
  font-size: 14px;
  font-weight: 600;
  line-height: 1.55;
  color: var(--text);
}
.red-underline {
  border-bottom: 1.5px solid var(--red-line);
  padding-bottom: 2px;
  -webkit-box-decoration-break: clone;
  box-decoration-break: clone;
}
.card-summary {
  margin: 2px 0 10px;
  font-size: 13px;
  color: var(--text-muted);
  line-height: 1.58;
  display: -webkit-box;
  -webkit-line-clamp: 3;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

/* Bookmark Categories & Personal Note on Card */
.card-bm-cats {
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
  margin-bottom: 8px;
}
.card-bm-cats:empty { display: none; }
.bm-cat-pill {
  border: 1px solid color-mix(in srgb, var(--accent) 32%, transparent);
  background: var(--accent-soft);
  color: var(--accent);
  font-size: 11.5px;
  font-weight: 600;
  padding: 2px 8px;
  border-radius: 6px;
  cursor: pointer;
}
.bm-cat-pill:hover { opacity: 0.82; }
.card-note-box {
  display: none;
  margin: 0 0 10px;
  padding: 7px 10px;
  border-left: 3px solid var(--note-border);
  border-radius: 0 8px 8px 0;
  background: var(--note-bg);
  font-size: 12.5px;
  color: var(--text);
  line-height: 1.5;
  cursor: pointer;
  white-space: pre-wrap;
  word-break: break-word;
}
.card-note-box.has-note { display: block; }
.card-note-box:hover { filter: brightness(0.98); }

.card-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
  margin-top: auto;
  margin-bottom: 12px;
}
.tag-chip {
  font-size: 11px;
  padding: 2px 7px;
  border-radius: 5px;
  background: var(--surface-muted);
  color: var(--text-muted);
}
.card-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding-top: 10px;
  border-top: 1px solid var(--border);
  font-size: 12px;
}
.card-stats { color: var(--text-muted); }
.card-actions {
  display: flex;
  align-items: center;
  gap: 10px;
  white-space: nowrap;
}
.card-edit-btn {
  border: 0;
  background: transparent;
  color: var(--text-muted);
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
  padding: 2px 4px;
}
.card-edit-btn:hover { color: var(--accent); }
.card-ext {
  color: var(--text-muted);
  text-decoration: none;
  font-weight: 500;
}
.card-ext:hover { color: var(--accent); text-decoration: underline; }
.card-open {
  color: var(--accent);
  text-decoration: none;
  font-weight: 700;
}
.card-open:hover { color: var(--accent-hover); text-decoration: underline; }

.empty-state {
  text-align: center;
  padding: 44px 20px;
  color: var(--text-muted);
  background: var(--surface);
  border: 1px dashed var(--border);
  border-radius: 14px;
  font-size: 14px;
}

/* Modal (Bookmark / Category / Note Editor & Import Dialog) */
.modal-overlay {
  position: fixed;
  inset: 0;
  z-index: 60;
  background: rgba(15, 23, 42, 0.52);
  display: none;
  align-items: center;
  justify-content: center;
  padding: 16px;
}
.modal-overlay.is-open { display: flex; }
.modal {
  width: 100%;
  max-width: 500px;
  max-height: calc(100vh - 32px);
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 16px;
  box-shadow: 0 20px 50px rgba(0, 0, 0, 0.30);
  display: flex;
  flex-direction: column;
  overflow: hidden;
}
.modal-head {
  padding: 14px 18px;
  border-bottom: 1px solid var(--border);
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}
.modal-title {
  margin: 0;
  font-size: 15px;
  font-weight: 700;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.modal-close {
  border: 0;
  background: transparent;
  color: var(--text-muted);
  font-size: 20px;
  cursor: pointer;
  padding: 2px 6px;
  border-radius: 6px;
}
.modal-close:hover { background: var(--surface-muted); color: var(--text); }
.modal-body {
  padding: 16px 18px;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 14px;
}
.modal-field-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 12.5px;
  font-weight: 700;
  color: var(--text-muted);
  margin-bottom: 6px;
}
.modal-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-bottom: 8px;
}
.modal-chip {
  border: 1px solid var(--border);
  background: var(--surface-muted);
  color: var(--text);
  font-size: 12.5px;
  padding: 4px 10px;
  border-radius: 999px;
  cursor: pointer;
}
.modal-chip.is-selected {
  background: var(--accent-btn);
  border-color: var(--accent);
  color: #fff;
}
.modal-input-row {
  display: flex;
  gap: 8px;
}
.modal-input, .modal-textarea {
  width: 100%;
  padding: 8px 11px;
  border: 1px solid var(--border);
  border-radius: 9px;
  background: var(--bg);
  color: var(--text);
  font-size: 13.5px;
  font-family: inherit;
  outline: none;
}
.modal-input:focus, .modal-textarea:focus {
  border-color: var(--accent);
  box-shadow: 0 0 0 2px var(--accent-soft);
}
.modal-textarea {
  min-height: 115px;
  resize: vertical;
  line-height: 1.6;
}
.modal-foot {
  padding: 12px 18px;
  border-top: 1px solid var(--border);
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}
.btn-primary {
  border: 0;
  background: var(--accent-btn);
  color: #fff;
  font-size: 13px;
  font-weight: 600;
  padding: 7px 16px;
  border-radius: 8px;
  cursor: pointer;
}
.btn-primary:hover { background: var(--accent-btn-hover); }
.btn-secondary {
  border: 1px solid var(--border);
  background: var(--surface-muted);
  color: var(--text);
  font-size: 13px;
  font-weight: 600;
  padding: 7px 14px;
  border-radius: 8px;
  cursor: pointer;
}
.btn-danger {
  border: 1px solid rgba(239, 68, 68, 0.35);
  background: rgba(239, 68, 68, 0.10);
  color: #dc2626;
  font-size: 13px;
  font-weight: 600;
  padding: 7px 14px;
  border-radius: 8px;
  cursor: pointer;
}
html.dark .btn-danger { color: #f87171; }
.btn-danger:hover { background: rgba(239, 68, 68, 0.18); }
.import-summary {
  padding: 10px 12px;
  border-radius: 9px;
  background: var(--surface-muted);
  border: 1px solid var(--border);
  font-size: 13px;
  line-height: 1.6;
}
.btn-star {
  border: 1px solid var(--border);
  background: var(--surface-muted);
  color: var(--text);
  font-size: 13px;
  font-weight: 600;
  padding: 6px 12px;
  border-radius: 999px;
  cursor: pointer;
}
.btn-star.is-starred {
  border-color: var(--gold);
  background: var(--gold-soft);
  color: var(--gold);
}

/* Toast */
.toast {
  position: fixed;
  left: 50%;
  bottom: 22px;
  transform: translateX(-50%) translateY(20px);
  opacity: 0;
  pointer-events: none;
  z-index: 90;
  background: #1f242d;
  color: #fff;
  padding: 9px 16px;
  border-radius: 999px;
  font-size: 13px;
  font-weight: 600;
  box-shadow: 0 8px 24px rgba(0, 0, 0, 0.25);
  transition: all 0.2s ease;
}
.toast.is-show {
  opacity: 1;
  transform: translateX(-50%) translateY(0);
}

/* Responsive mobile drawer for sidebar */
@media (hover: none), (max-width: 880px) {
  .tree-actions { display: inline-flex; }
}
@media (max-width: 880px) {
  .layout {
    grid-template-columns: 1fr;
    padding-top: 16px;
  }
  .mobile-sidebar-btn { display: inline-flex; align-items: center; gap: 4px; }
  .brand-sub { display: none; }
  .sidebar {
    position: fixed;
    top: 0;
    left: 0;
    bottom: 0;
    width: 290px;
    max-width: 85vw;
    max-height: 100vh;
    border-radius: 0;
    z-index: 55;
    transform: translateX(-105%);
    transition: transform 0.22s ease;
  }
  .sidebar.is-open { transform: translateX(0); }
  .sidebar-backdrop.is-open {
    display: block;
    position: fixed;
    inset: 0;
    background: rgba(15, 23, 42, 0.45);
    z-index: 50;
  }
}
@media (max-width: 520px) {
  .grid { grid-template-columns: 1fr; }
  .hero h1 { font-size: 21px; }
}
""".strip()

INDEX_JS = r"""
(function () {
  var STORAGE_KEY = "__STORAGE_KEY__";
  var COLLAPSE_KEY = "web-translate-tree-collapsed-v1";
  var PAGES = window.__PAGES__ || [];

  // Theme init
  var root = document.documentElement;
  var savedTheme = localStorage.getItem("web-translate-theme");
  if (savedTheme === "dark" || (!savedTheme && window.matchMedia("(prefers-color-scheme: dark)").matches)) {
    root.classList.add("dark");
  }
  var themeBtn = document.getElementById("theme-toggle");
  if (themeBtn) {
    themeBtn.addEventListener("click", function () {
      var isDark = root.classList.toggle("dark");
      localStorage.setItem("web-translate-theme", isDark ? "dark" : "light");
    });
  }

  function normCat(raw) {
    return String(raw || "")
      .split("/")
      .map(function (s) { return s.trim(); })
      .filter(Boolean)
      .join("/");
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
            items: parsed.items && typeof parsed.items === "object" ? parsed.items : {}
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
      if (n && !seen[n.toLowerCase()]) { seen[n.toLowerCase()] = true; cats.push(n); }
    });
    Object.keys(store.items || {}).forEach(function (slug) {
      var it = store.items[slug];
      if (!it) return;
      (it.categories || []).forEach(function (c) {
        var n = normCat(c);
        if (n && !seen[n.toLowerCase()]) { seen[n.toLowerCase()] = true; cats.push(n); }
      });
    });
    cats.sort(function (a, b) { return a.localeCompare(b, "zh-CN"); });
    store.categories = cats;
    localStorage.setItem(STORAGE_KEY, JSON.stringify(store));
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
    try { return JSON.parse(localStorage.getItem(COLLAPSE_KEY) || "{}"); }
    catch (e) { return {}; }
  }
  function saveCollapsed(map) {
    try { localStorage.setItem(COLLAPSE_KEY, JSON.stringify(map)); } catch (e) {}
  }

  var toastEl = document.getElementById("toast");
  var toastTimer = null;
  function showToast(msg) {
    if (!toastEl) return;
    toastEl.textContent = msg;
    toastEl.classList.add("is-show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { toastEl.classList.remove("is-show"); }, 2200);
  }

  // Filter state
  var state = {
    view: "all",       // all | starred | noted | uncategorized
    category: "",      // hierarchical prefix e.g. "PL" or "PL/类型论"
    tag: "",           // article meta.json tag
    query: ""
  };

  function catMatchesPrefix(cat, prefix) {
    var c = cat.toLowerCase();
    var p = prefix.toLowerCase();
    return c === p || c.indexOf(p + "/") === 0;
  }

  function buildCategoryTree(store) {
    var rootNode = { name: "", fullPath: "", children: {}, directSlugs: {}, totalSlugs: {} };

    function ensurePath(pathStr) {
      var parts = normCat(pathStr).split("/").filter(Boolean);
      var cur = rootNode;
      var acc = [];
      parts.forEach(function (part) {
        acc.push(part);
        var key = part.toLowerCase();
        if (!cur.children[key]) {
          cur.children[key] = {
            name: part,
            fullPath: acc.join("/"),
            children: {},
            directSlugs: {},
            totalSlugs: {}
          };
        }
        cur = cur.children[key];
      });
      return cur;
    }

    (store.categories || []).forEach(ensurePath);

    var validSlugs = {};
    PAGES.forEach(function (p) { validSlugs[p.slug] = true; });

    Object.keys(store.items || {}).forEach(function (slug) {
      if (!validSlugs[slug]) return;
      var it = getItem(store, slug);
      it.categories.forEach(function (cat) {
        var parts = cat.split("/").filter(Boolean);
        var cur = rootNode;
        var acc = [];
        parts.forEach(function (part, idx) {
          acc.push(part);
          var key = part.toLowerCase();
          if (!cur.children[key]) {
            cur.children[key] = {
              name: part,
              fullPath: acc.join("/"),
              children: {},
              directSlugs: {},
              totalSlugs: {}
            };
          }
          cur = cur.children[key];
          cur.totalSlugs[slug] = true;
          if (idx === parts.length - 1) cur.directSlugs[slug] = true;
        });
      });
    });

    return rootNode;
  }

  function renameCategoryPrefix(oldPrefix, newPrefix) {
    var cleanNew = normCat(newPrefix);
    if (!cleanNew || cleanNew.toLowerCase() === oldPrefix.toLowerCase()) return;
    var store = loadStore();
    function rewrite(cat) {
      if (cat.toLowerCase() === oldPrefix.toLowerCase()) return cleanNew;
      if (cat.toLowerCase().indexOf(oldPrefix.toLowerCase() + "/") === 0) {
        return cleanNew + cat.slice(oldPrefix.length);
      }
      return cat;
    }
    store.categories = store.categories.map(rewrite);
    Object.keys(store.items).forEach(function (slug) {
      var it = store.items[slug];
      if (it && Array.isArray(it.categories)) {
        var dedup = {};
        it.categories = it.categories.map(rewrite).filter(function (c) {
          var k = c.toLowerCase();
          if (dedup[k]) return false;
          dedup[k] = true;
          return true;
        });
      }
    });
    saveStore(store);
    if (state.category && catMatchesPrefix(state.category, oldPrefix)) {
      state.category = rewrite(state.category);
    }
    showToast("已重命名分类为 " + cleanNew);
    renderAll();
  }

  function deleteCategoryPrefix(prefix) {
    var store = loadStore();
    var affected = 0;
    Object.keys(store.items).forEach(function (slug) {
      var it = getItem(store, slug);
      if (it.categories.some(function (c) { return catMatchesPrefix(c, prefix); })) affected++;
    });
    if (affected > 0 && !window.confirm("有 " + affected + " 篇文章使用了分类「" + prefix + "」（含子分类），确定移除该分类吗？（文章收藏和备注不会丢失）")) {
      return;
    }
    store.categories = store.categories.filter(function (c) { return !catMatchesPrefix(c, prefix); });
    Object.keys(store.items).forEach(function (slug) {
      var it = store.items[slug];
      if (it && Array.isArray(it.categories)) {
        it.categories = it.categories.filter(function (c) { return !catMatchesPrefix(c, prefix); });
      }
    });
    saveStore(store);
    if (state.category && catMatchesPrefix(state.category, prefix)) state.category = "";
    showToast("已删除分类 " + prefix);
    renderAll();
  }

  function renderTree(store) {
    var container = document.getElementById("category-tree");
    if (!container) return;
    container.innerHTML = "";
    var tree = buildCategoryTree(store);
    var collapsed = loadCollapsed();
    var topKeys = Object.keys(tree.children);

    if (topKeys.length === 0) {
      var empty = document.createElement("div");
      empty.className = "tree-empty";
      empty.textContent = "还没有收藏分类。点击右上角「+ 新建」或打开任意文章添加，如 PL/类型论、工具/Agda。";
      container.appendChild(empty);
      return;
    }

    function buildUl(node, isRoot) {
      var ul = document.createElement("ul");
      ul.className = isRoot ? "tree-root" : "tree-children";
      var keys = Object.keys(node.children).sort(function (a, b) {
        return node.children[a].name.localeCompare(node.children[b].name, "zh-CN");
      });
      keys.forEach(function (k) {
        var child = node.children[k];
        var childKeys = Object.keys(child.children);
        var hasChildren = childKeys.length > 0;
        var isCollapsed = Boolean(collapsed[child.fullPath.toLowerCase()]);
        var count = Object.keys(child.totalSlugs).length;

        var li = document.createElement("li");
        var row = document.createElement("div");
        row.className = "tree-row" + (state.category.toLowerCase() === child.fullPath.toLowerCase() ? " active" : "");

        var caret = document.createElement("button");
        caret.type = "button";
        caret.className = "tree-caret" + (hasChildren ? "" : " is-leaf");
        caret.textContent = isCollapsed ? "▸" : "▾";
        caret.title = isCollapsed ? "展开子分类" : "折叠子分类";
        if (hasChildren) {
          caret.addEventListener("click", function (e) {
            e.stopPropagation();
            var map = loadCollapsed();
            var ck = child.fullPath.toLowerCase();
            map[ck] = !map[ck];
            saveCollapsed(map);
            renderTree(loadStore());
          });
        }

        var lbl = document.createElement("button");
        lbl.type = "button";
        lbl.className = "tree-label-btn";
        lbl.title = child.fullPath;
        var icon = document.createElement("span");
        icon.textContent = hasChildren ? "📁" : "🏷️";
        var nameSpan = document.createElement("span");
        nameSpan.className = "tree-name";
        nameSpan.textContent = child.name;
        lbl.appendChild(icon);
        lbl.appendChild(nameSpan);
        lbl.addEventListener("click", function () {
          state.category = (state.category.toLowerCase() === child.fullPath.toLowerCase()) ? "" : child.fullPath;
          if (state.category) state.view = "all";
          closeMobileSidebar();
          renderAll();
        });

        var actions = document.createElement("span");
        actions.className = "tree-actions";
        var renBtn = document.createElement("button");
        renBtn.type = "button";
        renBtn.className = "tree-act-btn";
        renBtn.textContent = "✎";
        renBtn.title = "重命名分类";
        renBtn.addEventListener("click", function (e) {
          e.stopPropagation();
          var next = window.prompt("重命名分类路径（会同步更新所有子分类与文章）：", child.fullPath);
          if (next !== null) renameCategoryPrefix(child.fullPath, next);
        });
        var delBtn = document.createElement("button");
        delBtn.type = "button";
        delBtn.className = "tree-act-btn";
        delBtn.textContent = "×";
        delBtn.title = "删除分类";
        delBtn.addEventListener("click", function (e) {
          e.stopPropagation();
          deleteCategoryPrefix(child.fullPath);
        });
        actions.appendChild(renBtn);
        actions.appendChild(delBtn);

        var badge = document.createElement("span");
        badge.className = "sb-count";
        badge.textContent = String(count);

        row.appendChild(caret);
        row.appendChild(lbl);
        row.appendChild(actions);
        row.appendChild(badge);
        li.appendChild(row);

        if (hasChildren) {
          var subUl = buildUl(child, false);
          if (isCollapsed) subUl.classList.add("is-collapsed");
          li.appendChild(subUl);
        }
        ul.appendChild(li);
      });
      return ul;
    }

    container.appendChild(buildUl(tree, true));
  }

  function renderCardsAndStats(store) {
    var starredCount = 0;
    var notedCount = 0;
    var uncatCount = 0;
    var visibleCount = 0;

    PAGES.forEach(function (p) {
      var it = getItem(store, p.slug);
      if (it.starred) starredCount++;
      if ((it.note || "").trim()) notedCount++;
      if (it.starred && it.categories.length === 0) uncatCount++;
    });

    // Update counts
    var setTxt = function (id, v) { var el = document.getElementById(id); if (el) el.textContent = String(v); };
    setTxt("cnt-all", PAGES.length);
    setTxt("cnt-starred", starredCount);
    setTxt("cnt-noted", notedCount);
    setTxt("cnt-uncat", uncatCount);
    setTxt("stat-starred", starredCount);
    setTxt("stat-noted", notedCount);

    // Highlight active quick view
    document.querySelectorAll(".sb-item[data-view]").forEach(function (btn) {
      btn.classList.toggle("active", !state.category && btn.getAttribute("data-view") === state.view);
    });

    // Update active filter breadcrumb bar
    var activeBar = document.getElementById("active-bar");
    if (activeBar) {
      activeBar.innerHTML = "";
      var hasChip = false;
      if (state.view !== "all") {
        var viewNames = { starred: "★ 我的收藏", noted: "📝 含备注", uncategorized: "未分类收藏" };
        activeBar.appendChild(makeActiveChip("视图：" + (viewNames[state.view] || state.view), function () {
          state.view = "all"; renderAll();
        }));
        hasChip = true;
      }
      if (state.category) {
        activeBar.appendChild(makeActiveChip("收藏分类：" + state.category, function () {
          state.category = ""; renderAll();
        }));
        hasChip = true;
      }
      if (state.tag) {
        activeBar.appendChild(makeActiveChip("文章标签：" + state.tag, function () {
          state.tag = ""; renderAll();
        }));
        hasChip = true;
      }
      activeBar.classList.toggle("is-visible", hasChip);
    }

    // Update cards
    var q = (state.query || "").trim().toLowerCase();
    document.querySelectorAll(".card[data-slug]").forEach(function (card) {
      var slug = card.getAttribute("data-slug");
      var it = getItem(store, slug);
      var metaTags = (card.getAttribute("data-tags") || "").split(",").filter(Boolean);
      var baseSearch = card.getAttribute("data-search") || "";

      // Decorate card state
      card.classList.toggle("is-starred", it.starred);
      var starBtn = card.querySelector(".card-star-btn");
      if (starBtn) {
        starBtn.classList.toggle("is-starred", it.starred);
        starBtn.textContent = it.starred ? "★ 已收藏" : "☆ 收藏";
      }

      var bmCatsEl = card.querySelector(".card-bm-cats");
      if (bmCatsEl) {
        bmCatsEl.innerHTML = "";
        it.categories.forEach(function (cat) {
          var pill = document.createElement("button");
          pill.type = "button";
          pill.className = "bm-cat-pill";
          pill.textContent = "📁 " + cat;
          pill.title = "筛选分类：" + cat;
          pill.addEventListener("click", function () {
            state.category = cat;
            state.view = "all";
            renderAll();
          });
          bmCatsEl.appendChild(pill);
        });
      }

      var noteEl = card.querySelector(".card-note-box");
      if (noteEl) {
        var noteTrim = (it.note || "").trim();
        noteEl.classList.toggle("has-note", Boolean(noteTrim));
        noteEl.textContent = noteTrim ? ("📝 " + noteTrim) : "";
      }

      // Filtering
      var matchView = true;
      if (state.view === "starred") matchView = it.starred;
      else if (state.view === "noted") matchView = Boolean((it.note || "").trim());
      else if (state.view === "uncategorized") matchView = it.starred && it.categories.length === 0;

      var matchCat = !state.category || it.categories.some(function (c) {
        return catMatchesPrefix(c, state.category);
      });
      var matchTag = !state.tag || metaTags.indexOf(state.tag) !== -1;

      var fullSearch = (baseSearch + " " + it.categories.join(" ") + " " + (it.note || "")).toLowerCase();
      var matchQ = !q || fullSearch.indexOf(q) !== -1;

      var show = matchView && matchCat && matchTag && matchQ;
      card.style.display = show ? "" : "none";
      if (show) visibleCount++;
    });

    // Update meta tag filter buttons
    document.querySelectorAll(".filter-btn[data-tag]").forEach(function (b) {
      b.classList.toggle("active", (b.getAttribute("data-tag") || "") === state.tag);
    });

    var noMatch = document.getElementById("no-match");
    if (noMatch) {
      noMatch.style.display = (visibleCount === 0 && PAGES.length > 0) ? "" : "none";
    }
  }

  function makeActiveChip(label, onClear) {
    var span = document.createElement("span");
    span.className = "active-chip";
    span.appendChild(document.createTextNode(label));
    var btn = document.createElement("button");
    btn.type = "button";
    btn.textContent = "×";
    btn.title = "清除筛选";
    btn.addEventListener("click", onClear);
    span.appendChild(btn);
    return span;
  }

  function renderAll() {
    var store = loadStore();
    renderTree(store);
    renderCardsAndStats(store);
  }

  // Wire card quick star & modal edit triggers
  document.querySelectorAll(".card[data-slug]").forEach(function (card) {
    var slug = card.getAttribute("data-slug");
    var starBtn = card.querySelector(".card-star-btn");
    if (starBtn) {
      starBtn.addEventListener("click", function () {
        var s = loadStore();
        var cur = getItem(s, slug);
        cur.starred = !cur.starred;
        setItem(s, slug, cur);
        showToast(cur.starred ? "★ 已收藏" : "已取消收藏");
        renderAll();
      });
    }
    var editBtn = card.querySelector(".card-edit-btn");
    if (editBtn) {
      editBtn.addEventListener("click", function () { openEditModal(slug); });
    }
    var noteBox = card.querySelector(".card-note-box");
    if (noteBox) {
      noteBox.addEventListener("click", function () { openEditModal(slug); });
    }
  });

  // Quick view sidebar buttons
  document.querySelectorAll(".sb-item[data-view]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      state.view = btn.getAttribute("data-view") || "all";
      state.category = "";
      closeMobileSidebar();
      renderAll();
    });
  });

  // Meta tag filter pills
  document.querySelectorAll(".filter-btn[data-tag]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      state.tag = btn.getAttribute("data-tag") || "";
      renderAll();
    });
  });

  // Search box
  var searchInput = document.getElementById("search-input");
  if (searchInput) {
    searchInput.addEventListener("input", function () {
      state.query = searchInput.value || "";
      renderAll();
    });
  }

  // Sidebar "+ 新建" category creator
  var newCatToggle = document.getElementById("sb-new-cat-toggle");
  var newCatForm = document.getElementById("sb-new-cat-form");
  var newCatInput = document.getElementById("sb-new-cat-input");
  if (newCatToggle && newCatForm && newCatInput) {
    newCatToggle.addEventListener("click", function () {
      var open = newCatForm.classList.toggle("is-open");
      if (open) newCatInput.focus();
    });
    newCatForm.addEventListener("submit", function (e) {
      e.preventDefault();
      var val = normCat(newCatInput.value);
      if (!val) return;
      var s = loadStore();
      s.categories.push(val);
      saveStore(s);
      newCatInput.value = "";
      newCatForm.classList.remove("is-open");
      showToast("已新建分类：" + val);
      renderAll();
    });
  }

  // Mobile sidebar drawer
  var sidebar = document.getElementById("sidebar");
  var backdrop = document.getElementById("sidebar-backdrop");
  var mobBtn = document.getElementById("mobile-sidebar-btn");
  function closeMobileSidebar() {
    if (sidebar) sidebar.classList.remove("is-open");
    if (backdrop) backdrop.classList.remove("is-open");
  }
  if (mobBtn) {
    mobBtn.addEventListener("click", function () {
      if (sidebar) sidebar.classList.toggle("is-open");
      if (backdrop) backdrop.classList.toggle("is-open");
    });
  }
  if (backdrop) backdrop.addEventListener("click", closeMobileSidebar);

  // Edit Modal (Star + Hierarchical Categories + Note)
  var modalOverlay = document.getElementById("edit-modal-overlay");
  var modalTitle = document.getElementById("edit-modal-title");
  var modalStarBtn = document.getElementById("edit-modal-star");
  var modalChips = document.getElementById("edit-modal-chips");
  var modalCatInput = document.getElementById("edit-modal-cat-input");
  var modalCatList = document.getElementById("edit-modal-cat-datalist");
  var modalAddCat = document.getElementById("edit-modal-add-cat");
  var modalNote = document.getElementById("edit-modal-note");
  var modalSave = document.getElementById("edit-modal-save");
  var modalCloseBtns = document.querySelectorAll("[data-close-modal]");

  var editingSlug = null;
  var draftItem = null;

  function renderModalDraft() {
    if (!draftItem) return;
    var store = loadStore();
    if (modalStarBtn) {
      modalStarBtn.classList.toggle("is-starred", draftItem.starred);
      modalStarBtn.textContent = draftItem.starred ? "★ 已收藏" : "☆ 收藏本篇";
    }
    var seen = {};
    var pool = [];
    store.categories.concat(draftItem.categories).forEach(function (c) {
      var n = normCat(c);
      if (n && !seen[n.toLowerCase()]) { seen[n.toLowerCase()] = true; pool.push(n); }
    });
    pool.sort(function (a, b) { return a.localeCompare(b, "zh-CN"); });

    if (modalChips) {
      modalChips.innerHTML = "";
      if (pool.length === 0) {
        var hint = document.createElement("span");
        hint.style.fontSize = "12px";
        hint.style.color = "var(--text-muted)";
        hint.textContent = "暂无分类，请在下方输入并添加（例如 PL/类型论）";
        modalChips.appendChild(hint);
      } else {
        pool.forEach(function (cat) {
          var sel = draftItem.categories.some(function (c) { return c.toLowerCase() === cat.toLowerCase(); });
          var chip = document.createElement("button");
          chip.type = "button";
          chip.className = "modal-chip" + (sel ? " is-selected" : "");
          chip.textContent = (sel ? "✓ " : "+ ") + cat;
          chip.addEventListener("click", function () {
            var idx = draftItem.categories.findIndex(function (c) { return c.toLowerCase() === cat.toLowerCase(); });
            if (idx >= 0) draftItem.categories.splice(idx, 1);
            else { draftItem.categories.push(cat); draftItem.starred = true; }
            renderModalDraft();
          });
          modalChips.appendChild(chip);
        });
      }
    }
    if (modalCatList) {
      modalCatList.innerHTML = "";
      pool.forEach(function (cat) {
        var opt = document.createElement("option");
        opt.value = cat;
        modalCatList.appendChild(opt);
      });
    }
  }

  function openEditModal(slug) {
    var page = PAGES.find(function (p) { return p.slug === slug; });
    if (!page || !modalOverlay) return;
    editingSlug = slug;
    var s = loadStore();
    var it = getItem(s, slug);
    draftItem = {
      starred: it.starred,
      categories: it.categories.slice(),
      note: it.note
    };
    if (modalTitle) modalTitle.textContent = page.title_zh || page.title_en;
    if (modalNote) modalNote.value = draftItem.note;
    if (modalCatInput) modalCatInput.value = "";
    renderModalDraft();
    modalOverlay.classList.add("is-open");
  }

  function closeEditModal() {
    editingSlug = null;
    draftItem = null;
    if (modalOverlay) modalOverlay.classList.remove("is-open");
  }

  if (modalStarBtn) {
    modalStarBtn.addEventListener("click", function () {
      if (!draftItem) return;
      draftItem.starred = !draftItem.starred;
      renderModalDraft();
    });
  }
  function addDraftCategory() {
    if (!draftItem || !modalCatInput) return;
    var val = normCat(modalCatInput.value);
    if (!val) return;
    if (!draftItem.categories.some(function (c) { return c.toLowerCase() === val.toLowerCase(); })) {
      draftItem.categories.push(val);
    }
    draftItem.starred = true;
    modalCatInput.value = "";
    renderModalDraft();
  }
  if (modalAddCat) modalAddCat.addEventListener("click", addDraftCategory);
  if (modalCatInput) {
    modalCatInput.addEventListener("keydown", function (e) {
      if (e.key === "Enter") { e.preventDefault(); addDraftCategory(); }
    });
  }
  if (modalSave) {
    modalSave.addEventListener("click", function () {
      if (!editingSlug || !draftItem) return;
      if (modalCatInput && normCat(modalCatInput.value)) {
        addDraftCategory();
      }
      if (modalNote) draftItem.note = modalNote.value;
      if ((draftItem.note || "").trim() && !draftItem.starred) {
        draftItem.starred = true;
      }
      var s = loadStore();
      setItem(s, editingSlug, draftItem);
      closeEditModal();
      showToast("收藏与备注已保存");
      renderAll();
    });
  }
  modalCloseBtns.forEach(function (b) { b.addEventListener("click", closeEditModal); });
  if (modalOverlay) {
    modalOverlay.addEventListener("click", function (e) {
      if (e.target === modalOverlay) closeEditModal();
    });
  }

  // Export JSON
  function exportJson() {
    var store = loadStore();
    var blob = new Blob([JSON.stringify(store, null, 2) + "\n"], { type: "application/json" });
    var url = URL.createObjectURL(blob);
    var a = document.createElement("a");
    var today = new Date().toISOString().slice(0, 10);
    a.href = url;
    a.download = "web-translate-bookmarks-" + today + ".json";
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
    showToast("已导出收藏与备注备份 JSON");
  }

  // Import JSON (safe 3-option modal: Merge / Replace / Cancel)
  var fileInput = document.getElementById("import-file-input");
  var importOverlay = document.getElementById("import-modal-overlay");
  var importSummaryEl = document.getElementById("import-modal-summary");
  var importMergeBtn = document.getElementById("import-modal-merge");
  var importReplaceBtn = document.getElementById("import-modal-replace");
  var importCloseBtns = document.querySelectorAll("[data-close-import]");
  var pendingImport = null;

  function closeImportModal() {
    pendingImport = null;
    if (importOverlay) importOverlay.classList.remove("is-open");
  }

  function applyPendingImport(modeMerge) {
    if (!pendingImport) return;
    var incoming = pendingImport;
    var store = modeMerge ? loadStore() : { version: 1, updatedAt: "", categories: [], items: {} };
    if (Array.isArray(incoming.categories)) {
      store.categories = store.categories.concat(incoming.categories);
    }
    var importedCount = 0;
    Object.keys(incoming.items).forEach(function (slug) {
      var src = incoming.items[slug];
      if (!src || typeof src !== "object") return;
      importedCount++;
      if (!modeMerge || !store.items[slug]) {
        store.items[slug] = {
          starred: Boolean(src.starred),
          categories: Array.isArray(src.categories) ? src.categories.map(normCat).filter(Boolean) : [],
          note: typeof src.note === "string" ? src.note : "",
          updatedAt: src.updatedAt || new Date().toISOString()
        };
      } else {
        var ex = getItem(store, slug);
        var catSeen = {};
        var mergedCats = ex.categories.concat(Array.isArray(src.categories) ? src.categories.map(normCat) : [])
          .filter(function (c) {
            if (!c) return false;
            var k = c.toLowerCase();
            if (catSeen[k]) return false;
            catSeen[k] = true;
            return true;
          });
        var incomingNote = typeof src.note === "string" ? src.note : "";
        var useIncomingNote = incomingNote && (!ex.note || (src.updatedAt || "") >= (ex.updatedAt || ""));
        store.items[slug] = {
          starred: ex.starred || Boolean(src.starred),
          categories: mergedCats,
          note: useIncomingNote ? incomingNote : ex.note,
          updatedAt: (src.updatedAt || "") > (ex.updatedAt || "") ? src.updatedAt : (ex.updatedAt || new Date().toISOString())
        };
      }
    });
    saveStore(store);
    closeImportModal();
    showToast((modeMerge ? "已合并导入 " : "已替换导入 ") + importedCount + " 条记录");
    renderAll();
  }

  function triggerImport() {
    if (fileInput) { fileInput.value = ""; fileInput.click(); }
  }
  if (fileInput) {
    fileInput.addEventListener("change", function () {
      var file = fileInput.files && fileInput.files[0];
      if (!file) return;
      var reader = new FileReader();
      reader.onload = function () {
        try {
          var incoming = JSON.parse(String(reader.result || ""));
          if (!incoming || typeof incoming !== "object" || typeof incoming.items !== "object" || Array.isArray(incoming.items)) {
            throw new Error("格式无效：缺少 items 对象字段");
          }
          var itemKeys = Object.keys(incoming.items);
          var catCount = Array.isArray(incoming.categories) ? incoming.categories.length : 0;
          pendingImport = incoming;
          if (importSummaryEl) {
            importSummaryEl.textContent = "备份文件「" + file.name + "」包含 " + itemKeys.length + " 条文章收藏/备注记录、" + catCount + " 个分类路径。请选择导入方式：";
          }
          if (importOverlay) {
            importOverlay.classList.add("is-open");
          } else {
            applyPendingImport(true);
          }
        } catch (err) {
          window.alert("导入失败：" + err.message);
        }
      };
      reader.readAsText(file, "utf-8");
    });
  }

  if (importMergeBtn) importMergeBtn.addEventListener("click", function () { applyPendingImport(true); });
  if (importReplaceBtn) importReplaceBtn.addEventListener("click", function () { applyPendingImport(false); });
  importCloseBtns.forEach(function (b) { b.addEventListener("click", closeImportModal); });
  if (importOverlay) {
    importOverlay.addEventListener("click", function (e) {
      if (e.target === importOverlay) closeImportModal();
    });
  }

  document.querySelectorAll("[data-action='export']").forEach(function (b) { b.addEventListener("click", exportJson); });
  document.querySelectorAll("[data-action='import']").forEach(function (b) { b.addEventListener("click", triggerImport); });

  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape") {
      if (importOverlay && importOverlay.classList.contains("is-open")) {
        closeImportModal();
      } else if (modalOverlay && modalOverlay.classList.contains("is-open")) {
        closeEditModal();
      }
    }
  });

  // Live cross-tab sync when starring/noting inside an article tab
  window.addEventListener("storage", function (e) {
    if (e.key === STORAGE_KEY || e.key === COLLAPSE_KEY) renderAll();
  });

  renderAll();
})();
""".strip()


def load_pages(pages_dir: Path) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    if not pages_dir.exists():
        return entries

    for subdir in sorted(pages_dir.iterdir()):
        if not subdir.is_dir() or subdir.name.startswith("."):
            continue
        html_file = subdir / "index.html"
        meta_file = subdir / "meta.json"
        if not html_file.exists():
            print(f"[build_site] WARNING: skipping {subdir.name} (missing index.html)", file=sys.stderr)
            continue

        meta = json.loads(meta_file.read_text(encoding="utf-8")) if meta_file.exists() else {}

        slug = subdir.name
        source_url = str(meta.get("source_url", "") or "").strip()
        source_domain = str(meta.get("source_domain", "") or "").strip()
        if not source_domain and source_url:
            source_domain = urlparse(source_url).netloc

        title_en = str(meta.get("title_en", "") or slug).strip()
        title_zh = str(meta.get("title_zh", "") or "").strip()
        summary = str(meta.get("summary", "") or "").strip()
        domain = str(meta.get("domain", "") or "").strip()
        saved_at = str(meta.get("saved_at", "") or "").strip()
        tags = [str(t).strip() for t in (meta.get("tags") or []) if str(t).strip()]
        block_count = int(meta.get("block_count", 0) or 0)
        glossary_count = int(meta.get("glossary_count", 0) or 0)
        size_kb = round(html_file.stat().st_size / 1024, 1)

        entries.append(
            {
                "slug": slug,
                "path": f"pages/{slug}/index.html",
                "title_en": title_en,
                "title_zh": title_zh,
                "source_url": source_url,
                "source_domain": source_domain,
                "domain": domain,
                "summary": summary,
                "tags": tags,
                "saved_at": saved_at,
                "block_count": block_count,
                "glossary_count": glossary_count,
                "size_kb": size_kb,
            }
        )

    entries.sort(key=lambda e: (e["saved_at"], e["slug"]), reverse=True)
    return entries


def render_index_html(entries: list[dict[str, Any]], repo_url: str, site_title: str) -> str:
    all_tags = sorted({tag for e in entries for tag in e["tags"]})
    total_blocks = sum(e["block_count"] for e in entries)
    entries_json = json.dumps(entries, ensure_ascii=False).replace("</", "<\\/")

    cards_html = []
    for e in entries:
        esc_slug = html.escape(e["slug"])
        esc_path = html.escape(e["path"])
        esc_en = html.escape(e["title_en"])
        esc_zh = html.escape(e["title_zh"])
        esc_domain = html.escape(e["source_domain"] or "Web")
        esc_summary = html.escape(e["summary"])
        esc_date = html.escape(e["saved_at"][:10] if e["saved_at"] else "")
        esc_src = html.escape(e["source_url"])
        tags_attr = html.escape(",".join(e["tags"]))
        search_blob = html.escape(
            " ".join(
                [e["title_en"], e["title_zh"], e["summary"], e["domain"], e["source_domain"], " ".join(e["tags"])]
            ).lower()
        )
        tag_pills = "".join(f'<span class="tag-chip">{html.escape(t)}</span>' for t in e["tags"][:6])
        stats_parts = []
        if e["block_count"]:
            stats_parts.append(f'{e["block_count"]} 段')
        if e["glossary_count"]:
            stats_parts.append(f'{e["glossary_count"]} 术语')
        stats_parts.append(f'{e["size_kb"]} KB')
        stats_str = " · ".join(stats_parts)

        zh_line = f'<div class="card-zh"><span class="red-underline">{esc_zh}</span></div>' if esc_zh else ""
        summary_line = f'<p class="card-summary">{esc_summary}</p>' if esc_summary else ""
        src_btn = (
            f'<a class="card-ext" href="{esc_src}" target="_blank" rel="noopener noreferrer" '
            f'title="打开原网页">原网页 ↗</a>'
            if esc_src
            else ""
        )

        cards_html.append(
            f"""
            <article class="card" data-slug="{esc_slug}" data-tags="{tags_attr}" data-search="{search_blob}">
              <div class="card-top">
                <div class="card-top-left">
                  <span class="source-badge" title="{esc_domain}">{esc_domain}</span>
                  <span class="card-date">{esc_date}</span>
                </div>
                <button type="button" class="card-star-btn" title="收藏 / 取消收藏">☆ 收藏</button>
              </div>
              <a class="card-main-link" href="{esc_path}">
                <h2 class="card-en">{esc_en}</h2>
                {zh_line}
              </a>
              {summary_line}
              <div class="card-bm-cats"></div>
              <div class="card-note-box" title="点击编辑备注"></div>
              <div class="card-tags">{tag_pills}</div>
              <div class="card-footer">
                <span class="card-stats">{stats_str}</span>
                <div class="card-actions">
                  <button type="button" class="card-edit-btn" title="设置收藏分类与备注">✎ 分类/备注</button>
                  {src_btn}
                  <a class="card-open" href="{esc_path}">阅读 →</a>
                </div>
              </div>
            </article>
            """
        )

    tag_buttons = ['<button type="button" class="filter-btn active" data-tag="">全部标签</button>']
    for t in all_tags:
        esc_t = html.escape(t)
        tag_buttons.append(f'<button type="button" class="filter-btn" data-tag="{esc_t}">{esc_t}</button>')

    empty_state = (
        '<div class="empty-state">还没有保存任何双语网页。运行 <code>bilingual_web.py publish</code> 添加第一篇。</div>'
        if not entries
        else '<div id="no-match" class="empty-state" style="display:none;">没有找到匹配的双语网页，试试切换分类、清除筛选或更换关键词。</div>'
    )

    repo_link = (
        f'<a class="header-link" href="{html.escape(repo_url)}" target="_blank" rel="noopener noreferrer">GitHub ↗</a>'
        if repo_url
        else ""
    )

    js_script = INDEX_JS.replace("__STORAGE_KEY__", STORAGE_KEY)

    return f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{html.escape(site_title)}</title>
  <style>
{INDEX_CSS}
  </style>
</head>
<body>
  <header class="topbar">
    <div class="topbar-inner">
      <div class="brand-wrap">
        <button id="mobile-sidebar-btn" class="mobile-sidebar-btn" type="button">📂 分类与收藏</button>
        <a class="brand" href="./">
          <span class="brand-mark">双语</span>
          <span>
            <span class="brand-title">{html.escape(site_title)}</span>
            <span class="brand-sub">SingleFile 原貌 · 全文术语锁定 · 层级收藏与备注</span>
          </span>
        </a>
      </div>
      <div class="topbar-actions">
        <button type="button" class="header-btn" data-action="export" title="导出收藏、分类与备注为 JSON">导出备份</button>
        <button type="button" class="header-btn" data-action="import" title="从 JSON 恢复或合并收藏与备注">导入备份</button>
        <button id="theme-toggle" class="header-btn" type="button" title="切换浅色/深色模式">浅色 / 深色</button>
        {repo_link}
      </div>
    </div>
  </header>

  <div id="sidebar-backdrop" class="sidebar-backdrop"></div>

  <div class="layout">
    <aside id="sidebar" class="sidebar" aria-label="收藏与分类导航">
      <div>
        <div class="sb-section-head"><span>书库视图</span></div>
        <nav class="sb-nav">
          <button type="button" class="sb-item active" data-view="all">
            <span>📚 全部文章</span><span id="cnt-all" class="sb-count">{len(entries)}</span>
          </button>
          <button type="button" class="sb-item" data-view="starred">
            <span>★ 我的收藏</span><span id="cnt-starred" class="sb-count">0</span>
          </button>
          <button type="button" class="sb-item" data-view="noted">
            <span>📝 含备注</span><span id="cnt-noted" class="sb-count">0</span>
          </button>
          <button type="button" class="sb-item" data-view="uncategorized">
            <span>📥 未分类收藏</span><span id="cnt-uncat" class="sb-count">0</span>
          </button>
        </nav>
      </div>

      <div>
        <div class="sb-section-head">
          <span>收藏分类树</span>
          <button type="button" id="sb-new-cat-toggle" class="sb-mini-btn">+ 新建</button>
        </div>
        <form id="sb-new-cat-form" class="sb-new-cat">
          <input id="sb-new-cat-input" type="text" placeholder="如 PL/类型论" />
          <button type="submit">确定</button>
        </form>
        <div id="category-tree"></div>
      </div>

      <div class="sb-backup">
        <div class="sb-section-head" style="margin-bottom:0;"><span>本地备份与迁移</span></div>
        <div class="sb-backup-row">
          <button type="button" class="sb-backup-btn" data-action="export">⬇ 导出 JSON</button>
          <button type="button" class="sb-backup-btn" data-action="import">⬆ 导入 JSON</button>
        </div>
        <div class="sb-backup-hint">收藏、层级分类与备注保存在当前浏览器本地，支持首页与文章阅读页实时同步。</div>
      </div>
    </aside>

    <main class="main-col">
      <section class="hero">
        <div>
          <h1>双语网页归档书库</h1>
          <p>支持层级多标签（<code>父分类/子分类</code>）与文章个人备注，实时检索正文摘要与笔记。</p>
        </div>
        <div class="hero-stats">
          <div class="stat-pill"><strong>{len(entries)}</strong>篇归档</div>
          <div class="stat-pill"><strong id="stat-starred">0</strong>篇收藏</div>
          <div class="stat-pill"><strong id="stat-noted">0</strong>条备注</div>
          <div class="stat-pill"><strong>{total_blocks}</strong>段双语</div>
        </div>
      </section>

      <section class="controls">
        <input id="search-input" class="search-box" type="search" placeholder="搜索中英文标题、摘要、收藏分类、个人备注或域名…" aria-label="搜索双语网页" />
        <div id="active-bar" class="active-bar"></div>
        <div class="filters" id="tag-filters">
          {"".join(tag_buttons)}
        </div>
      </section>

      <section class="grid" id="cards-grid">
        {"".join(cards_html)}
      </section>
      {empty_state}
    </main>
  </div>

  <!-- Bookmark / Category / Note Modal -->
  <div id="edit-modal-overlay" class="modal-overlay" role="dialog" aria-modal="true" aria-labelledby="edit-modal-title">
    <div class="modal">
      <div class="modal-head">
        <h3 id="edit-modal-title" class="modal-title">编辑收藏与备注</h3>
        <button type="button" class="modal-close" data-close-modal aria-label="关闭">×</button>
      </div>
      <div class="modal-body">
        <div style="display:flex;align-items:center;justify-content:space-between;">
          <span style="font-size:13px;color:var(--text-muted);">收藏状态</span>
          <button type="button" id="edit-modal-star" class="btn-star">☆ 收藏本篇</button>
        </div>
        <div>
          <div class="modal-field-head">
            <span>层级分类（可多选）</span>
            <span style="font-weight:400;font-size:11.5px;">用 / 划分层级，如 PL/类型论</span>
          </div>
          <div id="edit-modal-chips" class="modal-chips"></div>
          <div class="modal-input-row">
            <input id="edit-modal-cat-input" class="modal-input" type="text" list="edit-modal-cat-datalist" placeholder="输入新分类路径并回车，如 逻辑/证明论" />
            <datalist id="edit-modal-cat-datalist"></datalist>
            <button type="button" id="edit-modal-add-cat" class="btn-secondary" style="white-space:nowrap;">添加</button>
          </div>
        </div>
        <div>
          <div class="modal-field-head">
            <span>个人备注</span>
            <span style="font-weight:400;font-size:11.5px;">支持在书库首页全文检索</span>
          </div>
          <textarea id="edit-modal-note" class="modal-textarea" placeholder="写下你的阅读笔记、疑问、关联文章或精华摘录…"></textarea>
        </div>
      </div>
      <div class="modal-foot">
        <button type="button" class="btn-secondary" data-close-modal>取消</button>
        <button type="button" id="edit-modal-save" class="btn-primary">保存</button>
      </div>
    </div>
  </div>

  <!-- Import Confirmation Modal -->
  <div id="import-modal-overlay" class="modal-overlay" role="dialog" aria-modal="true" aria-labelledby="import-modal-title">
    <div class="modal" style="max-width:440px;">
      <div class="modal-head">
        <h3 id="import-modal-title" class="modal-title">导入收藏与备注备份</h3>
        <button type="button" class="modal-close" data-close-import aria-label="关闭">×</button>
      </div>
      <div class="modal-body">
        <div id="import-modal-summary" class="import-summary"></div>
        <div style="font-size:12.5px;color:var(--text-muted);line-height:1.55;">
          • <strong>智能合并</strong>：保留当前浏览器已有收藏、分类与备注，并合入备份内容。<br />
          • <strong>完全替换</strong>：清空当前本地收藏数据，完全恢复为该备份文件的内容。
        </div>
      </div>
      <div class="modal-foot" style="justify-content:flex-end;gap:8px;flex-wrap:wrap;">
        <button type="button" class="btn-secondary" data-close-import>取消</button>
        <button type="button" id="import-modal-replace" class="btn-danger">完全替换</button>
        <button type="button" id="import-modal-merge" class="btn-primary">智能合并（推荐）</button>
      </div>
    </div>
  </div>

  <input id="import-file-input" type="file" accept="application/json,.json" style="display:none;" />
  <div id="toast" class="toast" role="status" aria-live="polite"></div>

  <script>
    window.__PAGES__ = {entries_json};
{js_script}
  </script>
</body>
</html>
"""


def build_site(
    pages_dir: Path,
    output_dir: Path,
    repo_url: str = "",
    site_title: str = "Web-Translate 双语网页书库",
) -> dict[str, Any]:
    entries = load_pages(pages_dir)

    if output_dir.exists():
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    out_pages_dir = output_dir / "pages"
    out_pages_dir.mkdir(parents=True, exist_ok=True)

    for entry in entries:
        src_dir = pages_dir / entry["slug"]
        dst_dir = out_pages_dir / entry["slug"]
        dst_dir.mkdir(parents=True, exist_ok=True)

        title_display = entry["title_zh"] or entry["title_en"]
        for item in src_dir.iterdir():
            if item.is_file():
                if item.name == "index.html":
                    raw = item.read_text(encoding="utf-8")
                    patched = inject_page_enhancements(
                        raw,
                        slug=entry["slug"],
                        title_display=title_display,
                        back_href="../../index.html",
                    )
                    (dst_dir / "index.html").write_text(patched, encoding="utf-8")
                else:
                    shutil.copy2(item, dst_dir / item.name)

    index_html = render_index_html(entries, repo_url=repo_url, site_title=site_title)
    (output_dir / "index.html").write_text(index_html, encoding="utf-8")
    (output_dir / "manifest.json").write_text(
        json.dumps({"count": len(entries), "pages": entries}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    (output_dir / ".nojekyll").write_text("", encoding="utf-8")

    summary = {"pages_built": len(entries), "output_dir": str(output_dir)}
    print(f"[build_site] Built {len(entries)} bilingual pages -> {output_dir}", file=sys.stderr)
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Build GitHub Pages site from pages/* directories.")
    parser.add_argument("--pages-dir", default="pages", help="Source pages directory (default: pages)")
    parser.add_argument("--output-dir", default="_site", help="Output static site directory (default: _site)")
    parser.add_argument("--repo-url", default="", help="GitHub repository URL shown in header")
    parser.add_argument("--title", default="Web-Translate 双语网页书库", help="Site title")
    args = parser.parse_args()

    result = build_site(
        pages_dir=Path(args.pages_dir).resolve(),
        output_dir=Path(args.output_dir).resolve(),
        repo_url=args.repo_url,
        site_title=args.title,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

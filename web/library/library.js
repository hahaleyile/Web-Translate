(function () {
  "use strict";

  var S = window.WebTranslateStore;
  var PAGES = window.__PAGES__ || [];
  if (!S) return;

  // Theme initialization & toggle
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

  var toastEl = document.getElementById("toast");
  var toastTimer = null;
  function showToast(msg) {
    if (!toastEl) return;
    toastEl.textContent = msg;
    toastEl.classList.add("is-show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { toastEl.classList.remove("is-show"); }, 2200);
  }

  // Active filter state
  var state = {
    view: "all",       // all | starred | noted | uncategorized
    category: "",      // hierarchical prefix e.g. "PL" or "PL/类型论"
    tag: "",           // article meta.json tag
    query: ""
  };

  function buildCategoryTree(store) {
    var rootNode = { name: "", fullPath: "", children: {}, directSlugs: {}, totalSlugs: {} };

    function ensurePath(pathStr) {
      var parts = S.normCat(pathStr).split("/").filter(Boolean);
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
      var it = S.getItem(store, slug);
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
    var cleanNew = S.normCat(newPrefix);
    if (!cleanNew || cleanNew.toLowerCase() === oldPrefix.toLowerCase()) return;
    var store = S.loadStore();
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
    S.saveStore(store);
    if (state.category && S.catMatchesPrefix(state.category, oldPrefix)) {
      state.category = rewrite(state.category);
    }
    showToast("已重命名分类为 " + cleanNew);
    renderAll();
  }

  function deleteCategoryPrefix(prefix) {
    var store = S.loadStore();
    var affected = 0;
    Object.keys(store.items).forEach(function (slug) {
      var it = S.getItem(store, slug);
      if (it.categories.some(function (c) { return S.catMatchesPrefix(c, prefix); })) affected++;
    });
    if (affected > 0 && !window.confirm("有 " + affected + " 篇文章使用了分类「" + prefix + "」（含子分类），确定移除该分类吗？（文章收藏和备注不会丢失）")) {
      return;
    }
    store.categories = store.categories.filter(function (c) { return !S.catMatchesPrefix(c, prefix); });
    Object.keys(store.items).forEach(function (slug) {
      var it = store.items[slug];
      if (it && Array.isArray(it.categories)) {
        it.categories = it.categories.filter(function (c) { return !S.catMatchesPrefix(c, prefix); });
      }
    });
    S.saveStore(store);
    if (state.category && S.catMatchesPrefix(state.category, prefix)) state.category = "";
    showToast("已删除分类 " + prefix);
    renderAll();
  }

  function renderTree(store) {
    var container = document.getElementById("category-tree");
    if (!container) return;
    container.innerHTML = "";
    var tree = buildCategoryTree(store);
    var collapsed = S.loadCollapsed();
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
            var map = S.loadCollapsed();
            var ck = child.fullPath.toLowerCase();
            map[ck] = !map[ck];
            S.saveCollapsed(map);
            renderTree(S.loadStore());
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

  function renderCardsAndStats(store) {
    var starredCount = 0;
    var notedCount = 0;
    var uncatCount = 0;
    var visibleCount = 0;

    PAGES.forEach(function (p) {
      var it = S.getItem(store, p.slug);
      if (it.starred) starredCount++;
      if ((it.note || "").trim()) notedCount++;
      if (it.starred && it.categories.length === 0) uncatCount++;
    });

    var setTxt = function (id, v) { var el = document.getElementById(id); if (el) el.textContent = String(v); };
    setTxt("cnt-all", PAGES.length);
    setTxt("cnt-starred", starredCount);
    setTxt("cnt-noted", notedCount);
    setTxt("cnt-uncat", uncatCount);
    setTxt("stat-starred", starredCount);
    setTxt("stat-noted", notedCount);

    document.querySelectorAll(".sb-item[data-view]").forEach(function (btn) {
      btn.classList.toggle("active", !state.category && btn.getAttribute("data-view") === state.view);
    });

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

    var q = (state.query || "").trim().toLowerCase();
    document.querySelectorAll(".card[data-slug]").forEach(function (card) {
      var slug = card.getAttribute("data-slug");
      var it = S.getItem(store, slug);
      var metaTags = (card.getAttribute("data-tags") || "").split(",").filter(Boolean);
      var baseSearch = card.getAttribute("data-search") || "";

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

      var matchView = true;
      if (state.view === "starred") matchView = it.starred;
      else if (state.view === "noted") matchView = Boolean((it.note || "").trim());
      else if (state.view === "uncategorized") matchView = it.starred && it.categories.length === 0;

      var matchCat = !state.category || it.categories.some(function (c) {
        return S.catMatchesPrefix(c, state.category);
      });
      var matchTag = !state.tag || metaTags.indexOf(state.tag) !== -1;

      var fullSearch = (baseSearch + " " + it.categories.join(" ") + " " + (it.note || "")).toLowerCase();
      var matchQ = !q || fullSearch.indexOf(q) !== -1;

      var show = matchView && matchCat && matchTag && matchQ;
      card.style.display = show ? "" : "none";
      if (show) visibleCount++;
    });

    document.querySelectorAll(".filter-btn[data-tag]").forEach(function (b) {
      b.classList.toggle("active", (b.getAttribute("data-tag") || "") === state.tag);
    });

    var noMatch = document.getElementById("no-match");
    if (noMatch) {
      noMatch.style.display = (visibleCount === 0 && PAGES.length > 0) ? "" : "none";
    }
  }

  function renderAll() {
    var store = S.loadStore();
    renderTree(store);
    renderCardsAndStats(store);
  }

  // Wire card quick star & edit triggers
  document.querySelectorAll(".card[data-slug]").forEach(function (card) {
    var slug = card.getAttribute("data-slug");
    var starBtn = card.querySelector(".card-star-btn");
    if (starBtn) {
      starBtn.addEventListener("click", function () {
        var s = S.loadStore();
        var cur = S.getItem(s, slug);
        cur.starred = !cur.starred;
        S.setItem(s, slug, cur);
        showToast(cur.starred ? "★ 已收藏" : "已取消收藏");
        renderAll();
      });
    }
    var editBtn = card.querySelector(".card-edit-btn");
    if (editBtn) editBtn.addEventListener("click", function () { openEditModal(slug); });
    var noteBox = card.querySelector(".card-note-box");
    if (noteBox) noteBox.addEventListener("click", function () { openEditModal(slug); });
  });

  // Quick views, meta tags, and search
  document.querySelectorAll(".sb-item[data-view]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      state.view = btn.getAttribute("data-view") || "all";
      state.category = "";
      closeMobileSidebar();
      renderAll();
    });
  });

  document.querySelectorAll(".filter-btn[data-tag]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      state.tag = btn.getAttribute("data-tag") || "";
      renderAll();
    });
  });

  var searchInput = document.getElementById("search-input");
  if (searchInput) {
    searchInput.addEventListener("input", function () {
      state.query = searchInput.value || "";
      renderAll();
    });
  }

  // Inline sidebar category creator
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
      var val = S.normCat(newCatInput.value);
      if (!val) return;
      var s = S.loadStore();
      s.categories.push(val);
      S.saveStore(s);
      newCatInput.value = "";
      newCatForm.classList.remove("is-open");
      showToast("已新建分类：" + val);
      renderAll();
    });
  }

  // Collapsible sidebar (collapsed by default; remembers desktop toggle, overlay drawer on mobile)
  var SIDEBAR_KEY = "web-translate-sidebar-open-v1";
  var layoutEl = document.getElementById("layout");
  var sidebar = document.getElementById("sidebar");
  var backdrop = document.getElementById("sidebar-backdrop");
  var toggleSidebarBtn = document.getElementById("sidebar-toggle-btn");
  var closeSidebarBtn = document.getElementById("sidebar-close-btn");

  function isMobileViewport() {
    return window.matchMedia("(max-width: 880px)").matches;
  }

  function setSidebarOpen(open, persist) {
    var isMob = isMobileViewport();
    if (isMob) {
      if (sidebar) sidebar.classList.toggle("is-open", open);
      if (backdrop) backdrop.classList.toggle("is-open", open);
      if (layoutEl) layoutEl.classList.remove("sidebar-open");
    } else {
      if (layoutEl) layoutEl.classList.toggle("sidebar-open", open);
      if (sidebar) sidebar.classList.remove("is-open");
      if (backdrop) backdrop.classList.remove("is-open");
      if (persist) {
        try { localStorage.setItem(SIDEBAR_KEY, open ? "1" : "0"); } catch (e) {}
      }
    }
    if (toggleSidebarBtn) {
      toggleSidebarBtn.classList.toggle("is-open", open);
      toggleSidebarBtn.setAttribute("aria-expanded", String(open));
    }
  }

  function isSidebarOpen() {
    if (isMobileViewport()) {
      return Boolean(sidebar && sidebar.classList.contains("is-open"));
    }
    return Boolean(layoutEl && layoutEl.classList.contains("sidebar-open"));
  }

  function closeMobileSidebar() {
    if (isMobileViewport()) setSidebarOpen(false, false);
  }

  // Restore saved desktop preference (defaults to collapsed when unset)
  (function initSidebar() {
    if (isMobileViewport()) {
      setSidebarOpen(false, false);
      return;
    }
    var saved = null;
    try { saved = localStorage.getItem(SIDEBAR_KEY); } catch (e) {}
    setSidebarOpen(saved === "1", false);
  })();

  if (toggleSidebarBtn) {
    toggleSidebarBtn.addEventListener("click", function () {
      setSidebarOpen(!isSidebarOpen(), true);
    });
  }
  if (closeSidebarBtn) {
    closeSidebarBtn.addEventListener("click", function () {
      setSidebarOpen(false, true);
    });
  }
  if (backdrop) {
    backdrop.addEventListener("click", function () { setSidebarOpen(false, false); });
  }
  window.addEventListener("resize", function () {
    if (isMobileViewport()) {
      if (layoutEl) layoutEl.classList.remove("sidebar-open");
      var mobOpen = Boolean(sidebar && sidebar.classList.contains("is-open"));
      if (toggleSidebarBtn) {
        toggleSidebarBtn.classList.toggle("is-open", mobOpen);
        toggleSidebarBtn.setAttribute("aria-expanded", String(mobOpen));
      }
    } else {
      if (sidebar) sidebar.classList.remove("is-open");
      if (backdrop) backdrop.classList.remove("is-open");
      var saved = null;
      try { saved = localStorage.getItem(SIDEBAR_KEY); } catch (e) {}
      setSidebarOpen(saved === "1", false);
    }
  });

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
    var store = S.loadStore();
    if (modalStarBtn) {
      modalStarBtn.classList.toggle("is-starred", draftItem.starred);
      modalStarBtn.textContent = draftItem.starred ? "★ 已收藏" : "☆ 收藏本篇";
    }
    var seen = {};
    var pool = [];
    store.categories.concat(draftItem.categories).forEach(function (c) {
      var n = S.normCat(c);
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
    var s = S.loadStore();
    var it = S.getItem(s, slug);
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
    var val = S.normCat(modalCatInput.value);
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
      if (modalCatInput && S.normCat(modalCatInput.value)) {
        addDraftCategory();
      }
      if (modalNote) draftItem.note = modalNote.value;
      if ((draftItem.note || "").trim() && !draftItem.starred) {
        draftItem.starred = true;
      }
      var s = S.loadStore();
      S.setItem(s, editingSlug, draftItem);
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
    var store = S.loadStore();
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
    var store = modeMerge ? S.loadStore() : { version: 1, updatedAt: "", categories: [], items: {} };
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
          categories: Array.isArray(src.categories) ? src.categories.map(S.normCat).filter(Boolean) : [],
          note: typeof src.note === "string" ? src.note : "",
          updatedAt: src.updatedAt || new Date().toISOString()
        };
      } else {
        var ex = S.getItem(store, slug);
        var catSeen = {};
        var mergedCats = ex.categories.concat(Array.isArray(src.categories) ? src.categories.map(S.normCat) : [])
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
    S.saveStore(store);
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

  window.addEventListener("storage", function (e) {
    if (e.key === S.STORAGE_KEY || e.key === S.COLLAPSE_KEY) renderAll();
  });

  renderAll();
})();

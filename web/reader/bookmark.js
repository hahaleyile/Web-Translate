(function () {
  "use strict";

  var S = window.WebTranslateStore;
  var toggleBtn = document.getElementById("bi-bm-open-btn");
  var panel = document.getElementById("bi-bm-panel");
  if (!S || !toggleBtn || !panel) return;

  var SLUG = panel.getAttribute("data-slug") || "";
  if (!SLUG) return;

  var starBtn = document.getElementById("bi-bm-star-toggle");
  var closeBtn = document.getElementById("bi-bm-close");
  var chipsWrap = document.getElementById("bi-bm-chips");
  var catInput = document.getElementById("bi-bm-cat-input");
  var catDatalist = document.getElementById("bi-bm-cat-datalist");
  var addCatBtn = document.getElementById("bi-bm-add-cat");
  var noteArea = document.getElementById("bi-bm-note");
  var statusEl = document.getElementById("bi-bm-status");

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
    var store = S.loadStore();
    var item = S.getItem(store, SLUG);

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
            var s = S.loadStore();
            var cur = S.getItem(s, SLUG);
            var idx = cur.categories.findIndex(function (c) { return c.toLowerCase() === cat.toLowerCase(); });
            if (idx >= 0) {
              cur.categories.splice(idx, 1);
            } else {
              cur.categories.push(cat);
              cur.starred = true;
            }
            S.setItem(s, SLUG, cur);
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
    var val = S.normCat(catInput.value);
    if (!val) return;
    var s = S.loadStore();
    var cur = S.getItem(s, SLUG);
    if (!s.categories.some(function (c) { return c.toLowerCase() === val.toLowerCase(); })) {
      s.categories.push(val);
    }
    if (!cur.categories.some(function (c) { return c.toLowerCase() === val.toLowerCase(); })) {
      cur.categories.push(val);
    }
    cur.starred = true;
    S.setItem(s, SLUG, cur);
    catInput.value = "";
    flashStatus("已添加分类 " + val);
    render();
  }

  var noteTimer = null;
  function flushNoteSave() {
    if (!noteArea) return;
    clearTimeout(noteTimer);
    var s = S.loadStore();
    var cur = S.getItem(s, SLUG);
    if (cur.note === noteArea.value) return;
    cur.note = noteArea.value;
    if (cur.note.trim() && !cur.starred) {
      cur.starred = true;
    }
    S.setItem(s, SLUG, cur);
    flashStatus("备注已保存");
    render();
  }

  toggleBtn.addEventListener("click", function () {
    var open = panel.classList.toggle("is-open");
    toggleBtn.setAttribute("aria-expanded", String(open));
    if (open) render();
  });

  if (closeBtn) {
    closeBtn.addEventListener("click", function () {
      flushNoteSave();
      panel.classList.remove("is-open");
      toggleBtn.setAttribute("aria-expanded", "false");
    });
  }

  if (starBtn) {
    starBtn.addEventListener("click", function () {
      var s = S.loadStore();
      var cur = S.getItem(s, SLUG);
      cur.starred = !cur.starred;
      S.setItem(s, SLUG, cur);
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
    if (e.key === S.STORAGE_KEY) render();
  });

  render();
})();

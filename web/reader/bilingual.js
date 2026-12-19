(function () {
  "use strict";

  var modeBtns = document.querySelectorAll(".bi-reader-bar__btn[data-bi-mode]");
  modeBtns.forEach(function (btn) {
    btn.addEventListener("click", function () {
      var mode = btn.getAttribute("data-bi-mode");
      document.body.classList.remove("bi-mode-en", "bi-mode-zh");
      if (mode === "en") document.body.classList.add("bi-mode-en");
      if (mode === "zh") document.body.classList.add("bi-mode-zh");
      modeBtns.forEach(function (b) { b.classList.toggle("is-active", b === btn); });
    });
  });

  var styles = [
    { cls: "", label: "红线", swatch: "#ee1f11" },
    { cls: "bi-underline-soft", label: "虚线", swatch: "#0092ca" },
    { cls: "bi-underline-none", label: "无线", swatch: "#b5b8bc" }
  ];
  var styleIdx = 0;
  var styleBtn = document.getElementById("bi-underline-toggle");
  var styleLabel = document.getElementById("bi-underline-label");
  var styleSwatch = document.getElementById("bi-underline-swatch");
  if (styleBtn) {
    styleBtn.addEventListener("click", function () {
      styleIdx = (styleIdx + 1) % styles.length;
      document.body.classList.remove("bi-underline-soft", "bi-underline-none");
      var cur = styles[styleIdx];
      if (cur.cls) document.body.classList.add(cur.cls);
      if (styleLabel) styleLabel.textContent = cur.label;
      if (styleSwatch) styleSwatch.style.background = cur.swatch;
    });
  }
})();

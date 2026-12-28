(function () {
  "use strict";
  var $ = function (id) { return document.getElementById(id); };
  var state = { index: null, page: null, result: null, view: "hi" };
  var METHOD = {
    masked: "masked translation",
    spanwise: "span-by-span fallback",
    copied: "copied (nothing to translate)",
  };

  // Split "text $x$ text $$y$$" and render math with KaTeX (strict, no HTML, no throw).
  function renderRich(el, text) {
    el.textContent = "";
    if (!text) return;
    var re = /(\$\$[\s\S]+?\$\$|\$[^$]+?\$)/g, last = 0, m;
    while ((m = re.exec(text))) {
      if (m.index > last) el.appendChild(document.createTextNode(text.slice(last, m.index)));
      var display = m[0].slice(0, 2) === "$$";
      var tex = m[0].slice(display ? 2 : 1, display ? -2 : -1);
      var span = document.createElement("span");
      try { katex.render(tex, span, { throwOnError: false, displayMode: display, strict: "ignore", trust: false }); }
      catch (e) { span.textContent = m[0]; }
      el.appendChild(span);
      last = re.lastIndex;
    }
    if (last < text.length) el.appendChild(document.createTextNode(text.slice(last)));
  }

  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }

  function highlight(id, scroll) {
    document.querySelectorAll(".on").forEach(function (n) { n.classList.remove("on"); });
    if (!id) return;
    var r = document.querySelector('rect[data-id="' + id + '"]');
    var b = document.querySelector('.blk[data-id="' + id + '"]');
    if (r) r.classList.add("on");
    if (b) {
      b.classList.add("on");
      if (scroll) b.scrollIntoView({ block: "center", behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
    }
  }

  function renderBlocks() {
    var res = state.result, base = "recorded/" + state.page.id + "/", list = $("blocks");
    list.textContent = "";
    list.className = "blocks" + (state.view === "bi" ? " bi" : "");
    res.blocks.slice().sort(function (a, b) { return a.order - b.order; }).forEach(function (b) {
      var li = el("li", "blk");
      li.dataset.id = b.block_id;
      li.tabIndex = 0;
      var head = el("div", "blk__head");
      head.appendChild(el("span", null, "#" + b.order));
      head.appendChild(el("span", "tag", b.type));
      if (b.translation_method) head.appendChild(el("span", "tag", METHOD[b.translation_method] || b.translation_method));
      if (typeof b.confidence === "number") head.appendChild(el("span", null, "conf " + b.confidence.toFixed(2)));
      if (b.warnings && b.warnings.length) head.appendChild(el("span", "tag tag--warn", b.warnings.length + " warning" + (b.warnings.length > 1 ? "s" : "")));
      li.appendChild(head);

      if (b.type === "equation") {
        var eq = el("div", "eq"), m = el("span");
        try { katex.render(b.latex || "", m, { throwOnError: false, displayMode: true, strict: "ignore" }); }
        catch (e) { m.textContent = b.latex; }
        eq.appendChild(m);
        if (b.equation_number) eq.appendChild(el("span", "num", "(" + b.equation_number + ")"));
        li.appendChild(eq);
      } else if (b.type === "text") {
        if (state.view !== "en") {
          var hi = el("p", "hi");
          hi.lang = "hi";
          renderRich(hi, b.translated_text || "");
          li.appendChild(hi);
        }
        if (state.view !== "hi") {
          var en = el("p", "en");
          renderRich(en, b.source_text || "");
          li.appendChild(en);
        }
      } else {
        var src = b.asset_url || b.source_asset;
        if (src) {
          var f = el("div", "fig"), img = el("img");
          img.src = base + src;
          img.alt = b.type + " crop from the original page (block " + b.order + ")";
          img.loading = "lazy";
          f.appendChild(img);
          li.appendChild(f);
        }
      }
      (b.warnings || []).forEach(function (w) { li.appendChild(el("p", "warn", "⚠ " + w)); });
      li.addEventListener("mouseenter", function () { highlight(b.block_id, false); });
      li.addEventListener("focus", function () { highlight(b.block_id, false); });
      list.appendChild(li);
    });
  }

  function renderOverlay() {
    var res = state.result, svg = $("overlay"), NS = "http://www.w3.org/2000/svg";
    svg.setAttribute("viewBox", "0 0 " + res.image_width + " " + res.image_height);
    svg.setAttribute("preserveAspectRatio", "none");
    svg.textContent = "";
    res.blocks.forEach(function (b) {
      var x = b.bbox[0], y = b.bbox[1], r = document.createElementNS(NS, "rect");
      r.setAttribute("x", x); r.setAttribute("y", y);
      r.setAttribute("width", Math.max(1, b.bbox[2] - x)); r.setAttribute("height", Math.max(1, b.bbox[3] - y));
      r.setAttribute("rx", 3);
      r.dataset.id = b.block_id;
      r.addEventListener("mouseenter", function () { highlight(b.block_id, false); });
      r.addEventListener("click", function () { highlight(b.block_id, true); });
      svg.appendChild(r);
    });
  }

  function renderProv() {
    var res = state.result, idx = state.index, body = $("provbody"), mv = res.model_versions || {}, mt = res.metrics || {};
    var rows = [
      ["run", idx.run + " (" + (mv.device || "?") + ")"],
      ["task", res.task_id + " · status " + res.status],
      ["page", state.page.licence],
      ["result.json sha256", state.page.result_sha256],
      ["techdoc", mv.techdoc], ["paddle / paddleocr", (mv.paddle || "?") + " / " + (mv.paddleocr || "?")],
      ["translator", mv.translation ? mv.translation.model + " @ " + String(mv.translation.revision || "").slice(0, 7) + " (beams " + mv.translation.num_beams + ")" : null],
      ["parse time", typeof mt.parse_combined_sec === "number" ? mt.parse_combined_sec.toFixed(1) + " s (Kaggle CPU)" : "not recorded"],
      ["translate time", typeof mt.translation_sec === "number" ? mt.translation_sec.toFixed(1) + " s (Kaggle CPU)" : "not recorded"],
      ["total latency", typeof mt.total_latency_sec === "number" ? mt.total_latency_sec.toFixed(1) + " s, excluding model init and transfers" : "not recorded"],
    ];
    var dl = el("dl");
    rows.forEach(function (r) {
      if (r[1] == null) return;
      dl.appendChild(el("dt", null, r[0]));
      dl.appendChild(el("dd", null, String(r[1])));
    });
    dl.appendChild(el("dt", null, "page warnings"));
    var dd = el("dd");
    if (res.warnings && res.warnings.length) {
      var ul = el("ul");
      res.warnings.forEach(function (w) { ul.appendChild(el("li", null, w)); });
      dd.appendChild(ul);
    } else dd.textContent = "none";
    dl.appendChild(dd);
    body.textContent = "";
    body.appendChild(dl);
  }

  function load(id) {
    var page = state.index.pages.filter(function (p) { return p.id === id; })[0];
    state.page = page;
    $("blocks").innerHTML = '<li><div class="skel"></div><div class="skel"></div><div class="skel" style="width:60%"></div></li>';
    $("meta").textContent = "Loading recorded result…";
    var base = "recorded/" + id + "/";
    $("pageimg").src = base + "original.png";
    $("pageimg").alt = "Original English page: " + page.label;
    fetch(base + "result.json").then(function (r) {
      if (!r.ok) throw new Error("HTTP " + r.status);
      return r.json();
    }).then(function (res) {
      state.result = res;
      var counts = {};
      res.blocks.forEach(function (b) { counts[b.type] = (counts[b.type] || 0) + 1; });
      $("meta").textContent = page.licence + " · " + res.blocks.length + " blocks (" +
        Object.keys(counts).map(function (k) { return counts[k] + " " + k; }).join(", ") + ") · pipeline status: " + res.status;
      renderOverlay();
      renderBlocks();
      renderProv();
      history.replaceState(null, "", "#" + id);
    }).catch(function (e) {
      $("blocks").innerHTML = "";
      $("blocks").appendChild(el("li", "err", "Could not load this recorded result (" + e.message + ")."));
      $("meta").textContent = "";
    });
  }

  document.querySelector(".seg").addEventListener("click", function (e) {
    var b = e.target.closest("[data-view]");
    if (!b) return;
    state.view = b.dataset.view;
    document.querySelectorAll(".seg button").forEach(function (x) { x.setAttribute("aria-pressed", String(x === b)); });
    if (state.result) renderBlocks();
  });
  $("page").addEventListener("change", function (e) { load(e.target.value); });

  fetch("recorded/index.json").then(function (r) { return r.json(); }).then(function (idx) {
    state.index = idx;
    var sel = $("page");
    idx.pages.forEach(function (p) {
      var o = el("option", null, p.label);
      o.value = p.id;
      sel.appendChild(o);
    });
    var want = location.hash.slice(1);
    var first = idx.pages.some(function (p) { return p.id === want; }) ? want : idx.pages[0].id;
    sel.value = first;
    load(first);
  }).catch(function (e) {
    $("blocks").appendChild(el("li", "err", "Could not load the list of recorded pages (" + e.message + ")."));
  });
})();

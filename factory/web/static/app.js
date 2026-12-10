// Live log over SSE + the pipeline editor. Everything else is plain forms and htmx polling.
(function () {
  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"]/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c];
    });
  }

  function line(e) {
    var t = (e.ts || "").slice(11, 19);
    var icon = e.agent ? '<img src="/agents/' + esc(e.agent) + '/icon.svg" width="18" height="18" alt="">' : "<span></span>";
    var task = e.task_id ? ' <a class="link" href="/tasks/' + e.task_id + '">#' + e.task_id + "</a>" : "";
    var div = document.createElement("div");
    div.className = "ln lv-" + esc(e.level || "info");
    div.innerHTML = "<time>" + esc(t) + "</time>" + icon + "<span>" + esc(e.message) + task + "</span>";
    return div;
  }

  function stream(box) {
    var after = box.dataset.after || 0;
    var taskFilter = box.dataset.task;
    var src = new EventSource("/events?after=" + after);
    src.addEventListener("log", function (ev) {
      var e = JSON.parse(ev.data);
      if (taskFilter && String(e.task_id) !== taskFilter) return;
      var stick = box.scrollTop + box.clientHeight >= box.scrollHeight - 30;
      box.appendChild(line(e));
      while (box.children.length > 1500) box.removeChild(box.firstChild);
      if (stick) box.scrollTop = box.scrollHeight;
    });
  }

  function pipelineEditor(form) {
    var msg = document.getElementById("pipe-msg");
    form.addEventListener("submit", function (ev) {
      ev.preventDefault();
      var roles = [];
      form.querySelectorAll("[data-role]").forEach(function (row) {
        var r = { role: row.dataset.role };
        row.querySelectorAll("[data-k]").forEach(function (el) {
          var k = el.dataset.k;
          if (k === "sources") {
            r.sources = r.sources || [];
            if (el.checked) r.sources.push(el.value);
          } else if (el.type === "checkbox") {
            r[k] = el.checked;
          } else {
            r[k] = el.value;
          }
        });
        roles.push(r);
      });
      var val = function (n) { var el = form.elements[n]; return el ? (el.type === "checkbox" ? el.checked : el.value) : undefined; };
      var body = {
        rounds: val("rounds"),
        roles: roles,
        gates: { enabled: val("gates_enabled") },
        ship: { enabled: val("ship_enabled"), repo: val("ship_repo"), auto_merge: val("ship_auto_merge"), push: val("ship_push") },
        publish: { enabled: val("publish_enabled"), owner: val("publish_owner"), private: val("publish_private") }
      };
      msg.className = "flash"; msg.textContent = "Saving…";
      fetch("/pipeline", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })
        .then(function (r) { return r.json(); })
        .then(function (j) {
          msg.className = "flash " + (j.ok ? "ok" : "err");
          msg.textContent = j.ok ? "Saved. The next job uses this pipeline." : j.error;
        })
        .catch(function (err) { msg.className = "flash err"; msg.textContent = "Could not save: " + err; });
    });
  }

  // Polled chat threads and live transcripts are re-rendered every couple of seconds. Keep each one pinned to the
  // bottom while the reader is at the bottom, and keep their place when they've scrolled up to read.
  var scrollState = {};
  var forceBottom = false;
  function atBottom(el) { return el.scrollTop + el.clientHeight >= el.scrollHeight - 40; }
  document.addEventListener("htmx:beforeSwap", function () {
    document.querySelectorAll("[data-stick][id]").forEach(function (el) {
      scrollState[el.id] = { stick: atBottom(el), top: el.scrollTop };
    });
  });
  document.addEventListener("htmx:afterSettle", function () {
    document.querySelectorAll("[data-stick][id]").forEach(function (el) {
      var s = scrollState[el.id];
      if (forceBottom || !s || s.stick) el.scrollTop = el.scrollHeight;
      else el.scrollTop = s.top;
    });
    forceBottom = false;
  });

  function composer(form) {
    var ta = form.querySelector("textarea");
    var grow = function () { ta.style.height = "auto"; ta.style.height = Math.min(ta.scrollHeight, 220) + "px"; };
    ta.addEventListener("input", grow);
    ta.addEventListener("keydown", function (ev) {
      if (ev.key === "Enter" && !ev.shiftKey && !ev.isComposing) {
        ev.preventDefault();
        if (ta.value.trim()) form.requestSubmit();
      }
    });
    form.addEventListener("submit", function () { forceBottom = true; });
    form.addEventListener("htmx:afterRequest", function () { grow(); ta.focus(); });
    ta.focus();
  }

  document.addEventListener("DOMContentLoaded", function () {
    document.querySelectorAll("[data-stick]").forEach(function (el) { el.scrollTop = el.scrollHeight; });
    document.querySelectorAll("form.composer").forEach(composer);
    document.querySelectorAll(".log[data-sse]").forEach(function (box) {
      box.scrollTop = box.scrollHeight;
      stream(box);
    });
    var pf = document.getElementById("pipeline-form");
    if (pf) pipelineEditor(pf);
    document.querySelectorAll("[data-goal-toggle]").forEach(function (sel) {
      var sync = function () {
        document.querySelectorAll("[data-only]").forEach(function (el) {
          el.hidden = el.dataset.only !== sel.value;
        });
      };
      sel.addEventListener("change", sync);
      sync();
    });
  });
})();

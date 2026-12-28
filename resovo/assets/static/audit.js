(function () {
  "use strict";

  var DEEP_TIMEOUT_MS = 2600;
  var state = { presets: [], templates: [], currentAudit: null, replayTimer: null, deepAbort: null };

  function byId(id) { return document.getElementById(id); }
  function clearEl(el) { while (el.firstChild) el.removeChild(el.firstChild); }
  function makeEl(tag, cls, txt) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (txt !== undefined && txt !== null) n.textContent = String(txt);
    return n;
  }

  async function postJson(url, body, signal) {
    var resp = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body || {}),
      signal: signal
    });
    var data = await resp.json();
    if (!resp.ok) throw new Error(data.error || ("HTTP " + resp.status));
    return data;
  }

  function renderPresets() {
    var strip = byId("presetStrip");
    clearEl(strip);
    state.presets.forEach(function (p) {
      var btn = makeEl("button", "preset-chip");
      btn.type = "button";
      btn.dataset.presetId = p.preset_id;
      btn.appendChild(makeEl("strong", "", p.title));
      btn.appendChild(makeEl("small", "", p.tag + " · " + p.study_name));
      btn.addEventListener("click", function () { runAudit({ preset_id: p.preset_id }); });
      strip.appendChild(btn);
    });
  }

  function renderTemplates() {
    var sel = byId("tplSelect");
    clearEl(sel);
    state.templates.forEach(function (t) {
      var opt = makeEl("option", "", t.label);
      opt.value = t.template_id;
      sel.appendChild(opt);
    });
    if (state.templates.length > 0) applyTemplate(state.templates[0].template_id);
  }

  function applyTemplate(tplId) {
    var tpl = state.templates.find(function (t) { return t.template_id === tplId; });
    if (!tpl) return;
    byId("tplSubject").value = tpl.subject;
    byId("tplBody").value = tpl.body;
    if (state.currentAudit) refreshOutreach(true);
  }

  function renderCheckNode(c) {
    var details = makeEl("details", "term-item");
    if (c.auto_expand || c.status === "bad") details.open = true;
    var summary = makeEl("summary");
    var left = makeEl("span");
    var tagCls = c.status === "ok" ? "tag-ok" : (c.status === "warn" ? "tag-warn" : "tag-bad");
    var tagTxt = c.status === "ok" ? " OK " : (c.status === "warn" ? "WARN" : "BAD ");
    left.appendChild(makeEl("span", "term-tag " + tagCls, tagTxt));
    left.appendChild(document.createTextNode(c.label + " — " + c.summary));
    var right = makeEl("span", "muted", c.points + "/" + c.weight + " pts · " + c.elapsed_ms + "ms");
    summary.appendChild(left);
    summary.appendChild(right);
    details.appendChild(summary);

    var body = makeEl("div", "term-detail" + (c.status === "bad" ? " bad-box" : ""));
    body.appendChild(makeEl("div", "", c.detail));
    body.appendChild(makeEl("div", "term-fix", "补证动作：" + c.fix_action));
    details.appendChild(body);
    return details;
  }

  function replayChecks(report, instant) {
    if (state.replayTimer) clearInterval(state.replayTimer);
    var rows = byId("terminalRows");
    clearEl(rows);
    byId("termMeta").textContent =
      "$ resovo audit --target " + report.study_name + " (" + report.source_mode + ", " + report.deterministic_ms + "ms)";
    var checks = report.checks || [];
    var reduced = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (instant || reduced) {
      checks.forEach(function (c) { rows.appendChild(renderCheckNode(c)); });
      return;
    }
    var i = 0;
    state.replayTimer = setInterval(function () {
      if (i >= checks.length) {
        clearInterval(state.replayTimer);
        state.replayTimer = null;
        return;
      }
      rows.appendChild(renderCheckNode(checks[i]));
      i += 1;
    }, 85);
  }

  async function runDeepReviewRace(report) {
    if (state.deepAbort) state.deepAbort.abort();
    var ctrl = new AbortController();
    state.deepAbort = ctrl;
    var pill = byId("deepReviewPill");
    var body = byId("deepReviewBody");
    pill.className = "pill pill-neutral";
    pill.textContent = "竞速中 (上限 2.6s)...";
    body.textContent = "确定性证据门禁分已就绪；后台并发拉取定性深审...";

    var tid = null;
    var timeoutP = new Promise(function (resolve) {
      tid = setTimeout(function () {
        ctrl.abort();
        resolve({
          status: "client_timeout_fallback",
          verdict: "UNCHECKED",
          elapsed_ms: DEEP_TIMEOUT_MS,
          headline: "超过 2.6s 竞速上限，已降级为确定性门禁结论",
          notes: ["请优先按上方自动展开的 BAD 项补证；可随时重试。"]
        });
      }, DEEP_TIMEOUT_MS);
    });
    var fetchP = postJson("/api/audit/deep-review", { audit_id: report.audit_id, timeout_ms: DEEP_TIMEOUT_MS }, ctrl.signal)
      .catch(function (err) {
        return { status: "fallback", verdict: "UNCHECKED", elapsed_ms: 0, headline: "异步深审已降级", notes: [String(err)] };
      });
    var res = await Promise.race([fetchP, timeoutP]);
    if (tid) clearTimeout(tid);
    pill.className = "pill " + (res.status === "completed" ? "pill-ok" : "pill-warn");
    pill.textContent = res.verdict + " · " + (res.elapsed_ms || 0) + "ms";
    clearEl(body);
    body.appendChild(makeEl("div", "", res.headline));
    var ul = makeEl("ul");
    (res.notes || []).forEach(function (n) { ul.appendChild(makeEl("li", "", n)); });
    body.appendChild(ul);
  }

  async function refreshOutreach(useDefaults) {
    if (!state.currentAudit) return;
    var payload = {
      audit_id: state.currentAudit.audit_id,
      template_id: byId("tplSelect").value || "coauthor_memo_zh",
      recipient_name: byId("recipientName").value.trim() || "合著者",
      sender_name: byId("senderName").value.trim() || "Roy · OVO Lab",
      audit_url: byId("auditShareUrl").value.trim() || "https://roy-tong.github.io/ovo/resovo-check/"
    };
    if (!useDefaults) {
      payload.custom_subject = byId("tplSubject").value;
      payload.custom_body = byId("tplBody").value;
    }
    var draft = await postJson("/api/audit/outreach", payload);
    byId("outreachSubjectPreview").textContent = "Subject: " + draft.rendered_subject;
    byId("outreachBodyPreview").textContent = draft.rendered_body;
    var guard = byId("outreachGuardPill");
    if (draft.guard_warnings && draft.guard_warnings.length > 0) {
      guard.className = "pill pill-warn";
      guard.textContent = "越界提示 · DRAFT ONLY";
      byId("outreachWarnings").textContent = draft.guard_warnings.join("；");
    } else {
      guard.className = "pill pill-ok";
      guard.textContent = "DRAFT ONLY · " + draft.char_count + " 字符";
      byId("outreachWarnings").textContent = "已绑定真实证据缺口；仅生成草稿，绝不自动外发。";
    }
  }

  async function runAudit(params) {
    document.querySelectorAll(".preset-chip").forEach(function (b) {
      b.classList.toggle("active", Boolean(params.preset_id && b.dataset.presetId === params.preset_id));
    });
    var report = await postJson("/api/audit/run", params);
    state.currentAudit = report;
    byId("resultSection").classList.remove("hidden");

    var banner = byId("launchBanner");
    banner.className = "alert " + (report.pre_decision_warning ? "alert-bad" : "alert-ok");
    byId("launchBannerText").textContent = report.launch_banner;
    byId("toSandboxLink").href = "/studies/new?score=" + encodeURIComponent(report.score);

    var grid = byId("kpiGrid");
    clearEl(grid);
    [
      { cls: report.score < 75 ? "bad" : "ok", l: "确定性证据分", v: report.score + " / 100", s: report.score < 75 ? "低于 75 准入警戒线" : "达到 ≥ 75 门槛" },
      { cls: report.counts.bad > 0 ? "bad" : "ok", l: "标红阻塞项 (BAD)", v: String(report.counts.bad), s: "WARN " + report.counts.warn + " · OK " + report.counts.ok },
      { cls: "ok", l: "服务端确定性耗时", v: report.deterministic_ms + " ms", s: "Verdict: " + report.verdict },
      { cls: "", l: "研究模式", v: report.mode, s: report.source_mode }
    ].forEach(function (k) {
      var box = makeEl("div", "kpi " + k.cls);
      box.appendChild(makeEl("div", "kpi-label", k.l));
      box.appendChild(makeEl("div", "kpi-val", k.v));
      box.appendChild(makeEl("div", "kpi-sub", k.s));
      grid.appendChild(box);
    });

    replayChecks(report, false);
    runDeepReviewRace(report);
    refreshOutreach(false);
  }

  async function init() {
    var resp = await fetch("/api/audit/presets");
    var data = await resp.json();
    state.presets = data.presets || [];
    state.templates = data.outreach_templates || [];
    DEEP_TIMEOUT_MS = Number(data.deep_review_timeout_ms) || 2600;
    renderPresets();
    renderTemplates();

    var pSel = byId("projectSelect");
    (data.projects || []).forEach(function (proj) {
      var opt = makeEl("option", "", "本机项目：" + proj.project_id + " — " + (proj.title || ""));
      opt.value = proj.project_id;
      pSel.appendChild(opt);
    });

    byId("draftAuditForm").addEventListener("submit", function (ev) {
      ev.preventDefault();
      var pid = byId("projectSelect").value;
      if (pid) {
        runAudit({ project_id: pid, mode: byId("studyMode").value });
        return;
      }
      var txt = byId("draftText").value.trim();
      if (!txt) return;
      runAudit({ text: txt, study_name: byId("studyName").value.trim() || undefined, mode: byId("studyMode").value });
    });

    byId("skipReplayBtn").addEventListener("click", function () {
      if (state.currentAudit) replayChecks(state.currentAudit, true);
    });
    byId("retryDeepBtn").addEventListener("click", function () {
      if (state.currentAudit) runDeepReviewRace(state.currentAudit);
    });
    byId("tplSelect").addEventListener("change", function (ev) { applyTemplate(ev.target.value); });
    ["recipientName", "senderName", "auditShareUrl", "tplSubject", "tplBody"].forEach(function (id) {
      byId(id).addEventListener("input", function () { refreshOutreach(false); });
    });
    byId("copyOutreachBtn").addEventListener("click", async function () {
      var txt = byId("outreachSubjectPreview").textContent + "\n\n" + byId("outreachBodyPreview").textContent;
      try {
        await navigator.clipboard.writeText(txt);
        byId("copyHint").textContent = "已复制评审/外联草稿";
      } catch (_e) {
        byId("copyHint").textContent = "请从右侧预览区手动复制";
      }
      setTimeout(function () { byId("copyHint").textContent = ""; }, 2200);
    });

    if (state.presets.length > 0) runAudit({ preset_id: state.presets[0].preset_id });
  }

  document.addEventListener("DOMContentLoaded", init);
})();

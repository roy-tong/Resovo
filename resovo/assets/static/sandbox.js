(function () {
  "use strict";

  var currentCurve = "ramp";
  var timer = null;

  function byId(id) { return document.getElementById(id); }
  function clearEl(el) { while (el.firstChild) el.removeChild(el.firstChild); }
  function makeEl(tag, cls, txt) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (txt !== undefined && txt !== null) n.textContent = String(txt);
    return n;
  }

  function renderChart(schedule) {
    var svg = byId("quotaChart");
    clearEl(svg);
    var NS = "http://www.w3.org/2000/svg";
    var W = 680; var H = 210; var pL = 46; var pR = 14; var pT = 18; var pB = 28;
    var pW = W - pL - pR; var pH = H - pT - pB;
    var maxQ = 1;
    schedule.forEach(function (d) { if (d.committed_quota > maxQ) maxQ = d.committed_quota; });

    [0, 0.5, 1].forEach(function (f) {
      var y = pT + pH * (1 - f);
      var ln = document.createElementNS(NS, "line");
      ln.setAttribute("x1", String(pL)); ln.setAttribute("x2", String(W - pR));
      ln.setAttribute("y1", y.toFixed(1)); ln.setAttribute("y2", y.toFixed(1));
      ln.setAttribute("stroke", "#e5dfd6");
      svg.appendChild(ln);
      var lbl = document.createElementNS(NS, "text");
      lbl.setAttribute("x", String(pL - 6)); lbl.setAttribute("y", (y + 4).toFixed(1));
      lbl.setAttribute("text-anchor", "end"); lbl.setAttribute("font-size", "10"); lbl.setAttribute("fill", "#625c55");
      lbl.textContent = String(Math.round(maxQ * f));
      svg.appendChild(lbl);
    });

    var count = Math.max(1, schedule.length);
    var step = pW / count;
    var bW = Math.max(4, Math.min(34, step * 0.72));
    schedule.forEach(function (d, idx) {
      var h = (d.committed_quota / maxQ) * pH;
      var x = pL + idx * step + (step - bW) / 2;
      var y = pT + pH - h;
      var rect = document.createElementNS(NS, "rect");
      rect.setAttribute("x", x.toFixed(1)); rect.setAttribute("y", y.toFixed(1));
      rect.setAttribute("width", bW.toFixed(1)); rect.setAttribute("height", Math.max(1, h).toFixed(1));
      rect.setAttribute("rx", "2"); rect.setAttribute("fill", "#274c77");
      svg.appendChild(rect);
      if (count <= 15 || idx === 0 || idx === count - 1 || (idx + 1) % 5 === 0) {
        var tx = document.createElementNS(NS, "text");
        tx.setAttribute("x", (x + bW / 2).toFixed(1)); tx.setAttribute("y", String(H - 8));
        tx.setAttribute("text-anchor", "middle"); tx.setAttribute("font-size", "10"); tx.setAttribute("fill", "#625c55");
        tx.textContent = "D" + d.day_index;
        svg.appendChild(tx);
      }
    });
  }

  function renderPlan(plan) {
    var kpiRow = byId("kpiRow");
    clearEl(kpiRow);
    var tracks = Object.keys(plan.track_allocations || {});
    [
      { cls: "ok", l: "确定总配额（零漂移）", v: String(plan.committed_total_quota), s: plan.exact_sum_verified ? "Hamilton 逐日求和严丝合缝" : "ERR" },
      { cls: "", l: "日均配额 · " + plan.days + " 天", v: String(plan.average_daily_quota), s: plan.unit_kind + " · " + plan.shape.toUpperCase() },
      { cls: (plan.rollovers && plan.rollovers.length > 0) ? "warn" : "ok", l: "生效研究线", v: String(tracks.length), s: tracks.map(function (t) { return t + ": " + plan.track_allocations[t]; }).join(" · ") },
      { cls: plan.verdict === "PASS" ? "ok" : "warn", l: "规划状态", v: plan.verdict, s: "最小门槛 " + plan.min_track_quota }
    ].forEach(function (k) {
      var box = makeEl("div", "kpi " + k.cls);
      box.appendChild(makeEl("div", "kpi-label", k.l));
      box.appendChild(makeEl("div", "kpi-val", k.v));
      box.appendChild(makeEl("div", "kpi-sub", k.s));
      kpiRow.appendChild(box);
    });

    var warnBox = byId("readinessWarnBox");
    if (plan.readiness_gate && plan.readiness_gate.pre_decision_warning) {
      warnBox.classList.remove("hidden");
      byId("readinessWarnText").textContent = plan.readiness_gate.warning;
    } else {
      warnBox.classList.add("hidden");
    }

    var rollBox = byId("rolloverAlert");
    if (plan.rollovers && plan.rollovers.length > 0) {
      rollBox.classList.remove("hidden");
      rollBox.textContent = plan.rollovers.map(function (r) {
        return "防碎片化自动并回：次课题 " + r.from_track + " 原分配 " + r.attempted_quota +
          "，低于最小有效样本/复算门槛 " + r.required_min_quota + "，已全额并回主课题 " + r.to_track + "。";
      }).join(" ");
    } else {
      rollBox.classList.add("hidden");
    }

    renderChart(plan.schedule || []);
    byId("chartMeta").textContent = "Hamilton 最大余数法 · " + plan.start_date + " ~ " + plan.end_date + " · " + plan.shape_description;
    byId("chartSumBadge").textContent = plan.exact_sum_verified ? "EXACT SUM · 0 DRIFT" : "DRIFT";

    byId("approxVal").textContent = plan.estimated_closures.display_range + " 条潜在可闭环主张";
    byId("honestNote").textContent = plan.estimated_closures.framing_note;

    var tb = byId("scheduleTbody");
    clearEl(tb);
    (plan.schedule || []).forEach(function (row) {
      var tr = makeEl("tr");
      tr.appendChild(makeEl("td", "", "Day " + row.day_index));
      tr.appendChild(makeEl("td", "", row.date));
      tr.appendChild(makeEl("td", "", String(row.committed_quota)));
      tr.appendChild(makeEl("td", "", String(row.cumulative_quota)));
      tr.appendChild(makeEl("td", "", Object.keys(row.track_quota || {}).map(function (t) {
        return t + ": " + row.track_quota[t];
      }).join(" / ")));
      tb.appendChild(tr);
    });
  }

  async function simulate() {
    var quota = Number(byId("quotaRange").value || 120);
    var days = Number(byId("daysRange").value || 14);
    var floor = Number(byId("minFloorRange").value || 25);
    var secShare = Number(byId("secShareRange").value || 0);
    var scoreRaw = byId("scoreInput").value.trim();

    byId("quotaOut").textContent = String(quota);
    byId("daysOut").textContent = days + " 天";
    byId("curveOut").textContent = currentCurve;
    byId("minFloorOut").textContent = String(floor);
    byId("secShareOut").textContent = secShare + "%";
    byId("scoreOut").textContent = scoreRaw ? (scoreRaw + " / 100") : "自动读取";

    var payload = {
      total_quota: quota,
      days: days,
      shape: currentCurve,
      unit_kind: byId("unitKind").value,
      min_track_quota: floor,
      secondary_tracks: secShare > 0 ? [{ track: byId("secTrack").value, share_pct: secShare }] : []
    };
    if (scoreRaw !== "") payload.readiness_score = Number(scoreRaw);

    var resp = await fetch("/api/studies/simulate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload)
    });
    var data = await resp.json();
    if (resp.ok) renderPlan(data);
  }

  function debounced() {
    clearTimeout(timer);
    timer = setTimeout(simulate, 60);
  }

  function init() {
    var qs = new URLSearchParams(window.location.search);
    if (qs.get("score")) byId("scoreInput").value = qs.get("score");
    document.querySelectorAll(".seg-btn").forEach(function (btn) {
      btn.addEventListener("click", function () {
        currentCurve = btn.dataset.curve;
        document.querySelectorAll(".seg-btn").forEach(function (b) { b.classList.toggle("active", b === btn); });
        simulate();
      });
    });
    ["unitKind", "quotaRange", "daysRange", "minFloorRange", "secTrack", "secShareRange", "scoreInput"].forEach(function (id) {
      byId(id).addEventListener("input", debounced);
      byId(id).addEventListener("change", debounced);
    });
    simulate();
  }

  document.addEventListener("DOMContentLoaded", init);
})();

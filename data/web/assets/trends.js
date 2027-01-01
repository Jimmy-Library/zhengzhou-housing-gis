(function () {
  const Z = window.ZZ;
  const $ = s => document.querySelector(s);
  const boot = Z.boot || {};
  const URBAN = ["金水区", "二七区", "中原区", "管城回族区", "惠济区", "上街区", "郑东新区", "高新区", "经开区", "航空港区"];
  const state = { live: !Z.isFile, months: 12, district: "郑东新区", trends: [], districts: [], districtMap: {}, charts: {} };

  function citySeries(scope) {
    return state.trends.filter(x => x.scope === scope && x.metric === "reference_price").sort((a, b) => a.period.localeCompare(b.period));
  }
  function latestOf(scope) {
    const s = citySeries(scope);
    if (!s.length) return null;
    const last = s[s.length - 1], prev = s[s.length - 2];
    return { period: last.period, value: last.value, mom: prev ? (last.value / prev.value - 1) * 100 : null };
  }
  function baseChartOptions() {
    return {
      responsive: true, maintainAspectRatio: false, animation: { duration: 450 },
      interaction: { mode: "index", intersect: false },
      plugins: {
        legend: { labels: { usePointStyle: true, boxWidth: 8, color: "#334155", font: { family: '"Noto Sans SC","Microsoft YaHei",sans-serif', size: 11 } } },
        tooltip: { backgroundColor: "#1f2d3d", titleFont: { family: '"Noto Sans SC","Microsoft YaHei",sans-serif', size: 12.5, weight: 600 }, bodyFont: { size: 11 }, padding: 10, cornerRadius: 6 }
      },
      scales: {
        x: { grid: { display: false }, ticks: { color: "#64748b", maxRotation: 0, autoSkip: true, maxTicksLimit: 9, font: { size: 10 } }, border: { color: "#dfe5ec" } },
        y: { grid: { color: "rgba(15,23,42,.07)" }, ticks: { color: "#64748b", font: { size: 10 }, callback: v => Z.fmtInt(v) }, border: { display: false } }
      }
    };
  }
  function renderTrendChart() {
    const city = citySeries("郑州市");
    const district = citySeries(state.district);
    const labels = city.slice(-state.months).map(x => x.period.replace(/^20/, ""));
    const cityVals = city.slice(-state.months).map(x => x.value);
    const distMap = new Map(district.map(x => [x.period, x.value]));
    const distVals = city.slice(-state.months).map(x => distMap.get(x.period) ?? null);
    const cfg = baseChartOptions();
    cfg.plugins.tooltip.callbacks = { label: ctx => ` ${ctx.dataset.label}：${ctx.parsed.y == null ? "—" : Z.fmtInt(ctx.parsed.y) + " 元/㎡"}` };
    cfg.scales.y.title = { display: true, text: "元/㎡", color: "#64748b", font: { size: 10 } };
    if (state.charts.trend) state.charts.trend.destroy();
    state.charts.trend = new Chart($("#trend-chart"), {
      type: "line",
      data: { labels, datasets: [
        { label: "郑州市", data: cityVals, borderColor: "#1f3a5f", backgroundColor: "rgba(31,58,95,.07)", fill: true, tension: .32, pointRadius: 2.2, pointHoverRadius: 5, borderWidth: 2.2, spanGaps: true },
        { label: state.district, data: distVals, borderColor: "#b4532f", backgroundColor: "transparent", fill: false, tension: .3, pointRadius: 2, pointHoverRadius: 4.5, borderWidth: 2, borderDash: [6, 4], spanGaps: true }
      ]},
      options: cfg
    });
  }
  function renderDistrictChart() {
    const rows = URBAN.map(d => ({ name: d, latest: latestOf(d) })).filter(x => x.latest && x.latest.value != null).sort((a, b) => a.latest.value - b.latest.value);
    if (state.charts.bar) state.charts.bar.destroy();
    const cfg = baseChartOptions();
    cfg.indexAxis = "y";
    cfg.plugins.legend.display = false;
    cfg.plugins.tooltip.callbacks = { label: ctx => ` ${Z.fmtInt(ctx.parsed.x)} 元/㎡ · 环比 ${Z.fmtPct(ctx.dataset.moms[ctx.dataIndex])}` };
    cfg.scales.x.grid.color = "rgba(15,23,42,.07)";
    cfg.scales.x.ticks.callback = v => (v / 1000) + "k";
    cfg.scales.y.grid.display = false;
    cfg.scales.y.ticks.font = { size: 11 };
    cfg.scales.y.ticks.callback = (value, index) => rows[index] ? rows[index].name.replace("回族", "") : value;
    const colors = rows.map(x => x.latest.value >= 16000 ? "#b4532f" : x.latest.value >= 10000 ? "#9a7a48" : "#2f5f8a");
    state.charts.bar = new Chart($("#district-chart"), {
      type: "bar",
      data: { labels: rows.map(x => x.name.replace("回族", "")), datasets: [{ data: rows.map(x => x.latest.value), backgroundColor: colors, borderRadius: 4, barThickness: 15, moms: rows.map(x => x.latest.mom) }] },
      options: cfg
    });
  }
  async function loadDistribution() {
    const district = $("#dist-district").value;
    let items = [], total = 0;
    if (state.live) {
      try {
        const params = district ? { district } : {};
        const data = await Z.apiGet("/api/stats/price_distribution", params);
        items = data.items || []; total = data.total || 0;
      } catch (e) { state.live = false; }
    }
    if (!state.live) {
      const buckets = new Map();
      (boot.samples || []).filter(x => x.unit_price >= 1000 && x.unit_price <= 300000
        && !["suspect", "low"].includes(x.price_quality || (x.extra && x.extra.price_quality))
        && (!district || x.district === district)).forEach(x => {
        const b = Math.floor(x.unit_price / 2000) * 2000; buckets.set(b, (buckets.get(b) || 0) + 1);
      });
      items = [...buckets.entries()].sort((a, b) => a[0] - b[0]).map(x => ({ bucket: x[0], n: x[1] }));
      total = items.reduce((a, b) => a + b.n, 0);
    }
    $("#kpi-samples").textContent = Z.fmtInt(total);
    if (state.charts.dist) state.charts.dist.destroy();
    const cfg = baseChartOptions();
    cfg.plugins.legend.display = false;
    cfg.plugins.tooltip.callbacks = { label: ctx => ` ${Z.fmtInt(ctx.parsed.y)} 条挂牌记录` };
    delete cfg.scales.x.ticks.callback;
    cfg.scales.x.ticks.maxRotation = 0; cfg.scales.x.ticks.autoSkip = true; cfg.scales.x.ticks.maxTicksLimit = 8;
    state.charts.dist = new Chart($("#dist-chart"), {
      type: "bar",
      data: { labels: items.map(x => x.bucket === 0 ? "<2千" : x.bucket >= 10000 ? (x.bucket / 10000).toFixed(1).replace(/\.0$/, "") + "万" : (x.bucket / 1000) + "千"), datasets: [{ data: items.map(x => x.n), backgroundColor: items.map((x, i) => i === 0 ? "#b6a07a" : x.bucket >= 30000 ? "#b4532f" : "#2f5f8a"), borderRadius: 3, barPercentage: .82 }] },
      options: cfg
    });
  }
  function sourceText(sources) {
    return Object.entries(sources || {}).sort((a, b) => b[1] - a[1]).map(([k, v]) => Z.sourceShort(k) + " " + Z.fmtInt(v)).join(" · ") || "—";
  }
  function renderTable() {
    const rows = state.districts.filter(d => URBAN.includes(d.district_name)).slice().sort((a, b) => (b.latest_reference_price || 0) - (a.latest_reference_price || 0));
    $("#district-tbody").innerHTML = rows.map((d, i) => {
      const diff = d.avg_unit_price && d.latest_reference_price ? (d.avg_unit_price / d.latest_reference_price - 1) * 100 : null;
      return `<tr><td>${String(i + 1).padStart(2, "0")}</td><td><strong>${Z.esc(d.district_name)}</strong></td><td><strong>${d.latest_reference_price ? Z.fmtInt(d.latest_reference_price) + " 元/㎡" : "—"}</strong></td><td class="${d.reference_mom_pct >= 0 ? "up" : "down"}">${Z.fmtPct(d.reference_mom_pct)}</td><td>${Z.esc(d.reference_period || "—")}</td><td>${Z.fmtInt(d.listing_count)}</td><td>${Z.fmtInt(d.community_count)}</td><td>${d.avg_unit_price ? Z.fmtInt(Math.round(d.avg_unit_price)) + " 元/㎡" : "—"}</td><td>${diff == null ? "—" : Z.fmtPct(diff)}</td><td style="font-size:11px;color:var(--muted)">${Z.esc(sourceText(d.sources))}</td></tr>`;
    }).join("");
  }
  function renderRanking() {
    const rows = state.districts.filter(d => URBAN.includes(d.district_name) && d.latest_reference_price).slice().sort((a, b) => b.latest_reference_price - a.latest_reference_price);
    const max = rows[0] ? rows[0].latest_reference_price : 1;
    $("#ranking").innerHTML = rows.map((d, i) => `<div style="display:grid;grid-template-columns:22px 86px 1fr 76px;gap:8px;align-items:center;font-size:11px">
      <span class="muted">${String(i + 1).padStart(2, "0")}</span><strong style="font-family:var(--serif);font-size:13px">${Z.esc(d.district_name.replace("回族", ""))}</strong>
      <span style="height:7px;background:#eef2f6;border-radius:99px;overflow:hidden"><i style="display:block;height:100%;width:${Math.max(4, d.latest_reference_price / max * 100).toFixed(1)}%;background:${i < 2 ? "#b4532f" : i < 4 ? "#9a7a48" : "#2f5f8a"};border-radius:99px"></i></span>
      <span style="text-align:right;font-variant-numeric:tabular-nums"><b>${Z.fmtInt(d.latest_reference_price)}</b> <span class="${d.reference_mom_pct >= 0 ? "up" : "down"}">${Z.fmtPct(d.reference_mom_pct)}</span></span></div>`).join("");
  }
  function bind() {
    $("#trend-district").addEventListener("change", e => { state.district = e.target.value; renderTrendChart(); });
    $("#range-seg").addEventListener("click", e => {
      const b = e.target.closest("button[data-months]"); if (!b) return;
      document.querySelectorAll("#range-seg button").forEach(x => x.classList.toggle("active", x === b));
      state.months = Number(b.dataset.months); renderTrendChart();
    });
    $("#dist-district").addEventListener("change", loadDistribution);
  }
  async function init() {
    if (!window.Chart) return;
    if (state.live) {
      try {
        const [trends, districts] = await Promise.all([Z.apiGet("/api/trends"), Z.apiGet("/api/districts")]);
        state.trends = trends.items || []; state.districts = districts.items || [];
      } catch (e) { state.live = false; }
    }
    if (!state.live) {
      state.trends = boot.trends || []; state.districts = boot.districts || [];
      const meta = $(".header-meta .pill"); if (meta) meta.innerHTML = "离线样例数据";
    }
    const latest = latestOf("郑州市");
    $("#kpi-city").textContent = latest ? Z.fmtInt(latest.value) + " 元/㎡" : "—";
    $("#kpi-city-sub").textContent = latest ? "房天下 " + latest.period.replace("-", " 年 ") + " 月参考均价" : "暂无序列";
    const mom = $("#kpi-mom"); mom.textContent = latest ? Z.fmtPct(latest.mom) : "—"; mom.className = latest && latest.mom >= 0 ? "up" : "down";
    const districtLatest = URBAN.map(d => ({ name: d, latest: latestOf(d) })).filter(x => x.latest && x.latest.value);
    districtLatest.sort((a, b) => b.latest.value - a.latest.value);
    $("#kpi-range").innerHTML = districtLatest.length ? `${Z.esc(districtLatest[0].name.replace("回族", ""))} ${Z.fmtInt(districtLatest[0].latest.value)}<br><span style="font-size:16px;color:var(--muted)">最低 ${Z.esc(districtLatest[districtLatest.length - 1].name)} ${Z.fmtInt(districtLatest[districtLatest.length - 1].latest.value)}</span>` : "—";
    const districtNames = URBAN.filter(d => citySeries(d).length);
    $("#trend-district").innerHTML = districtNames.map(n => `<option value="${Z.esc(n)}">${Z.esc(n.replace("回族", ""))}</option>`).join("");
    if (!districtNames.includes(state.district)) state.district = districtNames[0] || "郑东新区";
    $("#trend-district").value = state.district;
    $("#dist-district").innerHTML = '<option value="">郑州市全部采集记录</option>' + districtNames.map(n => `<option value="${Z.esc(n)}">${Z.esc(n.replace("回族", ""))}</option>`).join("");
    bind();
    renderTrendChart(); renderDistrictChart(); renderTable(); renderRanking(); loadDistribution();
  }
  document.addEventListener("DOMContentLoaded", init);
})();

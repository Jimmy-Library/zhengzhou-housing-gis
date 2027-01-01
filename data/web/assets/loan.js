/* 郑州房产地理信息系统 — 房贷计算器（地图页）
 * 政策与利率口径整理日期：2027-01-01。
 * 公积金：郑州住房公积金管理中心现行政策（首套/二套利率、130/100 万额度、多子女上浮 20%、
 *         贷款比例不超过 80%、期限最长 30 年、二手房贷款年限+房龄≤50 年）。
 * 商贷：郑州首套/二套最低首付统一 15%；按 5 年期以上 LPR 3.5%（2026-12-21）减 50BP 估算为 3.0%。
 * 所有利率、首付比例均可在界面手动调整；结果仅作测算参考，以公积金中心与银行审批为准。
 */
(function () {
  "use strict";

  const POLICY = {
    asOf: "2027-01-01",
    gjj: {
      first: { le5: 2.1, gt5: 2.6, cap: 130 },
      second: { le5: 2.525, gt5: 3.075, cap: 100 },
      ltv: 0.8,
      minDownPct: 20,
      multiFactor: 1.2,
      maxTerm: 30,
      ageTermLimit: 50
    },
    commercial: {
      defaultRate: 3.0,
      lpr5y: 3.5,
      lpr1y: 3.0,
      minDownPct: 15,
      maxTerm: 30
    }
  };

  const registry = new Map();
  const state = {
    initialized: false,
    selectedKey: "",
    mode: "combo",
    suite: "first",
    multi: false,
    repay: "equal_payment",
    priceWan: 200,
    downPct: 15,
    desiredTermYears: 30,
    termYears: 30,
    gjjRatePct: POLICY.gjj.first.gt5,
    comRatePct: POLICY.commercial.defaultRate,
    gjjRateManual: false,
    comRateManual: false,
    termAgeNote: "",
    lastOpener: null,
    result: null
  };

  const $ = (id) => document.getElementById(id);
  const esc = (v) => (window.ZZ && window.ZZ.esc ? window.ZZ.esc(v) : String(v == null ? "" : v));
  const round2 = (v) => Math.round((Number(v) || 0) * 100) / 100;
  const numFmt = (v, digits) => (Number(v) || 0).toLocaleString("zh-CN", { minimumFractionDigits: digits, maximumFractionDigits: digits });
  const fmtYuan = (v) => numFmt(round2(v), 2);
  const fmtWan = (v) => numFmt(round2(v), 2);
  const fmtRate = (v) => {
    const n = Number(v) || 0;
    return (Math.round(n * 1000) / 1000).toString();
  };
  const clip = (v, lo, hi) => Math.min(hi, Math.max(lo, v));

  /* ---------------- 房源登记与读取 ---------------- */
  function keyOf(it) {
    if (!it || it.source == null || it.source_id == null) return "";
    return String(it.source) + ":" + String(it.source_id);
  }
  function register(it) {
    const k = keyOf(it);
    if (k) registry.set(k, it);
    return k;
  }
  function registerAll(items) {
    (items || []).forEach(register);
  }
  function priceFor(it) {
    if (!it) return { price: null, kind: "none" };
    const total = Number(it.total_price_wan);
    if (it.total_price_wan != null && Number.isFinite(total) && total > 0) return { price: round2(total), kind: "listing" };
    const unit = Number(it.unit_price_yuan_sqm);
    const area = Number(it.area_sqm);
    if (Number.isFinite(unit) && unit > 0 && Number.isFinite(area) && area > 0) {
      return { price: round2((unit * area) / 10000), kind: "estimate" };
    }
    return { price: null, kind: "none" };
  }
  function houseAgeFor(it) {
    if (!it) return null;
    if ((it.property_type || "ershoufang") === "xinfang") return null;
    const n = Number(it.house_age);
    return Number.isFinite(n) && n >= 0 ? n : null;
  }
  function selectedListing() {
    return state.selectedKey ? registry.get(state.selectedKey) || null : null;
  }
  function selectedHouseAge() {
    return houseAgeFor(selectedListing());
  }

  /* ---------------- 政策默认值与计算引擎 ---------------- */
  function defaultGjjRate(suite, years) {
    const g = POLICY.gjj[suite === "second" ? "second" : "first"];
    return Number(years) <= 5 ? g.le5 : g.gt5;
  }
  function gjjCap(suite, multi) {
    const g = POLICY.gjj[suite === "second" ? "second" : "first"];
    return round2(g.cap * (multi ? POLICY.gjj.multiFactor : 1));
  }
  function maxTermFor(mode, houseAge) {
    if (mode === "commercial") return POLICY.commercial.maxTerm;
    if (houseAge != null && Number.isFinite(Number(houseAge))) {
      return Math.max(1, Math.min(POLICY.gjj.maxTerm, POLICY.gjj.ageTermLimit - Math.floor(Number(houseAge))));
    }
    return POLICY.gjj.maxTerm;
  }

  function scheduleAnnuity(P, annualPct, months) {
    const rows = [];
    if (!(P > 0) || months <= 0) return rows;
    const r = Math.max(0, Number(annualPct) || 0) / 100 / 12;
    const pow = Math.pow(1 + r, months);
    const pay = r === 0 ? P / months : (P * r * pow) / (pow - 1);
    let balance = P;
    for (let m = 1; m <= months; m++) {
      const interest = balance * r;
      let principal = pay - interest;
      if (m === months) principal = balance;
      const payment = principal + interest;
      balance = Math.max(0, balance - principal);
      rows.push({ month: m, payment, principal, interest, balance });
    }
    return rows;
  }

  function schedulePrincipal(P, annualPct, months) {
    const rows = [];
    if (!(P > 0) || months <= 0) return rows;
    const r = Math.max(0, Number(annualPct) || 0) / 100 / 12;
    const each = P / months;
    let balance = P;
    for (let m = 1; m <= months; m++) {
      const interest = balance * r;
      const principal = m === months ? balance : each;
      const payment = principal + interest;
      balance = Math.max(0, balance - principal);
      rows.push({ month: m, payment, principal, interest, balance });
    }
    return rows;
  }

  function compute(input) {
    const price = Number(input.priceWan);
    if (!Number.isFinite(price) || price <= 0) throw new Error("请输入大于 0 的房源总价");
    const mode = ["gjj", "combo", "commercial"].indexOf(input.mode) >= 0 ? input.mode : "combo";
    const suite = input.suite === "second" ? "second" : "first";
    const multi = !!input.multi;
    const repay = input.repay === "equal_principal" ? "equal_principal" : "equal_payment";
    const warnings = [];

    const minDownPct = mode === "gjj" ? POLICY.gjj.minDownPct : POLICY.commercial.minDownPct;
    let downPct = Number(input.downPct);
    if (!Number.isFinite(downPct)) downPct = minDownPct;
    if (downPct < minDownPct) {
      downPct = minDownPct;
      warnings.push("首付比例最低 " + minDownPct + "%（" + (mode === "gjj" ? "公积金贷款" : "商贷/组合贷") + "），已按 " + minDownPct + "% 计算。");
    }
    if (downPct > 100) downPct = 100;

    const age = input.houseAge != null && Number.isFinite(Number(input.houseAge)) ? Math.max(0, Math.floor(Number(input.houseAge))) : null;
    const maxTerm = maxTermFor(mode, age);
    const requestedTerm = Number(input.termYears);
    let termYears = Number.isFinite(requestedTerm) ? Math.round(requestedTerm) : 30;
    termYears = clip(termYears, 1, POLICY.gjj.maxTerm);
    if (termYears > maxTerm) {
      termYears = maxTerm;
      warnings.push("二手房公积金贷款“贷款年限 + 房龄 ≤ 50 年”，已按最长 " + maxTerm + " 年计算。");
    }

    const parseRate = (value, fallback) => {
      const n = Number(value);
      return Number.isFinite(n) && n >= 0 && n <= 20 ? n : fallback;
    };
    const gjjRatePct = parseRate(input.gjjRatePct, defaultGjjRate(suite, termYears));
    const comRatePct = parseRate(input.comRatePct, POLICY.commercial.defaultRate);

    const cap = gjjCap(suite, multi);
    const ltvCap = price * POLICY.gjj.ltv;
    const loanNeeded = price * (1 - downPct / 100);
    let gjjLoan = 0;
    let comLoan = 0;
    if (mode === "gjj") {
      gjjLoan = Math.max(0, Math.min(loanNeeded, cap, ltvCap));
      if (gjjLoan < loanNeeded - 0.005) {
        const actualDown = Math.max(0, price - gjjLoan);
        warnings.push(
          "纯公积金贷款受“最高额度 " + fmtWan(cap) + " 万元”与“不超过总价 80%”限制，可贷 " + fmtWan(gjjLoan) +
          " 万元；首付相应为 " + fmtWan(actualDown) + " 万元（" + numFmt((actualDown / price) * 100, 1) +
          "%）。超出部分可改用组合贷或提高首付。"
        );
      }
    } else if (mode === "combo") {
      gjjLoan = Math.max(0, Math.min(loanNeeded, cap, ltvCap));
      comLoan = Math.max(0, loanNeeded - gjjLoan);
      if (loanNeeded > 0.005 && comLoan <= 0.005) {
        warnings.push("公积金可覆盖全部贷款，商贷部分为 0；可按组合贷受理，或改选纯公积金（首付最低 20%）。");
      }
    } else {
      comLoan = Math.max(0, loanNeeded);
    }
    gjjLoan = round2(gjjLoan);
    comLoan = round2(comLoan);
    const totalLoan = round2(gjjLoan + comLoan);
    const actualDown = round2(Math.max(0, price - totalLoan));
    const actualDownPct = price > 0 ? (actualDown / price) * 100 : 0;
    const months = termYears * 12;

    const parts = [];
    if (gjjLoan > 0) {
      parts.push({
        key: "gjj", label: "公积金贷款", amount: gjjLoan, ratePct: gjjRatePct,
        schedule: repay === "equal_principal" ? schedulePrincipal(gjjLoan * 10000, gjjRatePct, months) : scheduleAnnuity(gjjLoan * 10000, gjjRatePct, months)
      });
    }
    if (comLoan > 0) {
      parts.push({
        key: "commercial", label: "商业贷款", amount: comLoan, ratePct: comRatePct,
        schedule: repay === "equal_principal" ? schedulePrincipal(comLoan * 10000, comRatePct, months) : scheduleAnnuity(comLoan * 10000, comRatePct, months)
      });
    }
    parts.forEach((part) => {
      part.interest = part.schedule.reduce((sum, row) => sum + row.interest, 0);
      part.first = part.schedule.length ? part.schedule[0].payment : 0;
      part.last = part.schedule.length ? part.schedule[part.schedule.length - 1].payment : 0;
      part.total = part.amount * 10000 + part.interest;
    });

    const combined = [];
    let remaining = totalLoan * 10000;
    for (let m = 0; m < months; m++) {
      let payment = 0, principal = 0, interest = 0;
      parts.forEach((part) => {
        const row = part.schedule[m];
        if (row) { payment += row.payment; principal += row.principal; interest += row.interest; }
      });
      remaining = Math.max(0, remaining - principal);
      combined.push({ month: m + 1, payment, principal, interest, balance: remaining });
    }
    const totalInterest = parts.reduce((sum, part) => sum + part.interest, 0);
    const totalPayment = totalLoan * 10000 + totalInterest;
    const firstPayment = combined.length ? combined[0].payment : 0;
    const lastPayment = combined.length ? combined[combined.length - 1].payment : 0;

    const annual = [];
    for (let y = 1; y <= termYears; y++) {
      const rows = combined.slice((y - 1) * 12, y * 12);
      if (!rows.length) break;
      annual.push({
        year: y,
        startBalance: y === 1 ? totalLoan * 10000 : annual[annual.length - 1].endBalance,
        payment: rows.reduce((sum, row) => sum + row.payment, 0),
        principal: rows.reduce((sum, row) => sum + row.principal, 0),
        interest: rows.reduce((sum, row) => sum + row.interest, 0),
        endBalance: rows[rows.length - 1].balance
      });
    }

    return {
      price, mode, suite, multi, repay, downPct, actualDown, actualDownPct, cap, ltvCap: round2(ltvCap),
      loanNeeded: round2(loanNeeded), gjjLoan, comLoan, totalLoan, termYears, maxTerm, months,
      gjjRatePct, comRatePct, parts, firstPayment, lastPayment, totalInterest, totalPayment, annual, warnings
    };
  }

  /* ---------------- 界面状态同步 ---------------- */
  function minDown() {
    return state.mode === "gjj" ? POLICY.gjj.minDownPct : POLICY.commercial.minDownPct;
  }
  function syncModeUI() {
    const gjjMode = state.mode !== "commercial";
    const comMode = state.mode !== "gjj";
    const suiteField = $("loan-suite-field");
    const gjjRateField = $("loan-gjj-rate-field");
    const comRateField = $("loan-com-rate-field");
    const multiRow = $("loan-multi-row");
    if (suiteField) suiteField.hidden = !gjjMode;
    if (gjjRateField) gjjRateField.hidden = !gjjMode;
    if (comRateField) comRateField.hidden = !comMode;
    if (multiRow) multiRow.hidden = !gjjMode;
    const down = $("loan-down");
    if (down) down.min = String(minDown());
  }
  function rebuildTermOptions() {
    const sel = $("loan-term");
    if (!sel) return;
    const maxTerm = maxTermFor(state.mode, selectedHouseAge());
    let html = "";
    for (let y = 1; y <= maxTerm; y++) html += '<option value="' + y + '">' + y + " 年</option>";
    sel.innerHTML = html;
    let desired = Number(state.desiredTermYears);
    if (!Number.isFinite(desired)) desired = 30;
    const y = clip(Math.round(desired), 1, maxTerm);
    state.termYears = y;
    sel.value = String(y);
    const age = selectedHouseAge();
    state.termAgeNote = "";
    if (age != null && state.mode !== "commercial" && maxTerm < POLICY.gjj.maxTerm) {
      state.termAgeNote = "所选二手房房龄 " + age + " 年：公积金贷款期限最长 " + maxTerm + " 年（贷款年限 + 房龄 ≤ 50 年），已按 " + y + " 年计算。";
    }
  }
  function syncRateInputs(force) {
    const dGjj = defaultGjjRate(state.suite, state.termYears);
    const dCom = POLICY.commercial.defaultRate;
    if (force || !state.gjjRateManual) {
      state.gjjRatePct = dGjj;
      state.gjjRateManual = false;
      const el = $("loan-rate-gjj");
      if (el) el.value = fmtRate(dGjj);
    }
    if (force || !state.comRateManual) {
      state.comRatePct = dCom;
      state.comRateManual = false;
      const el = $("loan-rate-com");
      if (el) el.value = fmtRate(dCom);
    }
  }
  function readForm() {
    return {
      priceWan: parseFloat($("loan-price").value),
      downPct: parseFloat($("loan-down").value),
      mode: $("loan-mode").value,
      suite: $("loan-suite").value,
      multi: $("loan-multi").checked,
      termYears: parseInt($("loan-term").value, 10),
      repay: $("loan-repay").value,
      gjjRatePct: parseFloat($("loan-rate-gjj").value),
      comRatePct: parseFloat($("loan-rate-com").value),
      houseAge: selectedHouseAge()
    };
  }

  /* ---------------- 渲染 ---------------- */
  function renderSelected() {
    const box = $("loan-selected");
    if (!box) return;
    const it = selectedListing();
    if (!it) {
      box.innerHTML = '<div class="loan-sel-empty">未选择具体房源：可直接输入总价，或在地图弹窗的房源行点击“贷款计算”。</div>';
      return;
    }
    const isX = (it.property_type || "ershoufang") === "xinfang";
    const p = priceFor(it);
    const district = it.district_name || "";
    const community = it.community_name || "";
    const layout = it.layout || "";
    const area = it.area_sqm != null ? window.ZZ.trimNum(it.area_sqm, 1) + "㎡" : "";
    const bits = [isX ? "新房楼盘" : "二手房", district, community, layout, area].filter(Boolean);
    let priceTxt = "未提供总价，请在左侧填写";
    if (p.kind === "listing") priceTxt = "挂牌总价 " + window.ZZ.trimNum(p.price, 2) + " 万元";
    else if (p.kind === "estimate") priceTxt = "约 " + window.ZZ.trimNum(p.price, 2) + " 万元（参考均价 × 面积估算）";
    box.innerHTML =
      '<div class="loan-sel-title">' + esc(it.title || it.community_name || "房源") + "</div>" +
      '<div class="loan-sel-meta">' + esc(bits.join(" · ")) + "</div>" +
      '<div class="loan-sel-price">' + esc(priceTxt) + "</div>";
  }

  function rebuildListingOptions() {
    const sel = $("loan-listing");
    if (!sel) return;
    let html = '<option value="">手动输入总价（不选具体房源）</option>';
    registry.forEach((it, key) => {
      const isX = (it.property_type || "ershoufang") === "xinfang";
      const p = priceFor(it);
      const priceTxt = p.price != null ? window.ZZ.trimNum(p.price, 1) + " 万" : "价格待定";
      const name = String(it.community_name || it.title || "房源").slice(0, 20);
      const district = it.district_name ? " · " + it.district_name : "";
      const label = (isX ? "新房" : "二手房") + " · " + priceTxt + " · " + name + district;
      html += '<option value="' + esc(key) + '">' + esc(label) + "</option>";
    });
    sel.innerHTML = html;
    sel.value = state.selectedKey && registry.has(state.selectedKey) ? state.selectedKey : "";
  }

  function selectListing(key, resetPrice) {
    state.selectedKey = key && registry.has(key) ? key : "";
    const it = selectedListing();
    if (it && resetPrice !== false) {
      const p = priceFor(it);
      if (p.price != null) {
        state.priceWan = p.price;
        const priceEl = $("loan-price");
        if (priceEl) priceEl.value = String(p.price);
      } else {
        state.priceWan = 0;
        const priceEl = $("loan-price");
        if (priceEl) priceEl.value = "";
      }
    }
    const sel = $("loan-listing");
    if (sel) sel.value = state.selectedKey;
    rebuildTermOptions();
    syncModeUI();
    syncRateInputs(false);
    renderSelected();
    render();
  }

  function summaryHTML(r) {
    const isPrincipal = r.repay === "equal_principal";
    const monthlyLabel = isPrincipal ? "首月月供" : "月供";
    const monthlyTxt = r.totalLoan > 0.005 ? fmtYuan(r.firstPayment) + " 元" : "0.00 元";
    let monthlyEm;
    if (r.totalLoan <= 0.005) monthlyEm = "无需贷款";
    else if (isPrincipal) monthlyEm = "末月 " + fmtYuan(r.lastPayment) + " 元 · 等额本金";
    else monthlyEm = "等额本息 · " + r.termYears + " 年";
    let loanEm;
    if (r.mode === "commercial") loanEm = "商业贷款 · " + r.termYears + " 年";
    else if (r.mode === "gjj") loanEm = "公积金贷款 · 最高 " + fmtWan(r.cap) + " 万";
    else loanEm = "公积金 " + fmtWan(r.gjjLoan) + " 万 + 商贷 " + fmtWan(r.comLoan) + " 万";
    return (
      '<div class="loan-stat"><span>首付</span><strong>' + fmtWan(r.actualDown) + ' 万</strong><em>' + numFmt(r.actualDownPct, 1) + "%</em></div>" +
      '<div class="loan-stat"><span>贷款总额</span><strong>' + fmtWan(r.totalLoan) + ' 万</strong><em>' + loanEm + "</em></div>" +
      '<div class="loan-stat highlight"><span>' + monthlyLabel + "</span><strong>" + monthlyTxt + "</strong><em>" + monthlyEm + "</em></div>" +
      '<div class="loan-stat"><span>总利息</span><strong>' + fmtWan(r.totalInterest / 10000) + ' 万</strong><em>' + (isPrincipal ? "等额本金" : "等额本息") + " · " + r.termYears + " 年</em></div>" +
      '<div class="loan-stat"><span>还款总额</span><strong>' + fmtWan(r.totalPayment / 10000) + ' 万</strong><em>本金 + 利息</em></div>'
    );
  }

  function breakdownHTML(r) {
    if (r.totalLoan <= 0.005) return '<div class="loan-empty">当前首付比例为 100%，无需贷款。</div>';
    const isPrincipal = r.repay === "equal_principal";
    const head = "<thead><tr><th>贷款组成</th><th>金额（万元）</th><th>年利率</th><th>期限</th><th>" + (isPrincipal ? "首月月供（元）" : "月供（元）") + "</th><th>利息（万元）</th></tr></thead>";
    let body = "";
    r.parts.forEach((part) => {
      body += '<tr><td><span class="loan-dot ' + part.key + '"></span>' + esc(part.label) + "</td><td>" + fmtWan(part.amount) + "</td><td>" + fmtRate(part.ratePct) + "%</td><td>" + r.termYears + " 年</td><td>" + fmtYuan(part.first) + "</td><td>" + fmtWan(part.interest / 10000) + "</td></tr>";
    });
    body += '<tr class="loan-total"><td>合计</td><td>' + fmtWan(r.totalLoan) + "</td><td>—</td><td>" + r.termYears + " 年</td><td>" + fmtYuan(r.firstPayment) + "</td><td>" + fmtWan(r.totalInterest / 10000) + "</td></tr>";
    return "<table>" + head + "<tbody>" + body + "</tbody></table>";
  }

  function scheduleHTML(r) {
    if (!r.annual.length) return "";
    let rows = "";
    r.annual.forEach((row) => {
      rows += "<tr><td>第 " + row.year + " 年</td><td>" + fmtYuan(row.payment) + "</td><td>" + fmtYuan(row.principal) + "</td><td>" + fmtYuan(row.interest) + "</td><td>" + fmtWan(row.endBalance / 10000) + "</td></tr>";
    });
    return '<table><thead><tr><th>年份</th><th>当年还款（元）</th><th>当年本金（元）</th><th>当年利息（元）</th><th>年末本金（万元）</th></tr></thead><tbody>' + rows + "</tbody></table>";
  }

  function render() {
    const summary = $("loan-summary");
    const warn = $("loan-warn");
    const breakdown = $("loan-breakdown");
    const schedule = $("loan-schedule-body");
    if (!summary) return;
    let r;
    try {
      r = compute(readForm());
    } catch (e) {
      state.result = null;
      summary.innerHTML = '<div class="loan-empty">' + esc(e && e.message ? e.message : e) + "</div>";
      if (warn) warn.hidden = true;
      if (breakdown) breakdown.innerHTML = "";
      if (schedule) schedule.innerHTML = "";
      return;
    }
    state.result = r;
    summary.innerHTML = summaryHTML(r);
    if (breakdown) breakdown.innerHTML = breakdownHTML(r);
    const annualDetails = $("loan-schedule");
    if (annualDetails) annualDetails.hidden = r.totalLoan <= 0.005;
    if (schedule) schedule.innerHTML = scheduleHTML(r);
    const notes = [];
    if (state.termAgeNote) notes.push(state.termAgeNote);
    if (r.totalLoan <= 0.005) notes.push("首付比例为 100%，无需贷款。");
    r.warnings.forEach((w) => { if (notes.indexOf(w) < 0) notes.push(w); });
    if (warn) {
      if (notes.length) {
        warn.hidden = false;
        warn.innerHTML = "<ul>" + notes.map((n) => "<li>" + esc(n) + "</li>").join("") + "</ul>";
      } else {
        warn.hidden = true;
        warn.innerHTML = "";
      }
    }
  }

  /* ---------------- 交互 ---------------- */
  function open(opts) {
    const modal = $("loan-modal");
    if (!modal) return;
    opts = opts || {};
    state.lastOpener = document.activeElement;
    if (opts.listingKey) {
      state.selectedKey = registry.has(opts.listingKey) ? opts.listingKey : "";
      const it = selectedListing();
      if (it) {
        const p = priceFor(it);
        state.priceWan = p.price != null ? p.price : 0;
      }
    }
    const priceEl = $("loan-price");
    if (priceEl) priceEl.value = state.priceWan > 0 ? String(state.priceWan) : "";
    rebuildListingOptions();
    rebuildTermOptions();
    syncModeUI();
    const downEl = $("loan-down");
    if (downEl) downEl.value = String(state.downPct);
    syncRateInputs(false);
    renderSelected();
    render();
    modal.hidden = false;
    const closeBtn = $("loan-close");
    if (closeBtn) closeBtn.focus();
  }

  function close() {
    const modal = $("loan-modal");
    if (!modal || modal.hidden) return;
    modal.hidden = true;
    if (state.lastOpener && typeof state.lastOpener.focus === "function" && document.contains(state.lastOpener)) {
      state.lastOpener.focus();
    }
  }

  function resetForm() {
    state.mode = "combo";
    state.suite = "first";
    state.multi = false;
    state.repay = "equal_payment";
    state.desiredTermYears = 30;
    state.downPct = POLICY.commercial.minDownPct;
    state.gjjRateManual = false;
    state.comRateManual = false;
    const it = selectedListing();
    if (it) {
      const p = priceFor(it);
      state.priceWan = p.price != null ? p.price : 0;
    } else {
      state.priceWan = 200;
    }
    const priceEl = $("loan-price");
    if (priceEl) priceEl.value = state.priceWan > 0 ? String(state.priceWan) : "";
    const downEl = $("loan-down");
    if (downEl) downEl.value = String(state.downPct);
    const modeEl = $("loan-mode");
    if (modeEl) modeEl.value = state.mode;
    const suiteEl = $("loan-suite");
    if (suiteEl) suiteEl.value = state.suite;
    const multiEl = $("loan-multi");
    if (multiEl) multiEl.checked = false;
    const repayEl = $("loan-repay");
    if (repayEl) repayEl.value = state.repay;
    rebuildTermOptions();
    syncModeUI();
    syncRateInputs(true);
    renderSelected();
    render();
  }

  function bindEvents() {
    const modal = $("loan-modal");
    if (!modal) return;
    const openBtn = $("loan-open");
    if (openBtn) openBtn.addEventListener("click", (e) => { e.preventDefault(); open({}); });
    document.addEventListener("click", (e) => {
      const btn = e.target && e.target.closest ? e.target.closest(".li-loan") : null;
      if (!btn) return;
      e.preventDefault();
      e.stopPropagation();
      open({ listingKey: btn.getAttribute("data-loan-key") || "" });
    });
    const closeBtn = $("loan-close");
    if (closeBtn) closeBtn.addEventListener("click", close);
    modal.addEventListener("click", (e) => { if (e.target === modal) close(); });
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && !modal.hidden) { e.stopPropagation(); close(); }
    });

    const listingSel = $("loan-listing");
    if (listingSel) listingSel.addEventListener("change", () => selectListing(listingSel.value, true));
    const modeSel = $("loan-mode");
    if (modeSel) modeSel.addEventListener("change", () => {
      const oldMin = minDown();
      const oldDown = parseFloat($("loan-down").value);
      state.mode = modeSel.value;
      const newMin = minDown();
      if (!Number.isFinite(oldDown) || Math.abs(oldDown - oldMin) < 1e-9 || oldDown < newMin) state.downPct = newMin;
      else state.downPct = oldDown;
      const downEl = $("loan-down");
      if (downEl) downEl.value = String(state.downPct);
      rebuildTermOptions();
      syncModeUI();
      syncRateInputs(false);
      render();
    });
    const suiteSel = $("loan-suite");
    if (suiteSel) suiteSel.addEventListener("change", () => {
      state.suite = suiteSel.value;
      syncRateInputs(false);
      render();
    });
    const multiEl = $("loan-multi");
    if (multiEl) multiEl.addEventListener("change", () => {
      state.multi = multiEl.checked;
      syncRateInputs(false);
      render();
    });
    const termSel = $("loan-term");
    if (termSel) termSel.addEventListener("change", () => {
      state.desiredTermYears = parseInt(termSel.value, 10) || 30;
      state.termYears = state.desiredTermYears;
      state.termAgeNote = "";
      rebuildTermOptions();
      syncRateInputs(false);
      render();
    });
    const repaySel = $("loan-repay");
    if (repaySel) repaySel.addEventListener("change", () => { state.repay = repaySel.value; render(); });
    const gjjRateEl = $("loan-rate-gjj");
    if (gjjRateEl) gjjRateEl.addEventListener("input", () => {
      state.gjjRatePct = parseFloat(gjjRateEl.value);
      state.gjjRateManual = true;
      render();
    });
    const comRateEl = $("loan-rate-com");
    if (comRateEl) comRateEl.addEventListener("input", () => {
      state.comRatePct = parseFloat(comRateEl.value);
      state.comRateManual = true;
      render();
    });
    const priceEl = $("loan-price");
    if (priceEl) priceEl.addEventListener("input", () => { state.priceWan = parseFloat(priceEl.value); render(); });
    const downEl = $("loan-down");
    if (downEl) {
      downEl.addEventListener("input", () => { state.downPct = parseFloat(downEl.value); render(); });
      downEl.addEventListener("change", () => {
        let v = parseFloat(downEl.value);
        if (!Number.isFinite(v)) v = minDown();
        v = clip(v, minDown(), 100);
        downEl.value = String(v);
        state.downPct = v;
        render();
      });
    }
    const resetBtn = $("loan-reset");
    if (resetBtn) resetBtn.addEventListener("click", resetForm);
    const ratesReset = $("loan-rates-reset");
    if (ratesReset) ratesReset.addEventListener("click", () => {
      state.gjjRateManual = false;
      state.comRateManual = false;
      syncRateInputs(true);
      render();
    });
  }

  function init() {
    if (state.initialized) return;
    state.initialized = true;
    bindEvents();
  }

  window.ZZ_LOAN = {
    register,
    registerAll,
    open,
    close,
    _compute: compute,
    _priceFor: priceFor,
    _houseAgeFor: houseAgeFor,
    _defaultGjjRate: defaultGjjRate,
    _gjjCap: gjjCap,
    _maxTermFor: maxTermFor,
    _policy: POLICY,
    get lastResult() { return state.result; }
  };

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();

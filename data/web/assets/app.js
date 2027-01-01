(function () {
  const SOURCE = {
    ke: { name: "贝壳找房", short: "贝壳", color: "#c34b32", cls: "ke" },
    lianjia: { name: "链家", short: "链家", color: "#26736d", cls: "lianjia" },
    fang: { name: "房天下", short: "房天下", color: "#9a773e", cls: "fang" },
    anjuke: { name: "安居客", short: "安居客", color: "#336c92", cls: "anjuke" }
  };
  const isFile = location.protocol === "file:";
  const boot = window.ZZ_BOOTSTRAP || null;
  const cache = {};

  function esc(value) {
    return String(value == null ? "" : value)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }
  // ---- 本地响应缓存（IndexedDB）-------------------------------------------
  // 把接口结果存在用户浏览器里，重复打开页面或再次查看同一区域/筛选时直接命中，
  // 不用再等网络和后台数据库；过期后重新拉取，请求失败时用过期缓存兜底。
  const CACHE_TTL = {
    "/api/filters": 7 * 86400e3,
    "/api/summary": 6 * 3600e3,
    "/api/districts": 6 * 3600e3,
    "/api/trends": 6 * 3600e3,
    "/api/stats/price_distribution": 6 * 3600e3,
    "/api/screenshots": 6 * 3600e3,
    "/api/map/location-of": 12 * 3600e3,
    "/api/map/streets": 30 * 60e3,
    "/api/map/locations": 20 * 60e3,
    "/api/map/location-listings": 10 * 60e3,
    "/api/search": 30 * 60e3,
    "/api/listings": 5 * 60e3
  };
  function ttlFor(path) {
    if (CACHE_TTL[path] != null) return CACHE_TTL[path];
    for (const k in CACHE_TTL) if (path.indexOf(k + "/") === 0) return CACHE_TTL[k];
    return 0;
  }
  const IdbCache = (function () {
    let dbp = null, writes = 0;
    function open() {
      if (!dbp) {
        dbp = new Promise((resolve, reject) => {
          if (typeof indexedDB === "undefined") { reject(new Error("no indexedDB")); return; }
          const req = indexedDB.open("zz-api-cache", 1);
          req.onupgradeneeded = () => req.result.createObjectStore("resp");
          req.onsuccess = () => resolve(req.result);
          req.onerror = () => reject(req.error);
        });
        dbp.catch(() => {});
      }
      return dbp;
    }
    function tx(mode, fn) {
      return open().then(db => new Promise((resolve, reject) => {
        let out;
        const t = db.transaction("resp", mode);
        const req = fn(t.objectStore("resp"));
        if (req) req.onsuccess = () => { out = req.result; };
        t.oncomplete = () => resolve(out);
        t.onerror = () => reject(t.error);
        t.onabort = () => reject(t.error);
      }));
    }
    function prune() {
      // 清掉过期项，并把总量控制在几百条以内
      open().then(db => {
        const t = db.transaction("resp", "readwrite");
        const store = t.objectStore("resp");
        const now = Date.now();
        const cur = store.openCursor();
        let n = 0;
        cur.onsuccess = () => {
          const c = cur.result;
          if (!c) return;
          n += 1;
          if ((c.value && c.value.exp && c.value.exp < now) || n > 400) c.delete();
          c.continue();
        };
      }).catch(() => {});
    }
    return {
      async get(key) {
        try { return (await tx("readonly", s => s.get(key))) || null; } catch (e) { return null; }
      },
      set(key, val, ttl) {
        const rec = { exp: Date.now() + ttl, val: val };
        tx("readwrite", s => s.put(rec, key))
          .then(() => { writes += 1; if (writes % 20 === 0) prune(); })
          .catch(() => {});
      }
    };
  })();

  // 网络请求活动回调（地图页面用来显示左上角进度条）
  const apiListeners = [];
  function apiNotify(delta, path) {
    for (const fn of apiListeners) { try { fn(delta, path); } catch (e) { /* ignore */ } }
  }
  function onApiActivity(fn) { if (typeof fn === "function") apiListeners.push(fn); }

  async function apiGet(path, params, opts) {
    if (isFile) throw new Error("OFFLINE");
    const qs = params ? "?" + new URLSearchParams(params).toString() : "";
    const url = path + qs;
    const ttl = (opts && opts.fresh) ? 0 : ttlFor(path);
    let stale = null;
    if (ttl) {
      const hit = await IdbCache.get(url);
      if (hit && hit.exp > Date.now()) return hit.val;
      if (hit) stale = hit;
    }
    const silent = !!(opts && opts.silent);
    if (!silent) apiNotify(1, path);
    try {
      const res = await fetch(url, { headers: { "Accept": "application/json" } });
      if (!res.ok) throw new Error("HTTP " + res.status);
      const json = await res.json();
      // 单条结果太大（比如整屏 16000 个点位）就不落盘，避免缓存膨胀
      if (ttl && !(json && Array.isArray(json.items) && json.items.length > 3000)) IdbCache.set(url, json, ttl);
      return json;
    } catch (e) {
      if (stale) return stale.val;
      throw e;
    } finally {
      if (!silent) apiNotify(-1, path);
    }
  }
  async function cachedGet(path, params) {
    const key = path + "?" + (params ? new URLSearchParams(params).toString() : "");
    if (!cache[key]) cache[key] = apiGet(path, params);
    try { return await cache[key]; } catch (e) { delete cache[key]; throw e; }
  }
  function fmtInt(n) {
    return n == null ? "—" : Number(n).toLocaleString("zh-CN");
  }
  function trimNum(n, digits) {
    if (n == null || Number.isNaN(Number(n))) return "—";
    const v = Number(n);
    return v.toLocaleString("zh-CN", { maximumFractionDigits: digits == null ? 1 : digits });
  }
  function fmtWan(v) {
    if (v == null) return "价格待定";
    if (v >= 10000) return trimNum(v / 10000, 2) + " 亿";
    return trimNum(v, v < 100 ? 2 : 1) + " 万";
  }
  function fmtUnit(v) {
    return v == null ? "—" : fmtInt(Math.round(Number(v))) + " 元/㎡";
  }
  function fmtPct(v, withSign) {
    if (v == null) return "—";
    const n = Number(v);
    const sign = withSign !== false && n > 0 ? "+" : "";
    return sign + n.toFixed(2).replace(/0$/, "").replace(/\.0$/, "") + "%";
  }
  function fmtDate(s) {
    if (!s) return "—";
    return String(s).slice(0, 10);
  }
  function stripScript(s) {
    return String(s || "").replace(/<[^>]*>/g, "").trim();
  }
  function sourceLabel(s) { return SOURCE[s] ? SOURCE[s].name : s || "未知来源"; }
  function sourceShort(s) { return SOURCE[s] ? SOURCE[s].short : s || "来源"; }
  function parseJson(v, fallback) {
    if (v == null || v === "") return fallback;
    if (typeof v !== "string") return v;
    try { return JSON.parse(v); } catch (e) { return fallback; }
  }
  function docTitleForShot(shot) {
    return shot && (shot.title || shot.file);
  }
  function debounce(fn, ms) {
    let t;
    return function () { clearTimeout(t); t = setTimeout(() => fn.apply(this, arguments), ms || 300); };
  }

  function initShell() {
    const summary = boot && boot.summary;
    document.querySelectorAll("[data-captured]").forEach(el => {
      el.textContent = summary && summary.captured_at ? fmtDate(summary.captured_at) + " 快照" : "本地快照";
    });
    const year = document.querySelector("[data-year]");
    if (year) year.textContent = new Date().getFullYear();
    initListingShots();
  }

  function renderError(container, message) {
    container.innerHTML = '<div class="empty"><strong>暂时无法读取数据</strong>' + esc(message || "请稍后重试") + "</div>";
  }
// Human-readable labels for every stored field (used by the "all fields" tables in the map popups).
  const FIELD_LABELS = {
    source: "来源", source_id: "来源编号", captured_at: "采集时间", url: "原始页面链接", title: "标题",
    community_name: "小区 / 楼盘", community_id: "小区 / 楼盘编号", city: "城市", district_name: "区县",
    business_area: "商圈 / 板块", total_price_wan: "总价（万元）", unit_price_yuan_sqm: "单价（元/㎡）",
    layout: "户型", bedrooms: "卧室数", living_rooms: "客厅数", area_sqm: "建筑面积（㎡）",
    floor_desc: "楼层", total_floors: "总层数", orientation: "朝向", decoration: "装修", building_type: "建筑类型",
    build_year: "建成年份 / 交房年份", follow_count: "关注人数", publish_age_text: "发布信息", tags: "标签",
    image_url: "图片链接", raw_path: "原始页面存档", list_page: "列表页码", list_sort: "列表查询条件",
    property_type: "房源类型", house_age: "房龄（年）", extra: "扩展字段", lon: "经度（WGS84）", lat: "纬度（WGS84）",
    coord_precision: "位置精度", coord_origin: "坐标来源", geo_level: "位置层级", building_name: "楼栋",
    match_method: "位置匹配方式", location_key: "位置键", fang_address: "详细地址（房天下）",
    fang_publish_date: "发布/更新日期（房天下）", business_avg_price: "商圈挂牌均价（元/㎡）",
    business_mom_pct: "商圈环比（%）", fang_detail_raw: "房天下详情存档",
    _lon: "经度（源坐标）", _lat: "纬度（源坐标）", coord_sys: "源坐标体系",
    status: "销售状态", property_kind: "物业类型", price_text: "价格原文", unit_price_text: "单价原文",
    address: "地址", area_range: "建筑面积区间", total_price_range: "总价区间", rooms_text: "户型原文",
    list_raw_path: "列表页存档", open_date: "开盘时间", open_dates: "开盘记录", delivery_date: "交房时间",
    delivery_dates: "交房记录", build_year_basis: "建筑年代口径", developer: "开发商", property_right: "产权年限",
    green_ratio: "绿化率", plot_ratio: "容积率", property_fee: "物业费", parking: "车位", parking_ratio: "车位配比",
    property_company: "物业公司", sales_address: "售楼处地址", heating: "供暖方式", water_supply: "供水方式",
    power_supply: "供电方式", project_features: "楼盘特点", main_layout: "主力户型 / 户型", presale: "预售证号",
    presale_date: "发证时间", region_text: "区域位置", ring_road: "环线位置", planned_households: "规划户数",
    land_area: "占地面积", building_area: "建筑面积", build_year_source: "建筑年代来源",
    building_type_source: "建筑类型来源", detail_source: "详情字段来源",
    price_quality: "价格质量标记", price_quality_note: "价格质量说明", price_correction: "价格修正说明",
    price_correction_method: "价格修正方法", price_correction_factor: "价格修正倍数",
    price_correction_peer_median: "同小区比对中位价（元/㎡）", price_correction_peer_count: "同小区比对样本数",
    price_raw_total_wan: "源站原始总价（万元）", price_raw_total_price_wan: "源站原始总价（万元）",
    price_raw_unit_price_yuan_sqm: "源站原始单价（元/㎡）", price_quality_checked_at: "价格质量核查日期",
    build_year_raw: "源站原始建成年份", build_year_raw_source: "源站原始建成年份来源",
    build_year_removed_reason: "建成年份处理说明", build_year_quality: "建成年份质量标记",
    source_bd09_lon: "源坐标 BD-09 经度", source_bd09_lat: "源坐标 BD-09 纬度",
    coord_matched: "坐标匹配来源（推断）", coord_match_note: "坐标匹配说明"
  };
  function fieldLabel(key) { return FIELD_LABELS[key] || key; }
  function typeLabel(pt) { return pt === "xinfang" ? "新房楼盘" : "二手房"; }
  function fmtFieldValue(key, value) {
    if (value == null || value === "") return "";
    if (Array.isArray(value)) return value.join("；");
    if (typeof value === "object") return JSON.stringify(value);
    if (key === "property_type") return typeLabel(String(value));
    if (key === "url" || key === "image_url" || key === "raw_path" || key === "fang_detail_raw" || key === "list_raw_path") return String(value);
    return String(value);
  }
  // Render ALL stored fields of one listing (base columns + flattened extra_json) as a table.
  // This is what guarantees that every piece of listing information is visible in the UI.
  function allFieldsHTML(it) {
    const rows = [];
    const seen = new Set();
    const skip = new Set(["extra", "tags", "tags_json", "extra_json", "_items", "_score", "_records"]);
    Object.keys(it || {}).forEach(k => {
      if (skip.has(k)) return;
      const v = fmtFieldValue(k, it[k]);
      if (v === "" || v == null) return;
      seen.add(k);
      rows.push([fieldLabel(k), v, k]);
    });
    if (Array.isArray(it.tags) && it.tags.length) rows.push([fieldLabel("tags"), it.tags.join("；"), "tags"]);
    const extra = it.extra && typeof it.extra === "object" ? it.extra : (it.extra_json ? parseJson(it.extra_json, {}) : {});
    Object.keys(extra || {}).forEach(k => {
      const v = fmtFieldValue(k, extra[k]);
      if (v === "" || v == null) return;
      rows.push([fieldLabel(k), v, "extra." + k]);
    });
    if (!rows.length) return "";
    return '<table class="all-fields-table"><tbody>' + rows.map(([label, value, key]) =>
      `<tr><th>${esc(label)}<em>${esc(key)}</em></th><td>${esc(value)}</td></tr>`).join("") + "</tbody></table>";
  }
  // ---- Listing snapshots (3 images per listing) -------------------------------
  // 120 fang detail pages have a real archived source-page screenshot; for every
  // other listing we render three local SVG "档案图" cards from the stored record
  // (overview / floor & layout / source & location).  They are clearly labelled
  // as archive cards, not fabricated source-site screenshots.
  function xmlEsc(v) {
    return String(v == null ? "" : v).replace(/&/g, "&amp;").replace(/</g, "&lt;")
      .replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&apos;");
  }
  function clipText(v, n) {
    const arr = Array.from(String(v == null ? "" : v).trim());
    return arr.length > n ? arr.slice(0, n).join("") + "…" : arr.join("");
  }
  function shotCardSvg(it, part) {
    const ex = (it && it.extra && typeof it.extra === "object") ? it.extra : {};
    const status = ex.status ? " · " + ex.status : "";
    const total = it.total_price_wan != null ? trimNum(it.total_price_wan, 1) + " 万" : "—";
    const unit = it.unit_price_yuan_sqm != null ? fmtInt(Math.round(it.unit_price_yuan_sqm)) + " 元/㎡" : "—";
    const area = it.area_sqm != null ? trimNum(it.area_sqm, 1) + " ㎡" : "—";
    const floor = it.floor_desc || ex.floor_text || "—";
    const tf = it.total_floors != null ? it.total_floors + " 层" : "—";
    const host = it.url ? String(it.url).replace(/^https?:\/\//, "").split("/")[0] : "—";
    const cards = {
      1: { title: "房源概览", rows: [
        ["标题", it.title || it.community_name || "—"],
        ["总价", total], ["单价", unit],
        ["类型", typeLabel(it.property_type || "ershoufang") + status],
        ["小区 / 楼盘", it.community_name || it.building_name || "—"],
        ["来源", sourceLabel(it.source) + " · " + (it.source_id || "—")],
        ["区县", it.district_name || "—"],
        ["商圈 / 板块", it.business_area || "—"],
      ]},
      2: { title: "楼层与户型", rows: [
        ["具体楼层", floor],
        ["总楼高", tf],
        ["户型", it.layout || "—"],
        ["建筑面积", area],
        ["朝向", it.orientation || "—"],
        ["装修", it.decoration || "—"],
        ["建筑类型", it.building_type || "—"],
        ["建成年份", it.build_year ? it.build_year + " 年" : "—"],
      ]},
      3: { title: "来源与位置", rows: [
        ["区县", it.district_name || "—"],
        ["商圈 / 板块", it.business_area || "—"],
        ["小区 / 楼盘", it.community_name || it.building_name || "—"],
        ["来源", sourceLabel(it.source)],
        ["来源编号", it.source_id || "—"],
        ["采集时间", fmtDate(it.captured_at)],
        ["来源网站", host],
        ["位置层级", (function () {
          const g = it.geo_level || "";
          return ({ building: "楼栋", community: "小区", business_area: "商圈", district: "区县", project: "新房楼盘" })[g] || g || "—";
        })()],
      ]},
    };
    const card = cards[part];
    const W = 480, H = 300;
    const fp = "font-family=\"'Noto Sans SC','Microsoft YaHei',sans-serif\"";
    const out = [
      `<svg xmlns="http://www.w3.org/2000/svg" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}">`,
      `<rect width="${W}" height="${H}" fill="#ffffff"/>`,
      `<rect width="${W}" height="42" fill="#1f2d3d"/>`,
      `<text x="18" y="27" ${fp} font-size="15" font-weight="700" fill="#ffffff">${xmlEsc(card.title)}</text>`,
      `<text x="462" y="27" text-anchor="end" ${fp} font-size="10" fill="#cbd5e1">${part} / 3</text>`,
      `<rect x="18" y="53" width="30" height="2.5" rx="1" fill="#b4532f"/>`,
    ];
    card.rows.slice(0, 8).forEach((row, i) => {
      const y = 72 + i * 26;
      out.push(`<text x="20" y="${y}" ${fp} font-size="10.5" fill="#64748b">${xmlEsc(row[0])}</text>`);
      out.push(`<text x="102" y="${y}" ${fp} font-size="12.5" fill="#1f2d3d">${xmlEsc(clipText(row[1], 28))}</text>`);
    });
    out.push(`<line x1="18" y1="280" x2="462" y2="280" stroke="#e2e8f0" stroke-width="1"/>`);
    out.push(`<text x="18" y="293" ${fp} font-size="9" fill="#94a3b8">郑州房产地理信息系统 · 房源档案</text>`);
    out.push("</svg>");
    return out.join("");
  }
  function listingShots(it) {
    const key = String((it && it.source) || "") + ":" + String((it && it.source_id) || "");
    const archive = (window.ZZ_LISTING_SHOTS || {})[key] || "";
    const cards = [1, 2, 3].map(part => ({
      label: "档案图 " + part + "/3",
      src: "data:image/svg+xml;charset=utf-8," + encodeURIComponent(shotCardSvg(it, part)),
      real: false,
    }));
    if (archive) return [{ label: "来源页截图", src: archive, real: true }, cards[1], cards[2]];
    return cards;
  }
  function listingShotsHTML(it) {
    const shots = listingShots(it);
    return `<div class="li-shots"><div class="li-shots-head"><span>房源截图（3 张）</span></div><div class="li-shot-strip">` +
      shots.map(s => `<button type="button" class="li-shot-thumb" data-real="${s.real ? "1" : "0"}" data-shot-label="${esc(s.label)}" title="${esc(s.label)}"><img src="${esc(s.src)}" alt="${esc(s.label)}" loading="lazy"><span>${esc(s.label)}</span></button>`).join("") +
      `</div></div>`;
  }
  function ensureShotLightbox() {
    let el = document.getElementById("zz-shot-lightbox");
    if (el) return el;
    el = document.createElement("div");
    el.id = "zz-shot-lightbox"; el.className = "zz-shot-lightbox"; el.hidden = true;
    el.innerHTML = '<button type="button" aria-label="关闭">×</button><img alt=""><p></p>';
    document.body.appendChild(el);
    el.addEventListener("click", e => {
      if (e.target === el || (e.target.closest && e.target.closest("button"))) el.hidden = true;
    });
    document.addEventListener("keydown", e => { if (e.key === "Escape") el.hidden = true; });
    return el;
  }
  function initListingShots() {
    ensureShotLightbox();
    document.addEventListener("click", e => {
      const btn = e.target.closest && e.target.closest(".li-shot-thumb");
      if (!btn) return;
      const img = btn.querySelector("img");
      if (!img) return;
      const lb = ensureShotLightbox();
      lb.querySelector("img").src = img.src;
      lb.querySelector("p").textContent = btn.dataset.shotLabel || "";
      lb.hidden = false;
    });
  }
  window.ZZ = {
    SOURCE, isFile, boot, apiGet, cachedGet, fmtInt, trimNum, fmtWan, fmtUnit,
    fmtPct, fmtDate, esc, stripScript, sourceLabel, sourceShort, parseJson,
    debounce, initShell, renderError, docTitleForShot, fieldLabel, typeLabel, allFieldsHTML,
    listingShots, listingShotsHTML, FIELD_LABELS, onApiActivity
  };
  document.addEventListener("DOMContentLoaded", initShell);
})();

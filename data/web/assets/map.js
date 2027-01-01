(function () {
  const Z = window.ZZ;
  if (!window.L) return;
  const $ = s => document.querySelector(s);
  const liveState = { live: !Z.isFile, adminLayer: null, districtGeo: null, districts: [], districtSummary: {}, filteredDistricts: {}, points: [], markers: {}, communities: [], mode: "city", layerMode: "city", streetData: null, streetKey: "", detailKey: "", streetMarkers: {}, initialized: false, popupOpen: false, pendingReload: false, districtAutoOff: false };
  const CITY_MAX_ZOOM = 11.2;   // below: district averages only
  const DETAIL_MIN_ZOOM = 15.0; // at/above zoom 15 (street/community resolution): viewport location points
  const URBAN_UNITS = ["金水区", "二七区", "中原区", "管城回族区", "惠济区", "上街区", "郑东新区", "高新区", "经开区", "航空港区"];
  const BUILDING_KINDS = {
    villa: { label: "别墅", icon: "ic-bld-villa" },
    garden: { label: "洋楼", icon: "ic-bld-garden" },
    high: { label: "高层", icon: "ic-bld-high" },
    mid: { label: "小高层", icon: "ic-bld-mid" },
    multi: { label: "多层", icon: "ic-bld-multi" },
    low: { label: "低层", icon: "ic-bld-low" },
    residential: { label: "住宅", icon: "ic-bld-residential" },
  };
  const BUILDING_KIND_ORDER = ["villa", "garden", "high", "mid", "multi", "low", "residential"];
  const DISTRICT_BREAKS = [5000, 7500, 9000, 10500, 14000];
  const DISTRICT_COLORS = ["#0f6f8a", "#2f9e8f", "#8fbf73", "#d9a441", "#e08a4c", "#c8435a"];
  const POI_TYPES = {
    subway: { label: "地铁", icon: "ic-poi-subway", color: "#2563eb", raw: "subway_station", priority: 5 },
    school: { label: "学校", icon: "ic-poi-school", color: "#d97706", raw: "education", priority: 3 },
    hospital: { label: "医院", icon: "ic-poi-hospital", color: "#e11d48", raw: "hospital", priority: 4 },
    park: { label: "公园", icon: "ic-poi-park", color: "#15803d", raw: "park", priority: 2 },
    shopping: { label: "商场", icon: "ic-poi-mall", color: "#7c3aed", raw: "shopping_mall", priority: 1 },
  };
  const POI_TYPE_ORDER = ["subway", "hospital", "school", "park", "shopping"];
  const boot = Z.boot || {};
  const ALIASES = {
    "金水": "金水区", "金水区": "金水区", "二七": "二七区", "二七区": "二七区", "中原": "中原区", "中原区": "中原区",
    "管城": "管城回族区", "管城区": "管城回族区", "管城回族区": "管城回族区", "惠济": "惠济区", "惠济区": "惠济区",
    "上街": "上街区", "上街区": "上街区", "郑东": "郑东新区", "郑东新区": "郑东新区", "高新": "高新区", "高新区": "高新区",
    "经开": "经开区", "经开区": "经开区", "航空港": "航空港区", "航空港区": "航空港区", "新郑": "新郑市", "荥阳": "荥阳市",
    "中牟": "中牟县", "新密": "新密市", "登封": "登封市", "巩义": "巩义市"
  };
  function canonDistrict(value) {
    if (!value) return "";
    const s = String(value).trim();
    if (ALIASES[s]) return ALIASES[s];
    for (const key of Object.keys(ALIASES).sort((a, b) => b.length - a.length)) {
      if (s.includes(key)) return ALIASES[key];
    }
    return s;
  }
  function featureDistrict(f) {
    const p = f.properties || {};
    return canonDistrict(p.district_name || p.DISTRICT || p.name_zh || p.name || p.NAME_2 || p.NAME_1 || p.display_name || "");
  }
  // Region select: one control covering districts, subway catchments and business areas.
  function parseRegion(value) {
    const v = String(value || "");
    if (v.startsWith("b:")) return { business_area: v.slice(2), label: "商圈 · " + v.slice(2) };
    if (v.startsWith("m:")) return { subway_station: v.slice(2), label: "地铁口 · " + v.slice(2) };
    if (v.startsWith("d:")) return { district: v.slice(2), label: v.slice(2) };
    if (v) return { district: v, label: v };
    return { label: "郑州" };
  }
  function regionFilterParams(value) {
    const r = parseRegion(value);
    const p = {};
    if (r.district) p.district = r.district;
    else if (r.business_area) p.business_area = r.business_area;
    else if (r.subway_station) p.subway_station = r.subway_station;
    return p;
  }
  function regionOptionsHtml(districtNames, facets) {
    const names = [...new Set((districtNames || []).map(canonDistrict).filter(n => n && n !== "未标注"))];
    let html = '<option value="">郑州市全部区域</option>';
    html += '<optgroup label="区县">' + names.map(n => `<option value="d:${esc(n)}">${esc(n)}</option>`).join("") + "</optgroup>";
    const subs = (facets && facets.subway_stations) || [];
    if (subs.length) {
      html += '<optgroup label="地铁口（1km 内）">' + subs.map(x =>
        `<option value="m:${esc(x.value)}">${esc(x.value)}（${Z.fmtInt(x.count)}）</option>`).join("") + "</optgroup>";
    }
    const areas = (facets && facets.business_areas) || [];
    if (areas.length) {
      html += '<optgroup label="商圈">' + areas.map(x =>
        `<option value="b:${esc(x.value)}">${esc(x.value)}（${Z.fmtInt(x.count)}）</option>`).join("") + "</optgroup>";
    }
    return html;
  }
  function priceColor(v) {
    if (v == null || Number.isNaN(Number(v))) return "#94a3b8";
    const n = Number(v);
    if (n < 7000) return "#0f6f8a";
    if (n < 10000) return "#2f9e8f";
    if (n < 14000) return "#d9a441";
    if (n < 20000) return "#e08a4c";
    return "#c8435a";
  }
  function choroplethColor(v) {
    if (v == null || Number.isNaN(Number(v))) return "#e2e8f0";
    const n = Number(v);
    for (let i = 0; i < DISTRICT_BREAKS.length; i++) {
      if (n < DISTRICT_BREAKS[i]) return DISTRICT_COLORS[i];
    }
    return DISTRICT_COLORS[DISTRICT_COLORS.length - 1];
  }
  function buildingKindMeta(kind) {
    return BUILDING_KINDS[kind] || BUILDING_KINDS.residential;
  }
  // Mirrors the backend classification in /api/map/locations. Used for list rows
  // (the map's location markers use the per-location modal class from the API).
  function buildingKindOfListing(it) {
    const raw = String((it && it.building_type) || "");
    if (/别墅|联排|独栋|双拼|叠拼/.test(raw)) return "villa";
    const f = Number(it && it.total_floors);
    const hasFloors = Number.isFinite(f) && f > 0;
    const garden = /洋房|洋楼/.test(raw);
    if (hasFloors) {
      if (f >= 12) return "high";
      if (f >= 8) return garden ? "garden" : "mid";
      if (f >= 4) return garden ? "garden" : "multi";
      return garden ? "garden" : "low";
    }
    if (garden) return "garden";
    if (/小高层/.test(raw)) return "mid";
    if (/高层/.test(raw)) return "high";
    if (/多层/.test(raw)) return "multi";
    if (/平房/.test(raw)) return "low";
    if (/塔楼|板塔结合/.test(raw)) return "high";
    return "residential";
  }
  function esc(v) { return Z.esc(v); }

  // 地图显示范围仅限郑州市域：平移/缩放受郑州市界约束，市域外底图由遮罩隐藏
  const map = L.map("map", { zoomControl: false, attributionControl: false, preferCanvas: true, minZoom: 8.5, maxZoom: 18, zoomSnap: .25, maxBounds: [[34.20, 112.66], [35.03, 114.26]], maxBoundsViscosity: 1.0 }).setView([34.747, 113.63], 10.25);
  /* ----------------------------- 本地 OSM 矢量底图 -----------------------------
     2026-12-30：OpenStreetMap 志愿瓦片服务器（tile.openstreetmap.org）对本应用返回
     “App is not following the tile usage policy of OpenStreetMap's volunteer-run servers:
     http://osm.wiki/Blocked”，已完全停用 OSM 在线瓦片/API。
     郑州区域 OSM 底图数据已一次性从 Overpass 下载并转换为本地矢量图层
     （raw/osm/basemap/ → build_osm_basemap.py → data/geo/zz_osm_local_*.geojson）。
     运行时只从本站读取这些文件，底图固定为本地矢量底图（道路/水系/绿地/用地/轨道/地名），
     不请求任何在线瓦片/API。 */
  // 本地 OSM 矢量底图专用 pane（位于遮罩 maskPane 250 之上、业务图层 350 之下）
  const LOCAL_PANE_Z = { localPolyPane: 254, localMinorPane: 256, localBasePane: 260, localLabelsPane: 340, localNamesPane: 440 };
  Object.entries(LOCAL_PANE_Z).forEach(([name, z]) => {
    const pane = map.createPane(name); pane.style.zIndex = z; pane.style.pointerEvents = "none";
  });
  const R = {
    localPoly: L.canvas({ pane: "localPolyPane", padding: 0.3 }),
    localMinor: L.canvas({ pane: "localMinorPane", padding: 0.3 }),
    localBase: L.canvas({ pane: "localBasePane", padding: 0.3 }),
  };
  // 统一的 OSM 名称画布（地名/道路/水系/公园/轨道/用地 + POI 名称）；见 assets/osm_labels.js
  const OSM_LABELS = (window.ZZOSMLabels) ? window.ZZOSMLabels.create({ map, paneName: "localNamesPane" }) : null;
  const LOCAL_STYLE = {
    landuse: { residential: "#f1f3f6", commercial: "#f5eef1", industrial: "#eef0f4", retail: "#f8f0ec", construction: "#f2efe9", farmland: "#f3f5ee", farmyard: "#f3f1ec", quarry: "#eef0f2", cemetery: "#edf3ef", military: "#f1eef0", railway: "#f0f1f4", garages: "#f1f0ef" },
    green: { park: "#d9ecdd", garden: "#d9ecdd", nature_reserve: "#cfe6d6", recreation_ground: "#d9ecdd", forest: "#cfe6d6", wood: "#cfe6d6", grass: "#e2f0e2", meadow: "#e2f0e2", scrub: "#d6e9d8", village_green: "#d9ecdd" },
    roadFill: { motorway: "#e8a9a9", trunk: "#efc2a8", primary: "#f5d6a6", secondary: "#f8e8c2", tertiary: "#ffffff" },
    roadWeight: { motorway: 4.6, trunk: 4.2, primary: 3.8, secondary: 3.3, tertiary: 2.9 },
    waterwayWidth: { river: 2.4, canal: 1.8, stream: 1.2, drain: 1.0 },
  };
  let localBase = null;
  function localRoadStyle(f, casing) {
    const cls = (f.properties && f.properties.cls) || "tertiary";
    const base = cls.replace("_link", "");
    const isLink = /_link$/.test(cls);
    let w = LOCAL_STYLE.roadWeight[base] || 2.8;
    if (isLink) w = Math.max(1.7, w - 1.0);
    if (casing) return { color: "#d3d8e0", weight: w + 1.7, opacity: 0.9, lineCap: "round", lineJoin: "round", fill: false };
    return { color: LOCAL_STYLE.roadFill[base] || "#ffffff", weight: w, opacity: 1, lineCap: "round", lineJoin: "round", fill: false };
  }
  function localLanduseStyle(f) {
    const k = (f.properties && f.properties.kind) || "";
    return { fillColor: LOCAL_STYLE.landuse[k] || "#f1f3f6", fillOpacity: 0.9, color: "#e5e8ed", weight: 0.4, opacity: 0.55 };
  }
  function localGreenStyle(f) {
    const k = (f.properties && f.properties.kind) || "";
    return { fillColor: LOCAL_STYLE.green[k] || "#d9ecdd", fillOpacity: 0.9, color: "#c4dcc9", weight: 0.5, opacity: 0.6 };
  }
  function localWaterStyle() {
    return { fillColor: "#cfe4f2", fillOpacity: 0.96, color: "#b9d4e6", weight: 0.6, opacity: 0.9 };
  }
  function localWaterwayStyle(f) {
    const k = (f.properties && f.properties.kind) || "stream";
    return { color: "#a9cbe0", weight: LOCAL_STYLE.waterwayWidth[k] || 1.2, opacity: 0.9, lineCap: "round", fill: false };
  }
  function localRailStyle(f) {
    const cls = (f.properties && f.properties.cls) || "rail";
    const subway = cls === "subway" || cls === "light_rail";
    return { color: subway ? "#9c8fc4" : "#b6bcc6", weight: subway ? 1.7 : 1.2, opacity: 0.85, dashArray: subway ? "4 3" : "5 3", lineCap: "butt", fill: false };
  }
  function buildLocalLayer(data, styleFn, renderer, pane) {
    return L.geoJSON(data, { renderer, pane, style: styleFn, interactive: false });
  }
  function buildLocalLabels(places) {
    const groups = { towns: L.layerGroup(), suburbs: L.layerGroup(), detail: L.layerGroup(), village: L.layerGroup() };
    const seen = new Set();
    (places.features || []).forEach((f) => {
      const p = f.properties || {};
      const kind = p.place || "";
      const name = p.name || "";
      if (!name || kind === "city" || kind === "hamlet" || name === "郑州市") return;
      let g = null;
      if (kind === "town") g = groups.towns;
      else if (kind === "suburb") g = groups.suburbs;
      else if (kind === "neighbourhood" || kind === "quarter") g = groups.detail;
      else if (kind === "village") g = groups.village;
      if (!g || !f.geometry || !f.geometry.coordinates) return;
      const c = f.geometry.coordinates;
      const key = `${kind}|${name}|${Math.round(c[0] * 300)}|${Math.round(c[1] * 300)}`;
      if (seen.has(key)) return;
      seen.add(key);
      const icon = L.divIcon({ className: "osm-place-label", html: `<span class="opl ${esc(kind)}">${esc(name)}</span>`, iconSize: null, iconAnchor: [0, 0] });
      g.addLayer(L.marker([c[1], c[0]], { icon, pane: "localLabelsPane", interactive: false, keyboard: false }));
    });
    return groups;
  }
  function refreshOsmGroupSummary() {
    const els = Array.from(document.querySelectorAll("[data-osm-group]"));
    const on = els.filter(el => el.checked).length;
    const out = $("#osm-group-summary");
    if (out) out.textContent = on === els.length ? "全部显示" : (on === 0 ? "全部隐藏" : `${on}/${els.length} 类`);
  }
  function updateLocalLabelVisibility() {
    refreshOsmGroupSummary();
    const lb = localBase;
    if (!lb || !lb.ready) return;
    const local = basemapMode === "local";
    if (!OSM_LABELS) return;
    const namesOn = $("#l-osm-names") ? $("#l-osm-names").checked : true;
    const atDetail = zoomMode() === "detail";
    const poiOn = $("#l-poi") ? $("#l-poi").checked : true;
    const groups = {};
    document.querySelectorAll("[data-osm-group]").forEach(el => { groups[el.dataset.osmGroup] = el.checked; });
    OSM_LABELS.setGroups(groups);
    // Overview zooms stay clean: OSM text and POI names return only at street/community resolution.
    OSM_LABELS.setVisible(!!(local && namesOn && atDetail));
    if (local) OSM_LABELS.setPoi(!!(poiOn && atDetail), poiLabelCats());
    scheduleOverlay();
  }
  function ensureMinorRoads() {
    const lb = localBase;
    if (!lb || !lb.ready || basemapMode !== "local") return;
    if (map.getZoom() < 11.6) return;
    if (lb.minorLoaded) {
      if (!map.hasLayer(lb.minorCasing)) { lb.minorCasing.addTo(map); lb.minorLayer.addTo(map); }
      return;
    }
    if (lb.minorLoading) return;
    lb.minorLoading = true;
    const loadMinor = async () => {
      try {
        const data = await fetchLocalGeo("zz_osm_local_roads_minor.geojson");
        if (data && data.features && data.features.length) return data;
        throw new Error("empty");
      } catch (e) {
        console.warn("[local basemap] roads_minor 从 /api/geo 加载失败，将尝试本地数据包", e);
        const bundle = await loadLocalBundle();
        if (bundle && bundle.roads_minor && bundle.roads_minor.features) { lb.bundleUsed = true; return bundle.roads_minor; }
        throw e;
      }
    };
    loadMinor().then((d) => {
      lb.minorCasing = buildLocalLayer(d, (f) => localRoadStyle(f, true), R.localMinor, "localMinorPane");
      lb.minorLayer = buildLocalLayer(d, (f) => localRoadStyle(f, false), R.localMinor, "localMinorPane");
      lb.minorLoaded = true;
      if (OSM_LABELS) OSM_LABELS.setMinorData(d);
      if (basemapMode === "local") { lb.minorCasing.addTo(map); lb.minorLayer.addTo(map); }
    }).catch((e) => { console.warn("[local basemap] roads_minor 加载失败", e); }).finally(() => { lb.minorLoading = false; });
  }
  function applyLocalBaseVisibility() {
    const lb = localBase;
    if (!lb || !lb.ready) return;
    const want = basemapMode === "local";
    lb.layers.forEach((layer) => {
      if (want) { if (!map.hasLayer(layer)) layer.addTo(map); }
      else if (map.hasLayer(layer)) map.removeLayer(layer);
    });
    if (want) {
      updateLocalLabelVisibility();
      ensureMinorRoads();
    } else {
      if (lb.minorCasing) {
        if (map.hasLayer(lb.minorCasing)) map.removeLayer(lb.minorCasing);
        if (map.hasLayer(lb.minorLayer)) map.removeLayer(lb.minorLayer);
      }
      updateLocalLabelVisibility();
    }
  }
  async function fetchLocalGeo(file) {
    // 绝对路径优先；再尝试相对路径（站点挂在子路径/反向代理下时，/api 可能不在根路径）
    const urls = [`/api/geo/${file}`, `/data/geo/${file}`, `api/geo/${file}`, `data/geo/${file}`];
    let lastErr = null;
    for (const u of urls) {
      try {
        const r = await fetch(u, { cache: "no-store" });
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        return await r.json();
      } catch (e) { lastErr = e; }
    }
    throw lastErr || new Error("load failed");
  }
  /* 本地数据包回退：file:// 打开或 /api/geo 不可达时 fetch 会被浏览器拦截，
     但经典 <script> 仍可加载 assets/osm_basemap.js（由 8 个 zz_osm_local_*.geojson 打包，含小类道路）。 */
  let localBundlePromise = null;
  function loadLocalBundle() {
    if (window.ZZ_OSM_LOCAL_BASEMAP) return Promise.resolve(window.ZZ_OSM_LOCAL_BASEMAP);
    if (!localBundlePromise) {
      localBundlePromise = new Promise((resolve) => {
        const s = document.createElement("script");
  s.src = "assets/osm_basemap.js?v=20261231clip1";
        s.async = true;
        s.onload = () => resolve(window.ZZ_OSM_LOCAL_BASEMAP || null);
        s.onerror = () => resolve(null);
        document.head.appendChild(s);
      });
    }
    return localBundlePromise;
  }
  function loadLocalBasemap() {
    if (localBase) return Promise.resolve(localBase.ready);
    const lb = { ready: false, loaded: false, layers: [], labels: {}, minorLoaded: false, minorLoading: false, minorCasing: null, minorLayer: null, failed: [], bundleUsed: false };
    localBase = lb;
    const names = ["landuse", "green", "water", "waterway", "rail", "roads_major", "places"];
    return Promise.all(names.map(async (n) => {
      try {
        const data = await fetchLocalGeo(`zz_osm_local_${n}.geojson`);
        if (!data || !Array.isArray(data.features) || !data.features.length) throw new Error("empty");
        return [n, data];
      } catch (e) { console.warn(`[local basemap] ${n} 从 /api/geo 加载失败，将尝试本地数据包`, e); return [n, null]; }
    })).then(async (rows) => {
      const d = {};
      rows.forEach(([n, data]) => { if (data) d[n] = data; });
      const missing = names.filter((n) => !d[n]);
      if (missing.length) {
        const bundle = await loadLocalBundle();
        if (bundle) {
          missing.forEach((n) => {
            if (bundle[n] && Array.isArray(bundle[n].features) && bundle[n].features.length) { d[n] = bundle[n]; lb.bundleUsed = true; }
          });
        }
      }
      const add = (data, styleFn, renderer, pane) => { if (data) lb.layers.push(buildLocalLayer(data, styleFn, renderer, pane)); };
      add(d.landuse, localLanduseStyle, R.localPoly, "localPolyPane");
      add(d.green, localGreenStyle, R.localPoly, "localPolyPane");
      add(d.water, localWaterStyle, R.localPoly, "localPolyPane");
      add(d.waterway, localWaterwayStyle, R.localBase, "localBasePane");
      add(d.rail, localRailStyle, R.localBase, "localBasePane");
      // 主干道：先画描边（casing），再画填充，形成清晰的道路层级
      add(d.roads_major, (f) => localRoadStyle(f, true), R.localBase, "localBasePane");
      add(d.roads_major, (f) => localRoadStyle(f, false), R.localBase, "localBasePane");
      if (OSM_LABELS) OSM_LABELS.setLocalData(d);
      lb.failed = names.filter((n) => !d[n]);
      lb.loaded = true;
      lb.ready = lb.layers.length >= 4;
      if (lb.ready) applyLocalBaseVisibility();
      return lb.ready;
    });
  }

  /* ----------------------------- 本地 OSM 底图（唯一底图，无在线底图切换） ----------------------------- */
  let basemapMode = "local";
  function mapNotice(html) {
    const b = $("#map-mode"); if (!b) return;
    const prev = b.classList.contains("show") ? b.innerHTML : "";
    b.classList.add("show");
    b.innerHTML = prev ? prev + " " + html : html;
  }
  function setBasemap() {
    if (!(localBase && localBase.ready)) {
      const lb = localBase;
      if (lb && lb.loaded && !lb.retrying) {
        // 确实加载失败：自动重试一次（重新走 fetch + 本地数据包回退）
        lb.retrying = true;
        mapNotice("本地 OSM 矢量底图不可用，正在重试加载…");
        localBase = null;
        loadLocalBasemap().then((ok) => {
          const banner = $("#map-mode");
          if (!ok) { mapNotice("本地 OSM 矢量底图重试后仍不可用，请检查本地服务或数据文件后刷新。"); return; }
          if (banner) { banner.classList.remove("show"); banner.innerHTML = ""; }
          setBasemap();
        }).catch(() => mapNotice("本地 OSM 矢量底图重试失败，请检查本地服务或数据文件后刷新。"));
      }
      return; // 仍在加载中：静默等待，加载完成后 init / applyLocalBaseVisibility 会显示本地底图
    }
    basemapMode = "local";
    map.getContainer().classList.add("bm-local");
    applyLocalBaseVisibility();
  }
  setBasemap();
  map.on("zoomend", () => { updateLocalLabelVisibility(); ensureMinorRoads(); });
  ["districtsPane", "adminPane", "poiPane", "communitiesPane", "pointsPane"].forEach((name, i) => {
    const pane = map.createPane(name); pane.style.zIndex = 350 + i * 20;
    if (name === "districtsPane") pane.style.pointerEvents = "auto";
  });
  [["streetPane", 358], ["districtLabelPane", 362], ["streetLabelPane", 448]].forEach(([name, z]) => {
    const pane = map.createPane(name); pane.style.zIndex = z;
  });
  [["poiIconPane", 434], ["pointLabelPane", 446]].forEach(([name, z]) => {
    const pane = map.createPane(name); pane.style.zIndex = z;
  });
  const selPane = map.createPane("selectionPane"); selPane.style.zIndex = 520; selPane.style.pointerEvents = "none";
  // 市域外遮罩：全球矩形挖去郑州市界（evenodd），位于瓦片层之上、业务图层之下
  const maskPane = map.createPane("maskPane"); maskPane.style.zIndex = 250; maskPane.style.pointerEvents = "none";
  const maskRenderer = L.svg({ pane: "maskPane" });
  async function loadZzMask() {
    try {
      const res = await fetch("/api/geo/zz_osm_admin.geojson"); if (!res.ok) return;
      const geo = await res.json();
      const city = (geo.features || []).find(f => ((f.properties || {}).name === "郑州市"));
      if (!city || !city.geometry) return;
      const world = [[-180, -85], [180, -85], [180, 85], [-180, 85], [-180, -85]];
      const holes = [];
      if (city.geometry.type === "Polygon") holes.push(city.geometry.coordinates[0]);
      else if (city.geometry.type === "MultiPolygon") city.geometry.coordinates.forEach(p => holes.push(p[0]));
      const latlngs = [world.map(([x, y]) => [y, x]), ...holes.map(r => r.map(([x, y]) => [y, x]))];
      L.polygon(latlngs, { renderer: maskRenderer, pane: "maskPane", stroke: false, fill: true, fillColor: "#eef1f5", fillOpacity: 1, interactive: false, fillRule: "evenodd" }).addTo(map);
    } catch (e) { /* optional mask */ }
  }
  loadZzMask();
  // 调试/自动化测试入口（只读引用；不影响页面交互）
  window.__mapGeo = {
    map,
    get localBase() { return localBase; },
    get basemapMode() { return basemapMode; },
    get liveState() { return liveState; },
    get zone() { return zoomMode(); },
    get streetData() { return liveState.streetData; },
    get streetMarkers() { return liveState.streetMarkers; },
    get streetLayer() { return streetLayer; },
    get districtLayer() { return districtLayer; },
    get pointsLayer() { return pointsLayer; },
    get pointLabelLayer() { return pointLabelLayer; },
    get poiLayer() { return poiLayer; },
    get communityLayer() { return communityLayer; },
    get markers() { return liveState.markers; },
    get locationFilter() { return currentFilterParams(); },
    get result() { return resultState; },
    get overlayStats() { return liveState.overlayStats || {}; },
  };
  let districtLayer = null, districtLabelLayer = L.layerGroup(), streetLayer = L.layerGroup(), streetLabelLayer = L.layerGroup(), pointsLayer = L.layerGroup(), pointLabelLayer = L.layerGroup(), communityLayer = L.layerGroup(), poiLayer = L.layerGroup(), adminOverlay = null;
  let poiLoaded = false, communitiesLoaded = false, poiMarkers = [];
  let overlayTimer = 0;
  const resultState = { open: false, scope: { type: "city", key: "", label: "郑州", source: "all" }, filters: { q: "", rooms: "", total: "", unit: "", sort: "recent" }, items: [], total: 0, page: 1, seq: 0, loading: false };
  let streetSeq = 0;
  const homeView = { center: [34.747, 113.63], zoom: 10.25 };

  /* ---------- 选中高亮：点击小区/房源 → 固定右侧栏 + 地图明显标记（不再弹出悬浮窗） ---------- */
  const selectionLayer = L.layerGroup();
  function clearSelectionMarker() {
    selectionLayer.clearLayers();
    if (map.hasLayer(selectionLayer)) map.removeLayer(selectionLayer);
  }
  function markSelection(latlng, label, kind) {
    selectionLayer.clearLayers();
    if (!latlng) { if (map.hasLayer(selectionLayer)) map.removeLayer(selectionLayer); return; }
    const lat = Number(latlng[0]), lon = Number(latlng[1]);
    if (!Number.isFinite(lat) || !Number.isFinite(lon)) return;
    const listing = kind === "listing";
    const icon = L.divIcon({
      className: "sel-pin-icon",
      html: `<div class="sel-marker${listing ? " listing" : ""}"><span class="sel-halo"></span><span class="sel-core"><svg class="ic" aria-hidden="true"><use href="#${listing ? "ic-home" : "ic-pin"}"></use></svg></span><span class="sel-label">${esc(label || "已选中")}</span></div>`,
      iconSize: [0, 0], iconAnchor: [0, 0],
    });
    L.marker([lat, lon], { pane: "selectionPane", icon, interactive: false, keyboard: false, zIndexOffset: 1200 }).addTo(selectionLayer);
    selectionLayer.addTo(map);
  }
  function pointByLocationKey(key) {
    return (liveState.points || []).find(p => p.location_key === key) || null;
  }
  function selectLocationPoint(key, lat, lon) {
    const it = key ? pointByLocationKey(key) : null;
    const la = lat != null ? Number(lat) : (it ? it.lat : null);
    const lo = lon != null ? Number(lon) : (it ? it.lon : null);
    if (la == null || lo == null) return;
    markSelection([la, lo], it ? locTitle(it) : "已选位置", "location");
  }
  function clearSelection() {
    clearSelectionMarker();
    const hadDistrict = !!liveState.selDistrict;
    liveState.selDistrict = null;
    liveState.selStreetKey = null;
    document.querySelectorAll(".result-item.is-selected").forEach(el => el.classList.remove("is-selected"));
    if (hadDistrict) refreshDistrictStyles();
  }
  function zoomMode() {
    const z = map.getZoom();
    return z < CITY_MAX_ZOOM ? "city" : (z < DETAIL_MIN_ZOOM ? "street" : "detail");
  }

  function districtMeta(name) { return liveState.districtSummary[canonDistrict(name)] || null; }
  function districtMetricValue(name, metric) {
    const filtered = liveState.filteredDistricts[name];
    if (metric === "listing" && filtered && filtered.avg_unit_price) return filtered.avg_unit_price;
    const m = districtMeta(name);
    if (!m) return null;
    return metric === "listing" ? (filtered && filtered.avg_unit_price || m.avg_unit_price) : (m.latest_reference_price || m.avg_unit_price);
  }
  function districtStyle(feature) {
    const name = featureDistrict(feature);
    const selected = liveState.selDistrict || parseRegion($("#m-district").value).district || "";
    const metric = $("#m-metric").value;
    const mode = zoomMode();
    return {
      pane: "districtsPane", color: selected && selected === name ? "#0f172a" : "rgba(255,255,255,.88)",
      weight: selected && selected === name ? 2.4 : 1.0, opacity: 1,
      fillColor: choroplethColor(districtMetricValue(name, metric)),
      fillOpacity: mode === "city" ? .72 : (mode === "street" ? .34 : .12)
    };
  }
  function districtPopup(name) {
    const m = districtMeta(name);
    const filtered = liveState.filteredDistricts[name];
    if (!m) return `<div class="district-tip"><strong>${esc(name || "未命名区域")}</strong><span>暂无该区域统计，可能是功能区或边界属性名称未匹配。</span></div>`;
    const mom = m.reference_mom_pct;
    return `<div class="district-tip"><strong>${esc(name)}</strong>
      <div>行情参考均价：<b>${m.latest_reference_price ? Z.fmtInt(m.latest_reference_price) + " 元/㎡" : "—"}</b> ${mom != null ? `<span class="${mom >= 0 ? "up" : "down"}">(${Z.fmtPct(mom)})</span>` : ""}</div>
      <div>挂牌样本均价：<b>${m.avg_unit_price ? Z.fmtInt(Math.round(m.avg_unit_price)) + " 元/㎡" : "—"}</b></div>
      ${filtered && filtered.avg_unit_price ? `<div>当前筛选样本：<b>${Z.fmtInt(Math.round(filtered.avg_unit_price))} 元/㎡</b> · ${Z.fmtInt(filtered.count)} 条</div>` : ""}
      <div>入库挂牌：<b>${Z.fmtInt(m.listing_count)}</b> 条 · 小区 <b>${Z.fmtInt(m.community_count)}</b> 个</div>
      <div style="color:#8b8e83;margin-top:4px">参考周期：${esc(m.reference_period || "—")}</div></div>`;
  }
  function loadDistrictPolygons(geo) {
    liveState.districtGeo = geo;
    if (districtLayer) map.removeLayer(districtLayer);
    districtLayer = L.geoJSON(geo, {
      pane: "districtsPane", style: districtStyle,
      onEachFeature: (feature, layer) => {
        const name = featureDistrict(feature);
        layer.on("click", () => {
          clearSelectionMarker();
          liveState.selDistrict = name;
          refreshDistrictStyles();
          openResults(scopeFromDistrict(name));
        });
      }
    });
    if ($("#l-districts").checked) districtLayer.addTo(map);
  }
  function refreshDistrictStyles() {
    if (districtLayer) districtLayer.setStyle(districtStyle);
    renderDistrictLabels();
    syncLegendMode();
  }

  /* ---------- 缩放分级：市域区县均价 → 区级/街区级街道均价 → 街区/小区级房源点 ---------- */
  function priceShortText(v) {
    if (v == null || !Number.isFinite(Number(v))) return "—";
    const n = Number(v);
    if (n >= 10000) return (n / 10000).toFixed(2).replace(/\.?0+$/, "") + "万/㎡";
    if (n >= 1000) return (n / 1000).toFixed(1).replace(/\.0$/, "") + "千/㎡";
    return Math.round(n) + "元/㎡";
  }
  /* 区县标注锚点：取最大多边形内部的重心（重心落在多边形外时改用内部采样点），
     代替 bbox 中心——后者在凹多边形上会跑到邻区，造成"标识不准"。 */
  function ringAreaCentroid(ring) {
    if (!ring || ring.length < 3) return null;
    let a = 0, cx = 0, cy = 0;
    for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
      const x0 = Number(ring[j][0]), y0 = Number(ring[j][1]);
      const x1 = Number(ring[i][0]), y1 = Number(ring[i][1]);
      const f = x0 * y1 - x1 * y0;
      a += f; cx += (x0 + x1) * f; cy += (y0 + y1) * f;
    }
    if (Math.abs(a) < 1e-12) return null;
    return { x: cx / (3 * a), y: cy / (3 * a), area: Math.abs(a) / 2 };
  }
  function pointInRing(x, y, ring) {
    let inside = false;
    for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
      const xi = Number(ring[i][0]), yi = Number(ring[i][1]);
      const xj = Number(ring[j][0]), yj = Number(ring[j][1]);
      if (((yi > y) !== (yj > y)) && (x < (xj - xi) * (y - yi) / (yj - yi) + xi)) inside = !inside;
    }
    return inside;
  }
  function districtLabelAnchor(feature) {
    const g = feature && feature.geometry;
    if (!g || !g.coordinates) return null;
    const polys = g.type === "Polygon" ? [g.coordinates] : g.type === "MultiPolygon" ? g.coordinates : [];
    let best = null;
    polys.forEach(rings => {
      const c = ringAreaCentroid(rings && rings[0]);
      if (c && (!best || c.area > best.area)) best = Object.assign({ rings }, c);
    });
    if (!best) return null;
    const inside = (x, y) => { let hit = false; best.rings.forEach(r => { if (pointInRing(x, y, r)) hit = !hit; }); return hit; };
    if (inside(best.x, best.y)) return [best.y, best.x];
    let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity;
    best.rings[0].forEach(pt => { const x = Number(pt[0]), y = Number(pt[1]); minX = Math.min(minX, x); maxX = Math.max(maxX, x); minY = Math.min(minY, y); maxY = Math.max(maxY, y); });
    let pick = null, pickD = Infinity;
    const steps = 24;
    for (let i = 1; i < steps; i++) {
      const y = minY + (maxY - minY) * i / steps;
      for (let j = 1; j < steps; j++) {
        const x = minX + (maxX - minX) * j / steps;
        if (!inside(x, y)) continue;
        const d = (x - best.x) * (x - best.x) + (y - best.y) * (y - best.y);
        if (d < pickD) { pickD = d; pick = [y, x]; }
      }
    }
    return pick || [best.y, best.x];
  }
  function renderDistrictLabels() {
    districtLabelLayer.clearLayers();
    if (map.hasLayer(districtLabelLayer)) map.removeLayer(districtLabelLayer);
    const mode = zoomMode();
    if (mode !== "city" || !districtLayer || !($("#l-districts") && $("#l-districts").checked)) return;
    const metric = $("#m-metric") ? $("#m-metric").value : "reference";
    const polyByName = {};
    districtLayer.eachLayer(layer => { polyByName[featureDistrict(layer.feature)] = layer; });
    const candidates = [];
    URBAN_UNITS.forEach(name => {
      const layer = polyByName[name];
      const fd = liveState.filteredDistricts[name];
      const anchor = layer ? districtLabelAnchor(layer.feature) : null;
      const latlng = anchor || (fd && fd.lon != null && fd.lat != null ? [fd.lat, fd.lon] : null);
      const v = districtMetricValue(name, metric);
      if (!latlng || v == null) return;
      candidates.push({ name, latlng, v, functional: !layer });
    });
    // Labels are placed with a tiny collision-avoidance offset so that the ten
    // urban units stay readable at the citywide view. Functional zones have no
    // polygon boundary: their price is shown as a dashed, text-only label.
    const occupied = [];
    // 仅在锚点附近做小范围避让（≤ 52px），保证标注始终落在本区范围内
    const shifts = [[0, 0], [0, -15], [0, 15], [-22, -8], [22, 8], [-22, 8], [22, -8], [0, -30], [0, 30], [-40, 0], [40, 0], [-28, -26], [28, 26], [-28, 26], [28, -26]];
    for (const c of candidates) {
      const shortName = c.name.replace("回族", "");
      const price = priceShortText(c.v);
      const w = Math.max(78, Math.min(166, 28 + c.name.length * 11.5 + price.length * 6.6));
      const h = c.functional ? 54 : 42;
      const p = map.latLngToContainerPoint(c.latlng);
      let chosen = null;
      for (const [dx, dy] of shifts) {
        const box = { l: p.x + dx - w / 2, r: p.x + dx + w / 2, t: p.y + dy - h / 2, b: p.y + dy + h / 2 };
        if (box.r < 14 || box.l > map.getSize().x - 14 || box.b < 10 || box.t > map.getSize().y - 10) continue;
        if (occupied.some(b => !(box.r < b.l || box.l > b.r || box.b < b.t || box.t > b.b))) continue;
        chosen = { dx, dy, box };
        break;
      }
      if (!chosen) continue;
      occupied.push(chosen.box);
      const html = c.functional
        ? `<div><b>${esc(shortName)}</b><span>${price}</span><em>功能区</em></div>`
        : `<div><b>${esc(shortName)}</b><span>${price}</span></div>`;
      const icon = L.divIcon({
        className: "district-price-label" + (c.functional ? " functional" : ""), html,
        iconSize: [w, h], iconAnchor: [w / 2 - chosen.dx, h / 2 - chosen.dy],
      });
      const labelMarker = L.marker(c.latlng, { pane: "districtLabelPane", interactive: true, keyboard: true, icon, title: `${c.name} · ${price} · 查看该区域房源列表` });
      labelMarker.on("click", () => {
        clearSelectionMarker();
        liveState.selDistrict = c.name;
        refreshDistrictStyles();
        openResults(scopeFromDistrict(c.name));
      });
      labelMarker.addTo(districtLabelLayer);
    }
    districtLabelLayer.addTo(map);
  }
  function streetPopupHTML(s) {
    const validNote = s.valid_price_count != null && s.valid_price_count !== s.count
      ? ` · 均价样本 ${Z.fmtInt(s.valid_price_count)} 条（异常/低价不计）` : "";
    return `<div class="loc-pop street-pop">
      <div class="pop-src">${esc(s.district_name || "区域未标注")} · <span class="loc-badge">街道/板块均价</span></div>
      <div class="pop-title">${esc(s.name)}</div>
      <div class="pop-price">${Z.fmtInt(Math.round(s.avg_unit_price || 0))} 元/㎡<span class="loc-count">${Z.fmtInt(s.count)} 条记录</span></div>
      <div class="pop-meta">单价区间 ${Z.fmtInt(Math.round(s.min_unit_price || 0))}–${Z.fmtInt(Math.round(s.max_unit_price || 0))} 元/㎡ · 二手房 ${Z.fmtInt(s.n_ershoufang || 0)} 条 · 新房 ${Z.fmtInt(s.n_xinfang || 0)} 个楼盘${validNote}</div>
      <button type="button" class="street-zoom-btn" data-street="${esc(s.street_key)}">放大到街区级查看具体房源 →</button>
    </div>`;
  }
  function renderStreets(streets) {
    streetLayer.clearLayers();
    liveState.streetMarkers = {};
    (streets || []).forEach(s => {
      if (s.lon == null || s.lat == null) return;
      const n = Math.max(1, Number(s.count) || 1);
      const radius = Math.max(4.2, Math.min(17, 3.8 + Math.log2(n + 1) * 1.8));
      const marker = L.circleMarker([s.lat, s.lon], {
        pane: "streetPane", radius, weight: 1.4, color: "#ffffff", opacity: .95,
        fillColor: priceColor(s.avg_unit_price), fillOpacity: .9, bubblingMouseEvents: false,
      });
      marker.on("click", () => {
        liveState.selDistrict = null;
        liveState.selStreetKey = s.street_key;
        markSelection([s.lat, s.lon], `${s.name || "街道"} · ${Z.fmtInt(Math.round(s.avg_unit_price || 0))} 元/㎡ · ${Z.fmtInt(n)} 条`, "location");
        openResults(scopeFromStreet(s));
      });
      liveState.streetMarkers[s.street_key] = marker;
      marker.addTo(streetLayer);
    });
  }
  function refreshStreetLabels() {
    streetLabelLayer.clearLayers();
    if (map.hasLayer(streetLabelLayer)) map.removeLayer(streetLabelLayer);
    if (zoomMode() !== "street" || !liveState.streetData || !($("#l-streets") && $("#l-streets").checked)) return;
    const z = map.getZoom();
    const maxLabels = z < 12 ? 28 : (z < 12.5 ? 55 : 92);
    const bounds = map.getBounds().pad(.05);
    const mapSize = map.getSize();
    const boxes = [];
    for (const s of (liveState.streetData.streets || [])) {
      if (s.lon == null || s.lat == null || !bounds.contains([s.lat, s.lon])) continue;
      const price = priceShortText(s.avg_unit_price);
      const w = Math.min(200, 32 + String(s.name).length * 11 + price.length * 7);
      const pt = map.latLngToContainerPoint([s.lat, s.lon]);
      const box = { left: pt.x - w / 2, right: pt.x + w / 2, top: pt.y - 10, bottom: pt.y + 10 };
      if (box.left < 4 || box.right > mapSize.x - 4 || box.top < 4 || box.bottom > mapSize.y - 4) continue;
      if (boxes.some(b => !(box.right < b.left || box.left > b.right || box.bottom < b.top || box.top > b.bottom))) continue;
      boxes.push(box);
      const marker = L.marker([s.lat, s.lon], {
        pane: "streetLabelPane", keyboard: false, zIndexOffset: 200,
        icon: L.divIcon({ className: "street-price-label", html: `<div><i class="sl-dot" style="background:${priceColor(s.avg_unit_price)}"></i><b>${esc(s.name)}</b><em>${price}</em></div>`, iconSize: [w, 20], iconAnchor: [w / 2, 10] }),
      }).addTo(streetLabelLayer);
      marker.on("click", () => {
        liveState.selDistrict = null;
        liveState.selStreetKey = s.street_key;
        markSelection([s.lat, s.lon], `${s.name || "街道"} · ${Z.fmtInt(Math.round(s.avg_unit_price || 0))} 元/㎡`, "location");
        openResults(scopeFromStreet(s));
      });
      if (streetLabelLayer.getLayers().length >= maxLabels) break;
    }
    if (streetLabelLayer.getLayers().length) streetLabelLayer.addTo(map);
  }
  async function loadStreetData(force) {
    const params = currentFilterParams();
    const key = JSON.stringify(params);
    if (!force && liveState.streetData && liveState.streetKey === key) return liveState.streetData;
    const seq = ++streetSeq;
    let data = null;
    if (liveState.live) {
      try { data = await Z.apiGet("/api/map/streets", params); }
      catch (e) { switchOffline(); }
    }
    if (!data) data = { streets: [], districts: [], total_listings: 0 };
    if (seq !== streetSeq) return liveState.streetData || data;
    liveState.streetData = data;
    liveState.streetKey = key;
    liveState.filteredDistricts = {};
    (data.districts || []).forEach(d => { if (d.district_name) liveState.filteredDistricts[d.district_name] = d; });
    renderStreets(data.streets || []);
    refreshDistrictStyles();
    return data;
  }
  function updateHud() {
    const mode = liveState.mode || zoomMode();
    const d = $("#m-district") ? parseRegion($("#m-district").value).label : "郑州";
    const s = $("#m-source") ? $("#m-source").value : "";
    const t = $("#m-type") ? $("#m-type").value : "";
    const filterBits = [d || "郑州", s ? Z.sourceShort(s) : "全部来源", t ? (Z.typeLabel ? Z.typeLabel(t) : t) : "全部类型"];
    let n = 0, extra = "";
    if (mode === "city") {
      n = liveState.streetData && liveState.streetData.total_listings != null ? liveState.streetData.total_listings : (liveState.live ? 0 : ((boot.summary && boot.summary.counts && boot.summary.counts.listings) || 0));
      extra = "市域 · 区县均价";
    } else if (mode === "street") {
      const list = (liveState.streetData && liveState.streetData.streets) || [];
      n = liveState.streetData && liveState.streetData.total_listings != null ? liveState.streetData.total_listings : 0;
      extra = `区级/街道 · ${Z.fmtInt(Object.keys(liveState.streetMarkers).length)} 个街道/板块`;
    } else {
      const items = liveState.points || [];
      n = items.reduce((sum, x) => sum + (Number(x.count) || 0), 0);
      extra = `街区/小区 · ${Z.fmtInt(items.length)} 个位置`;
    }
    $("#hud-count").textContent = Z.fmtInt(n);
    $("#hud-scope").textContent = filterBits.concat([extra]).join(" · ");
    const unit = { city: "套房源 · 区县均价", street: "套房源 · 街道均价", detail: "当前视野房源" }[mode] || "当前视野房源";
    if ($("#hud-unit")) $("#hud-unit").textContent = unit;
  }
  function applyPoiVisibility() {
    const allow = zoomMode() === "detail" && !!($("#l-poi") && $("#l-poi").checked);
    if (allow && poiLoaded) { if (!map.hasLayer(poiLayer)) poiLayer.addTo(map); } else if (map.hasLayer(poiLayer)) map.removeLayer(poiLayer);
    syncLayerAuxState();
    if (localBase && localBase.ready) updateLocalLabelVisibility();
    else scheduleOverlay();
  }
  function syncLayerAuxState() {
    const scale = $("#district-scale");
    if (scale) scale.hidden = !($("#l-districts") && $("#l-districts").checked);
    const chipBox = $("#poi-filter");
    if (chipBox) {
      const on = !!($("#l-poi") && $("#l-poi").checked);
      chipBox.classList.toggle("is-disabled", !on);
      chipBox.querySelectorAll("[data-poi-cat]").forEach(el => { el.disabled = !on; });
    }
    syncLegendMode();
  }
  function syncLegendMode() {
    const mode = zoomMode();
    const districtOn = !!($("#l-districts") && $("#l-districts").checked);
    const showDistrict = districtOn && mode === "city";
    const d = $("#legend-district"), p = $("#legend-price");
    if (d) d.hidden = !showDistrict;
    if (p) p.hidden = showDistrict;
    const metric = $("#legend-district-metric");
    if (metric) metric.textContent = (($("#m-metric") && $("#m-metric").value === "listing") ? "挂牌样本均价" : "行情参考均价") + " · 元/㎡";
  }
  function poiCatsFromChips() {
    const chips = document.querySelectorAll("[data-poi-cat]");
    if (!chips.length) return null;
    const out = {};
    chips.forEach(el => { out[el.dataset.poiCat] = el.checked; });
    return out;
  }
  function poiLabelCats() {
    const chip = poiCatsFromChips() || {};
    const out = {};
    Object.entries(POI_TYPES).forEach(([key, cfg]) => { out[cfg.raw] = chip[key] !== false; });
    return out;
  }
  function poiChipOn(key) {
    const el = document.querySelector('[data-poi-cat="' + key + '"]');
    return !el || el.checked;
  }
  function syncCommunityVisibility() {
    const allow = zoomMode() === "detail" && !!($("#l-communities") && $("#l-communities").checked) && communitiesLoaded;
    if (allow) { if (!map.hasLayer(communityLayer)) communityLayer.addTo(map); } else if (map.hasLayer(communityLayer)) map.removeLayer(communityLayer);
    syncVectorPaneInteractivity();
  }
  function setPaneCanvasInteractive(paneName, active) {
    const pane = map.getPane(paneName); if (!pane) return;
    pane.querySelectorAll("canvas").forEach(c => { c.style.pointerEvents = active ? "auto" : "none"; });
  }
  function syncVectorPaneInteractivity() {
    // Canvas renderers keep their canvas after the last layer is removed; make
    // inactive canvases transparent to pointer events so labels/layers below stay clickable.
    setPaneCanvasInteractive("districtsPane", !!(districtLayer && map.hasLayer(districtLayer) && $("#l-districts") && $("#l-districts").checked));
    setPaneCanvasInteractive("streetPane", map.hasLayer(streetLayer));
    setPaneCanvasInteractive("communitiesPane", map.hasLayer(communityLayer));
    setPaneCanvasInteractive("pointsPane", map.hasLayer(pointsLayer));
    setPaneCanvasInteractive("adminPane", !!adminOverlay && map.hasLayer(adminOverlay));
  }
  function syncZoomLayers() {
    const mode = zoomMode();
    const prevMode = liveState.layerMode || "city";
    // At street/detail resolution the district average surface steps out of the
    // way by default; zooming back to the city view restores it automatically.
    if (mode !== "city" && prevMode === "city" && $("#l-districts") && $("#l-districts").checked) {
      $("#l-districts").checked = false;
      liveState.districtAutoOff = true;
    }
    if (mode === "city" && prevMode !== "city" && liveState.districtAutoOff) {
      if ($("#l-districts")) $("#l-districts").checked = true;
      liveState.districtAutoOff = false;
    }
    liveState.layerMode = mode;
    liveState.mode = mode;
    const districtsOn = !!($("#l-districts") && $("#l-districts").checked);
    if (districtLayer) {
      districtLayer.setStyle(districtStyle);
      if (districtsOn) { if (!map.hasLayer(districtLayer)) districtLayer.addTo(map); } else if (map.hasLayer(districtLayer)) map.removeLayer(districtLayer);
    }
    renderDistrictLabels();
    const streetOn = mode === "street" && !!($("#l-streets") && $("#l-streets").checked);
    if (streetOn) { if (!map.hasLayer(streetLayer)) streetLayer.addTo(map); refreshStreetLabels(); }
    else { if (map.hasLayer(streetLayer)) map.removeLayer(streetLayer); streetLabelLayer.clearLayers(); if (map.hasLayer(streetLabelLayer)) map.removeLayer(streetLabelLayer); }
    const listingsOn = mode === "detail" && !!($("#l-listings") && $("#l-listings").checked);
    if (listingsOn) { if (!map.hasLayer(pointsLayer)) pointsLayer.addTo(map); } else if (map.hasLayer(pointsLayer)) map.removeLayer(pointsLayer);
    applyPoiVisibility();
    syncCommunityVisibility();
    syncLayerAuxState();
    syncVectorPaneInteractivity();
    if (mode !== "detail") {
      pointLabelLayer.clearLayers();
      if (map.hasLayer(pointLabelLayer)) map.removeLayer(pointLabelLayer);
    }
    updateHud();
    scheduleOverlay();
  }
  async function refreshPriceView(force) {
    if (force) { liveState.streetKey = ""; liveState.detailKey = ""; }
    const requested = zoomMode();
    await loadStreetData(force);
    const mode = zoomMode();
    if (mode !== requested) return refreshPriceView(force);
    liveState.mode = mode;
    syncZoomLayers();
    if (mode === "detail") {
    await loadPoints(false, !!force);
    } else {
      liveState.points = []; liveState.markers = {}; pointsLayer.clearLayers(); liveState.detailKey = "";
      updateHud();
    }
  }

  /* ---------- 所有房源按位置聚合：楼栋 / 小区 / 商圈 / 区县 ---------- */
  function locTitle(loc) {
    if (loc.building_name) return (loc.community_name || "未命名小区") + " · " + loc.building_name;
    if (loc.geo_level === "project") return loc.community_name || "新房楼盘";
    if (loc.geo_level === "district") return (loc.district_name || "郑州") + " · 区县兜底位置";
    if (loc.geo_level === "business_area") return (loc.district_name ? loc.district_name + " · " : "") + (loc.business_area || "商圈") + "（商圈兜底）";
    return loc.community_name || loc.business_area || loc.district_name || "房源位置";
  }
  function locBadge(loc) {
    const level = loc.geo_level || "community";
    return level === "building" ? "楼栋" : level === "community" ? "小区" : level === "business_area" ? "商圈" : level === "project" ? "楼盘" : "区县";
  }
  function priceParts(it) {
    const isX = (it.property_type || "ershoufang") === "xinfang";
    const ex = it.extra || {};
    const unit = it.unit_price_yuan_sqm, total = it.total_price_wan;
    if (isX) {
      if (unit != null) {
        return {
          main: Z.fmtInt(Math.round(unit)) + " 元/㎡",
          sub: total != null ? "总价 " + Z.trimNum(total, 1) + " 万起" : (ex.total_price_range || "参考均价")
        };
      }
      if (total != null) {
        return {
          main: "总价 " + Z.trimNum(total, 1) + " 万起",
          sub: ex.total_price_range || "参考总价"
        };
      }
      return { main: "价格待定", sub: ex.total_price_range || "" };
    }
    return {
      main: total != null ? Z.trimNum(total, 1) + " 万" : "价格待定",
      sub: unit != null ? Z.fmtInt(Math.round(unit)) + " 元/㎡" : ""
    };
  }
  function priceQualityChip(it) {
    const ex = it.extra || {};
    const q = it.price_quality || ex.price_quality;
    if (!q || !["corrected", "suspect", "low"].includes(q)) return "";
    const labels = { corrected: "价格已修正", suspect: "价格存疑", low: "低价异常" };
    const note = ex.price_quality_note || ex.price_correction || "";
    return `<span class="li-status li-quality li-quality-${esc(q)}"${note ? ` title="${esc(note)}"` : ""}>${labels[q]}</span>`;
  }
  function listingRowHTML(it) {
    const isX = (it.property_type || "ershoufang") === "xinfang";
    const ex = it.extra || {};
    const meta = [it.layout, it.area_sqm ? Z.trimNum(it.area_sqm, 1) + "㎡" : "", it.floor_desc, it.total_floors ? "共" + it.total_floors + "层" : "", it.build_year ? it.build_year + "年" : "", it.orientation, it.decoration, it.building_type, it.building_name || ""].filter(Boolean).join(" · ");
    const price = priceParts(it);
    const allHtml = window.ZZ && Z.allFieldsHTML ? Z.allFieldsHTML(it) : "";
    const nFields = (allHtml.match(/<tr>/g) || []).length;
    const loanKey = window.ZZ_LOAN && typeof window.ZZ_LOAN.register === "function" ? window.ZZ_LOAN.register(it) : "";
    return `<div class="loc-item">
      <div class="li-row">
        <span class="li-price">${price.main}<em>${price.sub}${isX && ex.status ? " · " + esc(ex.status) : ""}</em></span>
        <span class="li-main"><b>${esc(it.title || it.community_name || "房源")}</b><i>${esc(meta)}</i>
          <span class="li-flags"><span class="li-type ${isX ? "xf" : ""}">${isX ? "新房楼盘" : "二手房"}</span>${ex.status ? `<span class="li-status">${esc(ex.status)}</span>` : ""}${it.house_age != null ? `<span class="li-status">房龄 ${esc(it.house_age)} 年</span>` : ""}${priceQualityChip(it)}${loanKey ? `<button type="button" class="li-loan" data-loan-key="${esc(loanKey)}">贷款计算</button>` : ""}</span>
        </span>
        <a class="li-src" href="${esc(it.url || "#")}" target="_blank" rel="noopener">${esc(Z.sourceShort(it.source))} ↗</a>
      </div>
      ${window.ZZ && Z.listingShotsHTML ? Z.listingShotsHTML(it) : ""}
      ${allHtml ? `<details class="li-details"><summary>查看全部字段（${nFields} 项）</summary>${allHtml}</details>` : ""}
    </div>`;
  }
  function locationPopupHTML(loc, key) {
    const count = loc.count != null ? loc.count : (loc.listing_count || 0);
    const avg = loc.avg_unit_price;
    const kind = loc.building_kind || (loc._items && loc._items[0] ? buildingKindOfListing(loc._items[0]) : "residential");
    const kindMeta = buildingKindMeta(kind);
    const kindBits = [];
    kindBits.push(`<span class="pk-chip" style="--c:${priceColor(avg)}"><svg class="bld-glyph" aria-hidden="true"><use href="#${kindMeta.icon}"></use></svg>${esc(kindMeta.label)}</span>`);
    if (loc.building_type) kindBits.push(`<span>建筑类型：${esc(loc.building_type)}</span>`);
    if (loc.avg_total_floors) kindBits.push(`<span>约 ${esc(Z.trimNum(loc.avg_total_floors, 1))} 层</span>`);
    let range = "";
    if (loc.min_unit_price) {
      const minP = Z.fmtInt(Math.round(loc.min_unit_price));
      const maxP = loc.max_unit_price ? Z.fmtInt(Math.round(loc.max_unit_price)) : minP;
      range = minP === maxP ? `单价 ${minP} 元/㎡` : `单价 ${minP}–${maxP} 元/㎡`;
    }
    const mix = loc.n_xinfang != null || loc.n_ershoufang != null
      ? `<div class="pop-meta">房源构成：${Z.fmtInt(loc.n_ershoufang || 0)} 条二手房记录 · ${Z.fmtInt(loc.n_xinfang || 0)} 个新房楼盘记录</div>` : "";
    const validNote = loc.valid_price_count != null && loc.valid_price_count !== count
      ? `<div class="pop-meta">均价按 ${Z.fmtInt(loc.valid_price_count)} 条有效价格样本计算（异常/低价/未标价不计）</div>` : "";
    return `<div class="loc-pop">
      <div class="pop-src">${esc(loc.district_name || "区域未标注")}${loc.business_area ? " · " + esc(loc.business_area) : ""} · <span class="loc-badge">${locBadge(loc)}</span></div>
      <div class="pop-title">${esc(locTitle(loc))}</div>
      <div class="pop-price">${avg ? Z.fmtInt(Math.round(avg)) + " 元/㎡" : "均价暂无"}<span class="loc-count">${Z.fmtInt(count)} 套房源</span></div>
      <div class="pop-kind">${kindBits.join("")}</div>
      ${range ? `<div class="pop-meta">${range}</div>` : ""}
      ${mix}
      ${validNote}
      <button type="button" class="street-zoom-btn loc-list-btn">在右侧列表查看该位置全部房源 →</button>
      <div class="loc-list" data-key="${esc(key)}"><div class="loc-loading">正在加载该位置房源…</div></div>
      <div class="loc-more-wrap"></div>
    </div>`;
  }
  // Leaflet measures the popup when it opens, before the async listing rows
  // exist.  Re-measure after rows arrive so the taller content stays on screen
  // (and Leaflet can apply its max-height/scroll limit).
  function relayoutOpenPopup(el) {
    const pop = map._popup;
    if (!pop || pop.getElement() !== el) return;
    // Do not call popup.update(): it re-renders the original content (the
    // loading placeholder) and would wipe the rows we just inserted.
    if (typeof pop._updateLayout === "function") pop._updateLayout();
    if (typeof pop._adjustPan === "function") pop._adjustPan();
  }
  async function loadLocationPage(el, key, page, append, offlineItems) {
    const box = el.querySelector(".loc-list"), wrap = el.querySelector(".loc-more-wrap");
    if (!box) return;
    if (!append) box.innerHTML = '<div class="loc-loading">正在加载该位置房源…</div>';
    if (offlineItems) {
      box.innerHTML = offlineItems.map(listingRowHTML).join("") || '<div class="loc-empty">该位置暂无房源。</div>';
      if (wrap) wrap.innerHTML = `<div class="loc-end">离线样例：该位置共 ${Z.fmtInt(offlineItems.length)} 套样本</div>`;
      relayoutOpenPopup(el);
      return;
    }
    try {
      const data = await Z.apiGet("/api/map/location-listings", Object.assign({ location_key: key, page, page_size: 30 }, currentFilterParams()));
      const items = data.items || [];
      const html = items.map(listingRowHTML).join("");
      if (append) box.insertAdjacentHTML("beforeend", html);
      else box.innerHTML = html || '<div class="loc-empty">该位置暂无符合当前筛选的房源。</div>';
      const shown = box.querySelectorAll(".loc-item").length;
      if (wrap) {
        if (data.total > shown) {
          wrap.innerHTML = `<button type="button" class="loc-more">加载更多（已显示 ${Z.fmtInt(shown)} / ${Z.fmtInt(data.total)} 套）</button>`;
          wrap.querySelector(".loc-more").addEventListener("click", () => loadLocationPage(el, key, page + 1, true));
        } else {
          wrap.innerHTML = data.total > 30 ? `<div class="loc-end">已显示全部 ${Z.fmtInt(data.total)} 套</div>` : "";
        }
      }
    } catch (e) {
      if (!append) box.innerHTML = `<div class="loc-empty">加载失败：${esc(e && e.message ? e.message : e)}</div>`;
    } finally {
      relayoutOpenPopup(el);
    }
  }
  function currentFilterParams() {
    const params = {};
    const val = id => { const el = $("#" + id); return el ? el.value : ""; };
    if (val("m-source")) params.source = val("m-source");
    Object.assign(params, regionFilterParams(val("m-district")));
    if (val("m-min")) params.price_min = val("m-min");
    if (val("m-max")) params.price_max = val("m-max");
    if (val("m-rooms")) params.rooms = val("m-rooms");
    [["m-type", "property_type"], ["m-status", "status"], ["m-orientation", "orientation"], ["m-decoration", "decoration"],
      ["m-building", "building_type"], ["m-floor", "floor_level"], ["m-floor-exact", "floor_exact"],
      ["m-tf-min", "total_floors_min"], ["m-tf-max", "total_floors_max"],
      ["m-tp-min", "total_price_min"], ["m-tp-max", "total_price_max"]].forEach(([id, key]) => {
      const v = val(id); if (v !== "") params[key] = v;
    });
    const rng = (id, key) => {
      const sel = $("#" + id); if (!sel || !sel.value) return;
      const opt = sel.options[sel.selectedIndex];
      if (opt && opt.dataset.min) params[key + "_min"] = opt.dataset.min;
      if (opt && opt.dataset.max) params[key + "_max"] = opt.dataset.max;
    };
    rng("m-build", "build_year"); rng("m-age", "house_age"); rng("m-area", "area");
    return params;
  }
  function renderPoints(items) {
    pointsLayer.clearLayers();
    liveState.markers = {};
    items.forEach(it => {
      if (it.lon == null || it.lat == null) return;
      const n = Math.max(1, Number(it.count) || 1);
      const radius = Math.max(2.8, Math.min(11, 2.2 + Math.sqrt(n) * .92));
      const marker = L.circleMarker([it.lat, it.lon], {
        pane: "pointsPane", radius, weight: 1.2, color: "#ffffff", opacity: .95,
        fillColor: priceColor(it.avg_unit_price), fillOpacity: .92, bubblingMouseEvents: false,
      });
      marker.on("click", () => {
        liveState.selDistrict = null;
        liveState.selStreetKey = null;
        markSelection([it.lat, it.lon], locTitle(it), "location");
        openResults(scopeFromLocation(it));
      });
      marker.addTo(pointsLayer);
      liveState.markers[it.location_key] = marker;
    });
    liveState.mode = "detail";
    updateHud();
    scheduleOverlay();
  }

  /* ---------- 楼型/价格标签与核心 POI 图标：统一避让 OSM 名称 ---------- */
  function scheduleOverlay() {
    clearTimeout(overlayTimer);
    overlayTimer = setTimeout(renderPointOverlay, 90);
  }
  function setMarkerShown(marker, shown) {
    const el = marker.getElement();
    if (el) el.style.display = shown ? "" : "none";
  }
  function boxHits(box, boxes) {
    return boxes.some(b => box[0] < b[2] && box[2] > b[0] && box[1] < b[3] && box[3] > b[1]);
  }
  function renderPointOverlay() {
    overlayTimer = 0;
    pointLabelLayer.clearLayers();
    if (map.hasLayer(pointLabelLayer)) map.removeLayer(pointLabelLayer);
    const detail = zoomMode() === "detail";
    const poiAllowed = detail && $("#l-poi") && $("#l-poi").checked;
    if (!detail) {
      poiMarkers.forEach(m => setMarkerShown(m, false));
      liveState.overlayStats = { visiblePoi: 0, labels: 0, kinds: {} };
      return;
    }
    const size = map.getSize();
    if (!size.x || !size.y) return;
    if (OSM_LABELS && typeof OSM_LABELS.drawNow === "function") {
      try { OSM_LABELS.drawNow(); } catch (e) { /* labels are optional */ }
    }
    const occupied = ((OSM_LABELS && typeof OSM_LABELS.getPlacedBoxes === "function") ? OSM_LABELS.getPlacedBoxes() : [])
      .map(b => [b[0], b[1], b[2], b[3]]);
    const fits = (box) => !(box[0] < 4 || box[2] > size.x - 4 || box[1] < 4 || box[3] > size.y - 4) && !boxHits(box, occupied);

    // 1) Core POI icon badges (subway → hospital → school → park → mall priority).
    let visiblePoi = 0;
    const orderedPoi = poiMarkers.slice().sort((a, b) => {
      const pa = (POI_TYPES[a._poiKey] || {}).priority || 0;
      const pb = (POI_TYPES[b._poiKey] || {}).priority || 0;
      return pb - pa;
    });
    for (const m of orderedPoi) {
      const allowed = poiAllowed && poiChipOn(m._poiKey);
      if (!allowed) { setMarkerShown(m, false); continue; }
      const pt = map.latLngToContainerPoint(m.getLatLng());
      const box = [pt.x - 12, pt.y - 12, pt.x + 12, pt.y + 12];
      if (!fits(box)) { setMarkerShown(m, false); continue; }
      occupied.push(box);
      setMarkerShown(m, true);
      visiblePoi += 1;
    }

    // 2) Compact building-type icon + price labels. At dense street/community
    //    zooms only a collision-free, priority-ordered subset is shown; zooming
    //    in reveals more. The full type name is in the tooltip/title and popup.
    const placed = [];
    const kindCounts = {};
    const items = (liveState.points || []).slice().sort((a, b) => {
      const ca = Number(a.count) || 0, cb = Number(b.count) || 0;
      if (cb !== ca) return cb - ca;
      return String(a.location_key || "").localeCompare(String(b.location_key || ""));
    });
    const listingsOn = !$("#l-listings") || $("#l-listings").checked;
    const currentZoom = map.getZoom();
    const maxLabels = currentZoom < 15.6 ? 32 : (currentZoom < 16.6 ? 48 : (currentZoom < 17.5 ? 80 : 130));
    let labelCount = 0;
    if (listingsOn) for (const it of items) {
      if (labelCount >= maxLabels) break;
      if (it.lon == null || it.lat == null) continue;
      const kind = it.building_kind || "residential";
      const meta = buildingKindMeta(kind);
      const priceFull = priceShortText(it.avg_unit_price);
      const price = priceFull.replace("/㎡", "");
      const w = Math.max(62, Math.ceil(36 + price.length * 5.8));
      const h = 24;
      const n = Math.max(1, Number(it.count) || 1);
      const radius = Math.max(2.8, Math.min(11, 2.2 + Math.sqrt(n) * .92));
      const pt = map.latLngToContainerPoint([it.lat, it.lon]);
      if (pt.x < -120 || pt.y < -40 || pt.x > size.x + 120 || pt.y > size.y + 40) continue;
      const dxAB = radius + w / 2 + 5;
      const dyAB = radius + h / 2 + 5;
      const candidates = [[0, -dyAB], [dxAB, 0], [-dxAB, 0], [0, dyAB]];
      let chosen = null;
      for (const [dx, dy] of candidates) {
        const box = [pt.x + dx - w / 2, pt.y + dy - h / 2, pt.x + dx + w / 2, pt.y + dy + h / 2];
        if (box[0] < 6 || box[2] > size.x - 6 || box[1] < 6 || box[3] > size.y - 6) continue;
        if (boxHits(box, occupied) || boxHits(box, placed)) continue;
        chosen = { dx, dy, box };
        break;
      }
      if (!chosen) continue;
      placed.push(chosen.box);
      occupied.push(chosen.box);
      const html = `<div class="bldg-label" data-kind="${esc(kind)}" style="--pc:${priceColor(it.avg_unit_price)}" title="${esc(meta.label)} · ${esc(priceFull)} · ${Z.fmtInt(n)} 套房源"><span class="bl-icon"><svg class="bld-glyph" aria-hidden="true"><use href="#${meta.icon}"></use></svg></span><span class="bl-text"><em>${esc(price)}</em></span></div>`;
      const icon = L.divIcon({
        className: "bldg-marker", html, iconSize: [w, h], iconAnchor: [w / 2 - chosen.dx, h / 2 - chosen.dy],
      });
      const labelMarker = L.marker([it.lat, it.lon], {
        pane: "pointLabelPane", keyboard: true, icon, title: `${meta.label} · ${priceFull} · ${Z.fmtInt(n)} 套房源`,
      });
      labelMarker.on("click", (e) => {
        if (e && e.originalEvent) L.DomEvent.stopPropagation(e.originalEvent);
        liveState.selDistrict = null;
        liveState.selStreetKey = null;
        markSelection([it.lat, it.lon], locTitle(it), "location");
        openResults(scopeFromLocation(it));
      });
      labelMarker.addTo(pointLabelLayer);
      labelCount += 1;
      kindCounts[kind] = (kindCounts[kind] || 0) + 1;
    }
    if (labelCount) pointLabelLayer.addTo(map);
    liveState.overlayStats = { visiblePoi, labels: labelCount, kinds: kindCounts };
  }

  let pointsSeq = 0;
  async function loadPoints(fit, force) {
    if (zoomMode() !== "detail") {
      liveState.points = []; liveState.markers = {}; pointsLayer.clearLayers(); liveState.detailKey = "";
      updateHud();
      return;
    }
    const params = currentFilterParams();
    params.limit = 16000;
    const vb = map.getBounds().pad(.02);
    params.bbox = [vb.getWest(), vb.getSouth(), vb.getEast(), vb.getNorth()].map(x => x.toFixed(5)).join(",");
    const key = JSON.stringify(params);
    if (!force && liveState.detailKey === key) return;
    liveState.detailKey = key;
    const seq = ++pointsSeq;
    let items = [];
    if (liveState.live) {
      try {
        const data = await Z.apiGet("/api/map/locations", params);
        items = data.items || [];
      } catch (e) { switchOffline(); items = offlineLocations(params); }
    } else { items = offlineLocations(params); }
    if (seq !== pointsSeq) return; // superseded by a newer filter/reset request
    if (zoomMode() !== "detail") return;
    liveState.points = items;
    renderPoints(items);
    if (fit && items.length) {
      const b = L.latLngBounds(items.map(it => [it.lat, it.lon]));
      if (b.isValid()) map.fitBounds(b.pad(.26), { maxZoom: 13 });
    }
  }
  function offlineLocations(params) {
    const raw = (boot.samples || []).filter(it => it.lon != null).filter(it => {
      if (params.source && it.source !== params.source) return false;
      if (params.district && it.district !== params.district) return false;
      if (params.price_min && !(it.unit_price >= Number(params.price_min))) return false;
      if (params.price_max && !(it.unit_price <= Number(params.price_max))) return false;
      if (params.rooms) {
        const m = String(it.layout || "").match(/^(\d+)室/); const n = m ? Number(m[1]) : 0;
        if (params.rooms === "5" ? n < 5 : n !== Number(params.rooms)) return false;
      }
      if (params.property_type && (it.property_type || "ershoufang") !== params.property_type) return false;
      if (params.status && !(it.extra && it.extra.status === params.status)) return false;
      if (params.orientation && !String(it.orientation || "").includes(params.orientation)) return false;
      if (params.decoration && !String(it.decoration || "").includes(params.decoration)) return false;
      if (params.building_type && !String(it.building_type || "").includes(params.building_type)) return false;
      if (params.floor_level && !String(it.floor_desc || "").startsWith(params.floor_level)) return false;
      if (params.build_year_min && !(it.build_year >= Number(params.build_year_min))) return false;
      if (params.build_year_max && !(it.build_year <= Number(params.build_year_max))) return false;
      if (params.house_age_min !== undefined && params.house_age_min !== "" && (it.house_age == null || !(it.house_age >= Number(params.house_age_min)))) return false;
      if (params.house_age_max !== undefined && params.house_age_max !== "" && (it.house_age == null || !(it.house_age <= Number(params.house_age_max)))) return false;
      if (params.total_price_min && !(it.total_price >= Number(params.total_price_min))) return false;
      if (params.total_price_max && !(it.total_price <= Number(params.total_price_max))) return false;
      if (params.area_min && !(it.area >= Number(params.area_min))) return false;
      if (params.area_max && !(it.area <= Number(params.area_max))) return false;
      if (params.follow_min && !(it.follow_count >= Number(params.follow_min))) return false;
      if (params.total_floors_min && !(it.total_floors >= Number(params.total_floors_min))) return false;
      if (params.total_floors_max && !(it.total_floors <= Number(params.total_floors_max))) return false;
      return true;
    }).map(it => ({ ...it, source_id: it.id, community_name: it.community, district_name: it.district, total_price_wan: it.total_price, unit_price_yuan_sqm: it.unit_price, tags: it.tags || [] }));
    const groups = new Map();
    raw.forEach(it => {
      const key = "off:" + (it.community || "") + "|" + it.lon.toFixed(4) + "|" + it.lat.toFixed(4);
      let g = groups.get(key);
      if (!g) {
        g = { location_key: key, lon: it.lon, lat: it.lat, count: 0, sum: 0, priced: 0, items: [], _items: [],
          community_name: it.community, district_name: it.district, business_area: it.business,
          geo_level: "community", coord_precision: "offline_sample", match_method: "offline", min_unit_price: null, max_unit_price: null };
        groups.set(key, g);
      }
      g.count += 1; g._items.push(it); g.items.push(it);
      const pQuality = it.price_quality || (it.extra && it.extra.price_quality);
      const priceOk = it.unit_price != null && it.unit_price >= 1000 && it.unit_price <= 300000 && !["suspect", "low"].includes(pQuality);
      if (priceOk) { g.sum += it.unit_price; g.priced += 1; g.min_unit_price = g.min_unit_price == null ? it.unit_price : Math.min(g.min_unit_price, it.unit_price); g.max_unit_price = g.max_unit_price == null ? it.unit_price : Math.max(g.max_unit_price, it.unit_price); }
    });
    return [...groups.values()].map(g => ({ ...g, valid_price_count: g.priced, avg_unit_price: g.priced ? g.sum / g.priced : null }));
  }
  function communityPopup(it) {
    const layouts = (it.top_layouts || []).slice(0, 3).map(x => x[0] + " ×" + x[1]).join(" / ");
    return `<div class="pop-src">小区质心 · ${esc(it.district_name || "区域未标注")}</div>
      <div class="pop-title">${esc(it.display_name)}</div>
      <div class="pop-price">${it.avg_unit_price ? Z.fmtInt(Math.round(it.avg_unit_price)) + " 元/㎡" : "均价暂无"}</div>
      <div class="pop-meta">入库挂牌 <b>${Z.fmtInt(it.listing_count)}</b> 条 · 来源 ${Object.keys(it.source_counts || {}).length} 个</div>
      <div class="pop-meta">${esc(layouts || "暂无户型分布")}</div>`;
  }
  async function loadCommunities() {
    if (!liveState.live) return;
    communityLayer.clearLayers();
    const params = { limit: 12000 };
    Object.assign(params, regionFilterParams($("#m-district").value));
    if ($("#m-source").value) params.source = $("#m-source").value;
    try {
      const data = await Z.apiGet("/api/map/communities", params);
      liveState.communities = data.items || [];
      data.items.forEach(it => {
        const mk = L.circleMarker([it.lat, it.lon], {
          pane: "communitiesPane", radius: Math.min(18, 3 + Math.sqrt(it.listing_count) * 1.45),
          color: "#ffffff", weight: 1.3, fillColor: "#0f766e", fillOpacity: .78
        });
        mk.on("click", () => {
          markSelection([it.lat, it.lon], it.display_name || "小区", "location");
          openResults(scopeFromCommunity(it));
        });
        mk.addTo(communityLayer);
      });
      communitiesLoaded = true;
      syncCommunityVisibility();
    } catch (e) { /* silent; optional layer */ }
  }
  function poiCategory(p) {
    const raw = String(p.poi_class || p.category || p.type || p.poi_type || p.amenity || "poi").toLowerCase();
    if (/subway|station|地铁|轨交/.test(raw)) return Object.assign({ key: "subway" }, POI_TYPES.subway);
    if (/hospital|clinic|医院|医疗/.test(raw)) return Object.assign({ key: "hospital" }, POI_TYPES.hospital);
    if (/school|university|college|education|学校|教育/.test(raw)) return Object.assign({ key: "school" }, POI_TYPES.school);
    if (/park|garden|green|公园|绿地/.test(raw)) return Object.assign({ key: "park" }, POI_TYPES.park);
    if (/shop|mall|retail|购物|商业/.test(raw)) return Object.assign({ key: "shopping" }, POI_TYPES.shopping);
    return { key: "other", label: "公共设施", icon: "ic-pin", color: "#64748b", raw: "other", priority: 0 };
  }
  async function loadPois() {
    if (poiLoaded || !liveState.live) return;
    poiLoaded = true;
    try {
      const geo = await (await fetch("/api/geo/zz_osm_poi.geojson")).json();
      const features = geo.features || [];
      poiMarkers = [];
      features.forEach(f => {
        const p = f.properties || {};
        const c = poiCategory(p);
        const coords = f.geometry && f.geometry.coordinates;
        if (!Array.isArray(coords) || coords.length < 2) return;
        const icon = L.divIcon({
          className: "poi-badge poi-badge-" + c.key,
          html: `<span class="pb-inner" style="--c:${c.color}"><svg class="bld-glyph" aria-hidden="true"><use href="#${c.icon}"></use></svg></span>`,
          iconSize: [24, 24], iconAnchor: [12, 12],
        });
        const marker = L.marker([coords[1], coords[0]], {
          pane: "poiIconPane", icon, keyboard: false, riseOnHover: true, title: `${c.label} · ${p.name || "未命名"}`,
        });
        marker._poiKey = c.key;
        marker.bindTooltip(`${c.label} · ${p.name || "未命名"}`, { direction: "top", offset: [0, -13] });
        marker.bindPopup(`<div class="pop-src">OpenStreetMap · ${esc(c.label)}</div><div class="pop-title">${esc(p.name || "未命名设施")}</div><div class="pop-meta">OSM 编号：${esc(p.osm_id || p.id || "—")}</div><div class="pop-meta">© OpenStreetMap contributors · ODbL</div>`);
        marker.addTo(poiLayer);
        poiMarkers.push(marker);
      });
      if (OSM_LABELS) OSM_LABELS.setPoiData(features);
      applyPoiVisibility();
      updateLocalLabelVisibility();
      scheduleOverlay();
    } catch (e) {
      if ($("#l-poi")) $("#l-poi").checked = false;
      syncLayerAuxState();
      if (OSM_LABELS) OSM_LABELS.setPoi(false, null);
      scheduleOverlay();
    }
  }
  async function loadAdminOverlay(file) {
    if (adminOverlay) { map.removeLayer(adminOverlay); adminOverlay = null; }
    if (!file || !liveState.live) { syncVectorPaneInteractivity(); return; }
    try {
      const res = await fetch("/api/geo/" + file); if (!res.ok) throw new Error("missing");
      const geo = await res.json();
      adminOverlay = L.geoJSON(geo, {
        pane: "adminPane", style: { color: "#7b3f23", weight: 1.7, opacity: .82, fill: false, dashArray: "5 5" },
        onEachFeature: (f, layer) => {
          const p = f.properties || {};
          layer.bindTooltip(String(p.district_name || p.name || p.NAME_2 || p.NAME_1 || p.name_zh || p.name_en || "行政边界"), { sticky: true });
        }
      }).addTo(map);
    } catch (e) { /* missing comparison layer is not fatal */ }
    syncVectorPaneInteractivity();
  }
  function switchOffline() {
    liveState.live = false;
    $("#map-live-state").textContent = "离线样例";
    $("#map-live-state").className = "state partial";
    const banner = $("#map-mode"); banner.classList.add("show");
    banner.innerHTML = "离线样例模式：地图仅显示内置样本点。运行本地服务后可加载多边形、全量点位与 OSM 图层。";
  }
  async function focusFromQuery() {
    const raw = new URLSearchParams(location.search).get("focus");
    if (!raw) return;
    const idx = raw.indexOf(":");
    if (idx < 0) return;
    const source = raw.slice(0, idx), sid = raw.slice(idx + 1);
    let locKey = null, lon = null, lat = null;
    if (liveState.live) {
      try {
        const loc = await Z.apiGet("/api/map/location-of", { source, source_id: sid });
        locKey = loc.location_key; lon = loc.lon; lat = loc.lat;
      } catch (e) { return; }
    } else {
      for (const g of liveState.points || []) {
        if ((g._items || []).some(it => it.source === source && String(it.source_id) === sid)) { locKey = g.location_key; lon = g.lon; lat = g.lat; break; }
      }
    }
    if (locKey == null) return;
    if (lon != null && lat != null) {
      map.setView([lat, lon], 15, { animate: false });
      // The selected listing only opens at street-level zoom, where the
      // viewport-limited location points are loaded.
      await refreshPriceView(false);
      for (let i = 0; i < 24; i++) {
        const marker = liveState.markers[locKey];
        if (marker) {
          selectLocationPoint(locKey, lat, lon);
          openResults(scopeFromLocation(pointByLocationKey(locKey) || { location_key: locKey, lat: lat, lon: lon }));
          return;
        }
        await new Promise(r => setTimeout(r, 250));
      }
    }
  }
  async function applyFilters() {
    let listPromise = null;
    if (resultState.open) {
      if (resultState.scope.source !== "feature") setResultScope(scopeFromSidebar());
      listPromise = loadResults(true);
    }
    await refreshPriceView(true);
    if (liveState.mode === "detail" && $("#l-communities").checked) { await loadCommunities(); syncCommunityVisibility(); }
    if (listPromise) await listPromise;
  }

  /* ---------- 右侧房源列表：地图范围 + 左侧筛选 + 列表内二次筛选 ---------- */
  function scopeCity() { return { type: "city", key: "", label: "郑州", source: "all" }; }
  function scopeFromSidebar() {
    const r = parseRegion($("#m-district") ? $("#m-district").value : "");
    if (r.district) return { type: "district", key: r.district, label: r.district + " · 区县", source: "region" };
    if (r.business_area) return { type: "business", key: r.business_area, label: r.business_area + " · 商圈", source: "region" };
    if (r.subway_station) return { type: "subway", key: r.subway_station, label: r.subway_station + " · 地铁口", source: "region" };
    return scopeCity();
  }
  function scopeFromDistrict(name) { return { type: "district", key: name, label: (name || "区县") + " · 区县", source: "feature" }; }
  function scopeFromStreet(s) {
    return { type: "street", key: s.street_key || s.id || "", label: (s.name || s.business_area || "街道") + " · 街道", source: "feature" };
  }
  function scopeFromCommunity(it) {
    return { type: "community", key: it.community_key || it.id || "", label: (it.display_name || it.name || "小区") + " · 小区", source: "feature" };
  }
  function scopeFromLocation(it) {
    const label = locTitle(it || {}) || it.community_name || "该位置";
    return { type: "location", key: (it && it.location_key) || "", label: label + " · 位置", source: "feature" };
  }
  function scopeFromSearchItem(it) {
    if (it.type === "street") return scopeFromStreet({ street_key: it.street_key || it.id, name: it.name });
    if (it.type === "business") return { type: "business", key: it.name, label: it.name + " · 商圈", source: "feature" };
    if (it.type === "district") return scopeFromDistrict(it.name);
    if (it.type === "community") return scopeFromCommunity({ community_key: it.community_key || it.id, display_name: it.name });
    if (it.type === "listing") return scopeFromLocation({ location_key: it.location_key, community_name: it.community_name, building_name: "", geo_level: "community", title: it.name });
    return scopeCity();
  }
  function setResultScope(scope) {
    resultState.scope = Object.assign({}, scopeCity(), scope || {});
    resultState.total = 0;
    updateResultChrome();
  }
  function updateResultChrome() {
    const scopeEl = $("#result-scope"); if (scopeEl) scopeEl.textContent = resultState.scope.label || "郑州";
    const totalEl = $("#result-total"); if (totalEl) totalEl.textContent = Z.fmtInt(resultState.total || 0);
  }
  function baseFilterCount() {
    const p = currentFilterParams();
    ["district", "business_area", "subway_station"].forEach(k => { delete p[k]; });
    // Panel controls override the same sidebar field, so do not count overridden fields.
    if ($("#rf-rooms") && $("#rf-rooms").value) delete p.rooms;
    if ($("#rf-total") && $("#rf-total").value) { delete p.total_price_min; delete p.total_price_max; }
    if ($("#rf-unit") && $("#rf-unit").value) { delete p.price_min; delete p.price_max; delete p.unit_price_min; delete p.unit_price_max; }
    return Object.keys(p).filter(k => p[k] !== "" && p[k] !== null && p[k] !== undefined).length;
  }
  function updateResultBaseNote() {
    const n = baseFilterCount();
    const note = $("#result-base-note");
    if (note) note.textContent = n ? "已叠加左侧筛选 " + n + " 项" : "未叠加左侧筛选";
    const clear = $("#rf-clear-base");
    if (clear) clear.hidden = n === 0;
  }
  function effectiveResultParams(page) {
    const params = currentFilterParams();
    // Map APIs use price_min/max for 元/㎡; the listing API uses unit_price_min/max.
    if (params.price_min !== undefined) { params.unit_price_min = params.price_min; delete params.price_min; }
    if (params.price_max !== undefined) { params.unit_price_max = params.price_max; delete params.price_max; }
    const scope = resultState.scope || scopeCity();
    if (scope.type !== "city") {
      // The selected feature owns the geographic scope; other sidebar filters still apply.
      delete params.district; delete params.business_area; delete params.subway_station;
    }
    const q = $("#rf-q") ? $("#rf-q").value.trim() : "";
    if (q) params.q = q;
    const rooms = $("#rf-rooms") ? $("#rf-rooms").value : "";
    if (rooms) params.rooms = rooms;
    const band = (id, minKey, maxKey) => {
      const sel = $(id); if (!sel || !sel.value) return;
      const opt = sel.options[sel.selectedIndex];
      delete params[minKey]; delete params[maxKey];
      if (opt && opt.dataset.min) params[minKey] = opt.dataset.min;
      if (opt && opt.dataset.max) params[maxKey] = opt.dataset.max;
    };
    band("#rf-total", "total_price_min", "total_price_max");
    band("#rf-unit", "unit_price_min", "unit_price_max");
    params.sort = ($("#rf-sort") && $("#rf-sort").value) || "recent";
    params.page = page;
    params.page_size = 20;
    if (scope.type !== "city") { params.scope_type = scope.type; params.scope_key = scope.key; }
    return params;
  }
  function resultKindChip(it) {
    const kind = buildingKindOfListing(it);
    const meta = buildingKindMeta(kind);
    return `<span class="ri-kind" style="--c:${priceColor(it.unit_price_yuan_sqm)}"><svg class="bld-glyph" aria-hidden="true"><use href="#${meta.icon}"></use></svg>${esc(meta.label)}</span>`;
  }
  function resultRowHTML(it, idx) {
    const isX = (it.property_type || "ershoufang") === "xinfang";
    const shots = typeof Z.listingShots === "function" ? Z.listingShots(it) : [];
    const first = shots[0] || {};
    const metaBits = [it.layout, it.area_sqm != null ? Z.trimNum(it.area_sqm, 1) + "㎡" : "", it.floor_desc, it.total_floors ? "共" + it.total_floors + "层" : ""].filter(Boolean).join(" · ");
    const placeBits = [];
    if (!isX && it.community_name) placeBits.push(it.community_name);
    if (it.district_name) placeBits.push(it.district_name);
    if (it.business_area) placeBits.push(it.business_area);
    const place = placeBits.join(" · ");
    const price = priceParts(it);
    const loanKey = window.ZZ_LOAN && typeof window.ZZ_LOAN.register === "function" ? window.ZZ_LOAN.register(it) : "";
    const title = it.title || it.community_name || "房源";
    return `<article class="result-item" data-idx="${idx}">
      <button type="button" class="ri-thumb li-shot-thumb" data-real="${first.real ? "1" : "0"}" data-shot-label="${esc(first.label || "房源截图")}" title="${esc(first.label || "房源截图")}">
        <img src="${esc(first.src || "")}" alt="${esc(first.label || "房源截图")}" loading="lazy">
        ${first.real ? '<span class="ri-thumb-tag">来源页截图</span>' : ""}
      </button>
      <div class="ri-body">
        <div class="ri-top"><span class="ri-price">${price.main}${price.sub ? `<em>${price.sub}</em>` : ""}</span><span class="ri-type ${isX ? "xf" : ""}">${isX ? "新房" : "二手房"}</span></div>
        <h3 class="ri-title" title="${esc(title)}">${esc(title)}</h3>
        <div class="ri-meta">${esc(metaBits || "—")}${it.house_age != null ? " · 房龄 " + esc(it.house_age) + " 年" : ""}</div>
        <div class="ri-tags">${resultKindChip(it)}${priceQualityChip(it)}${place ? `<span class="ri-place" title="${esc(place)}">${esc(place)}</span>` : ""}</div>
        <div class="ri-actions">
          <button type="button" class="ri-btn ri-fav${isFavourite(it) ? " is-on" : ""}" data-fav-idx="${idx}" title="${isFavourite(it) ? "取消收藏" : "收藏该房源"}"><svg class="ic" aria-hidden="true"><use href="#ic-star"></use></svg>${isFavourite(it) ? "已收藏" : "收藏"}</button>
          <button type="button" class="ri-btn primary ri-locate" data-idx="${idx}" ${it.lon == null || it.lat == null ? "disabled" : ""}><svg class="ic" aria-hidden="true"><use href="#ic-locate"></use></svg>地图定位</button>
          ${loanKey ? `<button type="button" class="li-loan" data-loan-key="${esc(loanKey)}">贷款计算</button>` : ""}
          <a class="ri-src" href="${esc(it.url || "#")}" target="_blank" rel="noopener">${esc(Z.sourceShort(it.source))} ↗</a>
        </div>
      </div>
    </article>`;
  }
  function showResultEmpty(title, text, actions) {
    const list = $("#result-list"), empty = $("#result-empty"), more = $("#result-more-wrap");
    if (list) list.innerHTML = "";
    if (more) more.innerHTML = "";
    if (empty) {
      empty.hidden = false;
      empty.innerHTML = `<b>${esc(title)}</b>${esc(text || "")}${actions || ""}`;
    }
  }
  function updateResultMore() {
    const wrap = $("#result-more-wrap"); if (!wrap) return;
    const shown = resultState.items.length, total = resultState.total;
    if (!total || shown >= total) {
      wrap.innerHTML = total > 0 ? `<div class="result-end">已显示全部 ${Z.fmtInt(total)} 套</div>` : "";
    } else {
      wrap.innerHTML = `<button type="button" class="result-more" id="result-more">加载更多（已显示 ${Z.fmtInt(shown)} / ${Z.fmtInt(total)} 套）</button>`;
    }
  }
  function renderResultList(reset, start) {
    const list = $("#result-list"); if (!list) return;
    const from = reset ? 0 : (start == null ? 0 : start);
    const html = resultState.items.slice(from).map((it, i) => resultRowHTML(it, from + i)).join("");
    if (reset) list.innerHTML = html;
    else list.insertAdjacentHTML("beforeend", html);
  }
  async function loadResults(reset) {
    if (!resultState.open) return;
    if (!reset && resultState.loading) return;
    const page = reset ? 1 : resultState.page + 1;
    const seq = ++resultState.seq;
    resultState.loading = true;
    const list = $("#result-list"), empty = $("#result-empty"), moreWrap = $("#result-more-wrap");
    if (reset) {
      resultState.items = [];
      resultState.total = 0;
      resultState.page = 1;
      if (empty) empty.hidden = true;
      if (moreWrap) moreWrap.innerHTML = "";
      if (list) list.innerHTML = '<div class="result-skeleton"><i></i><i></i><i></i></div>';
      updateResultChrome();
    } else {
      const more = $("#result-more");
      if (more) { more.disabled = true; more.textContent = "正在加载…"; }
    }
    updateResultBaseNote();
    let data;
    try {
      data = await Z.apiGet("/api/listings", effectiveResultParams(page));
    } catch (e) {
      if (seq !== resultState.seq) return;
      resultState.loading = false;
      if (reset) {
        showResultEmpty("列表加载失败", "请确认本地服务已启动，或稍后重试。", '<button type="button" data-result-retry="1">重新加载</button>');
      } else if (moreWrap) {
        moreWrap.innerHTML = '<button type="button" class="result-more" data-result-retry="1">加载失败，点击重试</button>';
      }
      return;
    }
    if (seq !== resultState.seq || !resultState.open) return;
    resultState.loading = false;
    const items = data.items || [];
    resultState.page = page;
    resultState.total = data.total != null ? Number(data.total) : items.length;
    if (reset) { resultState.items = items; renderResultList(true); }
    else { const start = resultState.items.length; resultState.items = resultState.items.concat(items); renderResultList(false, start); }
    updateResultChrome();
    updateResultBaseNote();
    if (resultState.total === 0) {
      const panelActive = ($("#rf-q") && $("#rf-q").value.trim()) || ($("#rf-rooms") && $("#rf-rooms").value) || ($("#rf-total") && $("#rf-total").value) || ($("#rf-unit") && $("#rf-unit").value);
      let actions = "";
      if (panelActive) actions += '<button type="button" data-result-clear="panel">清空列表筛选</button>';
      if (baseFilterCount()) actions += '<button type="button" data-result-clear="base">清除左侧筛选</button>';
      showResultEmpty("当前条件下没有房源", "可以放宽价格、户型或关键词，或清除筛选后再试。", actions);
      return;
    }
    if (empty) empty.hidden = true;
    updateResultMore();
  }
  function updateSheetClass() {
    document.body.classList.toggle("sheet-open", !!(resultState.open || (typeof favState !== "undefined" && favState.open)));
  }
  function openResults(scope, opts) {
    opts = opts || {};
    const panel = $("#result-panel"); if (!panel) return;
    if (favState.open) closeFavPanel();
    if (scope) setResultScope(scope);
    else if (!resultState.scope || resultState.scope.source !== "feature") setResultScope(scopeFromSidebar());
    if (scope && scope.source !== "feature") clearSelectionMarker();
    const wasOpen = resultState.open;
    resultState.open = true;
    panel.hidden = false;
    const toggle = $("#result-toggle");
    if (toggle) toggle.setAttribute("aria-expanded", "true");
    updateSheetClass();
    if (!wasOpen) {
      requestAnimationFrame(() => {
        map.invalidateSize({ pan: false });
        if (zoomMode() === "street") refreshStreetLabels();
        scheduleOverlay();
      });
    }
    if (opts.reload !== false) loadResults(true);
    else { updateResultChrome(); updateResultBaseNote(); }
  }
  function closeResults() {
    if (!resultState.open) return;
    resultState.open = false;
    resultState.seq += 1;
    resultState.loading = false;
    const panel = $("#result-panel"); if (panel) panel.hidden = true;
    const toggle = $("#result-toggle"); if (toggle) toggle.setAttribute("aria-expanded", "false");
    updateSheetClass();
    clearSelection();
    requestAnimationFrame(() => {
      map.invalidateSize({ pan: false });
      if (zoomMode() === "street") refreshStreetLabels();
      scheduleOverlay();
    });
  }
  function toggleResults() {
    if (resultState.open) closeResults();
    else openResults(scopeFromSidebar());
  }
  async function locateResultItem(it, idx) {
    if (!it || it.lon == null || it.lat == null) return;
    const at = idx == null ? resultState.items.indexOf(it) : idx;
    if (at >= 0) {
      const list = $("#result-list");
      if (list) list.querySelectorAll(".result-item").forEach(el => el.classList.toggle("is-selected", Number(el.dataset.idx) === at));
    }
    markSelection([it.lat, it.lon], it.title || it.community_name || "已选房源", "listing");
    const target = Math.max(map.getZoom() || 0, DETAIL_MIN_ZOOM + 1.2);
    if ((map.getZoom() || 0) < DETAIL_MIN_ZOOM + 0.6) map.setView([Number(it.lat), Number(it.lon)], target, { animate: true });
    else map.panTo([Number(it.lat), Number(it.lon)], { animate: true });
  }
  function selectResultRow(it, idx) {
    if (!it) return;
    const list = $("#result-list");
    if (list) list.querySelectorAll(".result-item").forEach(el => el.classList.toggle("is-selected", Number(el.dataset.idx) === idx));
    if (it.lon != null && it.lat != null) {
      markSelection([it.lat, it.lon], it.title || it.community_name || "已选房源", "listing");
      const target = Math.max(map.getZoom() || 0, DETAIL_MIN_ZOOM + 1.2);
      if ((map.getZoom() || 0) < DETAIL_MIN_ZOOM + 0.6) map.setView([Number(it.lat), Number(it.lon)], target, { animate: true });
      else map.panTo([Number(it.lat), Number(it.lon)], { animate: true });
    }
  }
  function resetResultFilters() {
    const q = $("#rf-q"), rooms = $("#rf-rooms"), total = $("#rf-total"), unit = $("#rf-unit"), sort = $("#rf-sort");
    if (q) q.value = "";
    if (rooms) rooms.value = "";
    if (total) total.value = "";
    if (unit) unit.value = "";
    if (sort) sort.value = "recent";
    const clear = $("#rf-q-clear"); if (clear) clear.hidden = true;
    loadResults(true);
  }
  async function clearSidebarForResult() {
    clearFilterFields();
    if (resultState.scope.source !== "feature") setResultScope(scopeFromSidebar());
    await applyFilters();
  }
  function bindResults() {
    const toggle = $("#result-toggle"); if (toggle) toggle.addEventListener("click", toggleResults);
    const close = $("#result-close"); if (close) close.addEventListener("click", closeResults);
    const q = $("#rf-q"), qClear = $("#rf-q-clear");
    if (q) {
      q.addEventListener("input", () => {
        if (qClear) qClear.hidden = !q.value;
        clearTimeout(resultState.qTimer);
        resultState.qTimer = setTimeout(() => { if (resultState.open) loadResults(true); }, 260);
      });
      q.addEventListener("keydown", (e) => {
        if (e.key === "Enter") { e.preventDefault(); clearTimeout(resultState.qTimer); if (resultState.open) loadResults(true); }
      });
    }
    if (qClear) qClear.addEventListener("click", () => {
      if (q) q.value = "";
      qClear.hidden = true;
      if (resultState.open) loadResults(true);
      if (q) q.focus();
    });
    ["rf-rooms", "rf-total", "rf-unit", "rf-sort"].forEach(id => {
      const el = $("#" + id);
      if (el) el.addEventListener("change", () => { if (resultState.open) loadResults(true); });
    });
    const reset = $("#rf-reset"); if (reset) reset.addEventListener("click", resetResultFilters);
    const clearBase = $("#rf-clear-base"); if (clearBase) clearBase.addEventListener("click", clearSidebarForResult);
    const list = $("#result-list");
    if (list) list.addEventListener("click", (e) => {
      const favBtn = e.target.closest && e.target.closest(".ri-fav");
      if (favBtn) {
        const it = resultState.items[Number(favBtn.dataset.favIdx)];
        if (it) toggleFavourite(it, favBtn);
        return;
      }
      const btn = e.target.closest && e.target.closest(".ri-locate");
      if (btn) {
        const it = resultState.items[Number(btn.dataset.idx)];
        if (it) locateResultItem(it, Number(btn.dataset.idx));
        return;
      }
      if (e.target.closest && e.target.closest("a, button, .li-shot-thumb, .li-loan, .li-details, summary")) return;
      const row = e.target.closest && e.target.closest(".result-item");
      if (row) {
        const it = resultState.items[Number(row.dataset.idx)];
        if (it) selectResultRow(it, Number(row.dataset.idx));
      }
    });
    const body = $("#result-body");
    if (body) body.addEventListener("click", (e) => {
      const more = e.target.closest && e.target.closest("#result-more");
      if (more) { loadResults(false); return; }
      const retry = e.target.closest && e.target.closest("[data-result-retry]");
      if (retry) { loadResults(resultState.items.length === 0); return; }
      const clearBtn = e.target.closest && e.target.closest("[data-result-clear]");
      if (clearBtn) {
        if (clearBtn.dataset.resultClear === "panel") resetResultFilters();
        else if (clearBtn.dataset.resultClear === "base") clearSidebarForResult();
      }
    });
  }

  /* ---------- 收藏夹（仅保存在浏览器 localStorage） ---------- */
  const FAV_KEY = "zz.houses.favorites.v1";
  const RAIL_KEY = "zz.houses.railWidth.v1";
  const favState = { items: [], open: false };

  function loadFavourites() {
    try {
      const raw = JSON.parse(localStorage.getItem(FAV_KEY) || "[]");
      favState.items = Array.isArray(raw) ? raw.filter(x => x && x.key) : [];
    } catch (e) { favState.items = []; }
  }
  function saveFavourites() {
    try { localStorage.setItem(FAV_KEY, JSON.stringify(favState.items)); } catch (e) { /* quota */ }
    updateFavChrome();
  }
  function favIdOf(it) {
    const sid = it.source_id != null ? it.source_id : (it.id != null ? it.id : "");
    return String(it.source || "") + ":" + String(sid);
  }
  function isFavourite(it) {
    if (!it) return false;
    const k = favIdOf(it);
    return favState.items.some(f => f.key === k);
  }
  function favouriteSnapshot(it) {
    return {
      key: favIdOf(it), source: it.source, source_id: it.source_id != null ? it.source_id : it.id,
      title: it.title || it.community_name || "房源", community_name: it.community_name || "",
      district_name: it.district_name || "", business_area: it.business_area || "",
      total_price_wan: it.total_price_wan, unit_price_yuan_sqm: it.unit_price_yuan_sqm,
      area_sqm: it.area_sqm, layout: it.layout, floor_desc: it.floor_desc,
      property_type: it.property_type || "ershoufang", url: it.url || "",
      lon: it.lon, lat: it.lat, location_key: it.location_key || "",
      status: (it.extra && it.extra.status) || "", added: Date.now(),
    };
  }
  function toggleFavourite(it, btn) {
    if (!it) return;
    const key = favIdOf(it);
    const i = favState.items.findIndex(f => f.key === key);
    let on;
    if (i >= 0) { favState.items.splice(i, 1); on = false; }
    else { favState.items.unshift(favouriteSnapshot(it)); on = true; }
    saveFavourites();
    if (btn) {
      btn.classList.toggle("is-on", on);
      btn.title = on ? "取消收藏" : "收藏该房源";
      btn.innerHTML = `<svg class="ic" aria-hidden="true"><use href="#ic-star"></use></svg>${on ? "已收藏" : "收藏"}`;
    } else if (key) {
      document.querySelectorAll(".result-item .ri-fav").forEach(b => {
        const row = b.closest(".result-item");
        if (!row) return;
        const item = resultState.items[Number(row.dataset.idx)];
        if (!item || favIdOf(item) !== key) return;
        b.classList.toggle("is-on", on);
        b.title = on ? "取消收藏" : "收藏该房源";
        b.innerHTML = `<svg class="ic" aria-hidden="true"><use href="#ic-star"></use></svg>${on ? "已收藏" : "收藏"}`;
      });
    }
    renderFavourites();
  }
  function updateFavChrome() {
    const n = favState.items.length;
    const badge = $("#fav-count"), total = $("#fav-total");
    if (badge) { badge.hidden = n === 0; badge.textContent = String(Math.min(n, 999)); }
    if (total) total.textContent = Z.fmtInt(n);
  }
  function favouriteRowHTML(f) {
    const price = priceParts(f);
    const isX = (f.property_type || "ershoufang") === "xinfang";
    const meta = [f.layout, f.area_sqm ? Z.trimNum(f.area_sqm, 1) + "㎡" : "", f.floor_desc, f.district_name, f.community_name].filter(Boolean).join(" · ");
    return `<div class="fav-item" data-key="${esc(f.key)}">
      <div class="fav-top"><span class="fav-price">${price.main}<em>${price.sub}${isX && f.status ? " · " + esc(f.status) : ""}</em></span><span class="fav-type">${isX ? "新房" : "二手房"}</span></div>
      <div class="fav-title">${esc(f.title || "房源")}</div>
      <div class="fav-meta">${esc(meta || "—")}</div>
      <div class="fav-actions">
        <button type="button" class="fav-btn primary" data-act="locate">地图定位</button>
        <button type="button" class="fav-btn danger" data-act="remove">取消收藏</button>
        <a class="fav-src" href="${esc(f.url || "#")}" target="_blank" rel="noopener">查看来源 ↗</a>
      </div>
    </div>`;
  }
  function renderFavourites() {
    updateFavChrome();
    const list = $("#fav-list");
    if (!list) return;
    if (!favState.items.length) {
      list.innerHTML = '<div class="fav-empty">还没有收藏的房源。<br>在右侧房源列表里点「收藏」，就会出现在这里。<br>收藏只保存在当前浏览器本地。</div>';
    } else {
      list.innerHTML = favState.items.map(favouriteRowHTML).join("");
    }
  }
  function openFavPanel() {
    const panel = $("#fav-panel"); if (!panel) return;
    if (resultState.open) closeResults();
    favState.open = true;
    panel.hidden = false;
    const btn = $("#fav-toggle"); if (btn) btn.setAttribute("aria-expanded", "true");
    updateSheetClass();
    renderFavourites();
    requestAnimationFrame(() => {
      map.invalidateSize({ pan: false });
      if (zoomMode() === "city") renderDistrictLabels();
      else if (zoomMode() === "street") refreshStreetLabels();
      scheduleOverlay();
    });
  }
  function closeFavPanel() {
    if (!favState.open) return;
    favState.open = false;
    const panel = $("#fav-panel"); if (panel) panel.hidden = true;
    const btn = $("#fav-toggle"); if (btn) btn.setAttribute("aria-expanded", "false");
    updateSheetClass();
    requestAnimationFrame(() => {
      map.invalidateSize({ pan: false });
      if (zoomMode() === "city") renderDistrictLabels();
      else if (zoomMode() === "street") refreshStreetLabels();
      scheduleOverlay();
    });
  }
  function toggleFavPanel() { if (favState.open) closeFavPanel(); else openFavPanel(); }
  function locateFavourite(f) {
    if (!f) return;
    document.querySelectorAll(".fav-item").forEach(el => el.classList.toggle("is-selected", el.dataset.key === f.key));
    if (f.lat == null || f.lon == null) return;
    markSelection([f.lat, f.lon], f.title || f.community_name || "已选房源", "listing");
    const target = Math.max(map.getZoom() || 0, DETAIL_MIN_ZOOM + 1.2);
    if ((map.getZoom() || 0) < DETAIL_MIN_ZOOM + 0.6) map.setView([Number(f.lat), Number(f.lon)], target, { animate: true });
    else map.panTo([Number(f.lat), Number(f.lon)], { animate: true });
  }
  function bindFavourites() {
    const btn = $("#fav-toggle"); if (btn) btn.addEventListener("click", toggleFavPanel);
    const close = $("#fav-close"); if (close) close.addEventListener("click", closeFavPanel);
    const list = $("#fav-list");
    if (list) list.addEventListener("click", (e) => {
      const row = e.target.closest && e.target.closest(".fav-item"); if (!row) return;
      const f = favState.items.find(x => x.key === row.dataset.key);
      if (!f) return;
      const act = e.target.closest && e.target.closest(".fav-btn");
      if (act) {
        if (act.dataset.act === "remove") { toggleFavourite(f, null); return; }
        if (act.dataset.act === "locate") { locateFavourite(f); return; }
      }
      if (e.target.closest && e.target.closest("a")) return;
      locateFavourite(f);
    });
  }

  /* ---------- 左侧筛选栏宽度：拖动分隔条调整（记住宽度） ---------- */
  function initResizer() {
    const layout = document.querySelector(".map-layout");
    const handle = $("#panel-resizer");
    if (!layout || !handle) return;
    const clamp = w => Math.max(240, Math.min(620, Math.round(w)));
    const applyWidth = (w, persist) => {
      const width = clamp(w);
      layout.style.setProperty("--rail-w", width + "px");
      if (persist) { try { localStorage.setItem(RAIL_KEY, String(width)); } catch (e) { /* ignore */ } }
    };
    const saved = Number(localStorage.getItem(RAIL_KEY) || 0);
    if (saved >= 240 && saved <= 620) applyWidth(saved, false);
    let dragging = false;
    const widthFromEvent = e => {
      const rect = layout.getBoundingClientRect();
      const rail = parseFloat(getComputedStyle(layout).getPropertyValue("--rail-w")) || 360;
      return e.clientX - rect.left - 10;
    };
    handle.addEventListener("pointerdown", (e) => {
      if (e.pointerType === "mouse" && e.button !== 0) return;
      dragging = true;
      try { handle.setPointerCapture && handle.setPointerCapture(e.pointerId); } catch (err) {}
      handle.classList.add("dragging");
      document.body.style.cursor = "col-resize";
      document.body.style.userSelect = "none";
      e.preventDefault();
    });
    handle.addEventListener("pointermove", (e) => {
      if (!dragging) return;
      applyWidth(widthFromEvent(e), false);
    });
    const end = (e) => {
      if (!dragging) return;
      dragging = false;
      handle.classList.remove("dragging");
      document.body.style.cursor = "";
      document.body.style.userSelect = "";
      try { handle.releasePointerCapture && handle.releasePointerCapture(e.pointerId); } catch (err) {}
      if (e.type === "pointerup") applyWidth(widthFromEvent(e), true);
      map.invalidateSize({ pan: false });
    };
    handle.addEventListener("pointerup", end);
    handle.addEventListener("pointercancel", end);
    handle.addEventListener("keydown", (e) => {
      if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
      e.preventDefault();
      const cur = parseFloat(getComputedStyle(layout).getPropertyValue("--rail-w")) || 360;
      applyWidth(cur + (e.key === "ArrowRight" ? 24 : -24), true);
      map.invalidateSize({ pan: false });
    });
  }

  /* ---------- 搜索：小区 / 街道 / 商圈 / 区县 / 关键词 → 定位地图位置 ---------- */
  const SEARCH_ICONS = { street: "ic-road", community: "ic-building", business: "ic-pin", district: "ic-compass", listing: "ic-home" };
  const searchState = { seq: 0, items: [], active: -1, q: "", timer: null };

  function closeSearchResults() {
    const results = $("#map-search-results");
    if (results) { results.hidden = true; results.innerHTML = ""; }
    searchState.active = -1;
  }
  function markSearchMatch(text, q) {
    const raw = String(text || "");
    const idx = raw.toLowerCase().indexOf(String(q || "").toLowerCase());
    if (idx < 0 || !q) return esc(raw);
    return esc(raw.slice(0, idx)) + "<mark>" + esc(raw.slice(idx, idx + q.length)) + "</mark>" + esc(raw.slice(idx + q.length));
  }
  function renderSearchResults(data, q) {
    const results = $("#map-search-results");
    if (!results) return;
    const groups = data.groups || [];
    if (!groups.length) {
      results.innerHTML = '<div class="sr-empty">没有找到与「' + esc(q) + "」相关的位置</div>";
      results.hidden = false;
      return;
    }
    let idx = 0, html = "";
    groups.forEach(g => {
      html += '<div class="sr-group"><div class="sr-group-title">' + esc(g.label) + "</div>";
      g.items.forEach(it => {
        const icon = SEARCH_ICONS[it.type] || "ic-pin";
        html += '<button type="button" class="sr-item" role="option" data-idx="' + idx + '" data-type="' + esc(it.type) + '">' +
          '<span class="sr-ic"><svg class="ic" aria-hidden="true"><use href="#' + icon + '"></use></svg></span>' +
          '<span class="sr-main"><b>' + markSearchMatch(it.name || "", q) + "</b><small>" + esc(it.sub || "") + "</small></span>" +
          '<svg class="ic sr-go" aria-hidden="true"><use href="#ic-arrow"></use></svg></button>';
        idx += 1;
      });
      html += "</div>";
    });
    results.innerHTML = html;
    results.hidden = false;
    searchState.active = -1;
  }
  async function runSearch() {
    const input = $("#map-search-input"), results = $("#map-search-results");
    if (!input || !results) return;
    const q = input.value.trim();
    if (!q) { searchState.items = []; closeSearchResults(); return; }
    if (Z.isFile) {
      results.hidden = false;
      results.innerHTML = '<div class="sr-empty">离线模式不可搜索，请通过本地服务访问</div>';
      return;
    }
    const seq = ++searchState.seq;
    results.hidden = false;
    results.innerHTML = '<div class="sr-loading"><span class="loading-ring"></span>正在搜索「' + esc(q) + "」…</div>";
    try {
      const data = await Z.apiGet("/api/search", { q, limit: 6 });
      if (seq !== searchState.seq) return;
      searchState.q = q;
      searchState.items = (data.groups || []).flatMap(g => g.items);
      renderSearchResults(data, q);
    } catch (e) {
      if (seq !== searchState.seq) return;
      searchState.items = [];
      results.hidden = false;
      results.innerHTML = '<div class="sr-empty">搜索暂不可用，请确认本地服务已启动</div>';
    }
  }
  function moveSearchActive(delta) {
    const results = $("#map-search-results");
    if (!results || results.hidden || !searchState.items.length) return;
    const n = searchState.items.length;
    searchState.active = (searchState.active + delta + n) % n;
    results.querySelectorAll(".sr-item").forEach((el, i) => el.classList.toggle("active", i === searchState.active));
    const el = results.querySelector('.sr-item[data-idx="' + searchState.active + '"]');
    if (el) el.scrollIntoView({ block: "nearest" });
  }
  async function openLocationAt(locKey, lon, lat) {
    if (lon == null || lat == null) return false;
    if (map._popup) map.closePopup();
    map.setView([Number(lat), Number(lon)], Math.max(DETAIL_MIN_ZOOM + 0.2, 15.2), { animate: false });
    await refreshPriceView(false);
    selectLocationPoint(locKey, lat, lon);
    for (let i = 0; i < 30; i++) {
      if (locKey != null && liveState.markers[locKey]) return true;
      if (locKey == null && i >= 10) {
        let bestDist = Infinity;
        for (const m of Object.values(liveState.markers)) {
          const ll = m.getLatLng();
          const d = Math.pow(ll.lat - Number(lat), 2) + Math.pow(ll.lng - Number(lon), 2);
          if (d < bestDist) bestDist = d;
        }
        if (bestDist < 0.00035) return true;
      }
      await new Promise(r => setTimeout(r, 220));
    }
    return false;
  }
  async function openStreetAt(streetKey, lon, lat) {
    if (lon == null || lat == null) return false;
    if (map._popup) map.closePopup();
    map.setView([Number(lat), Number(lon)], Math.max(13.1, Math.min(13.6, map.getZoom() || 13.25)), { animate: false });
    await refreshPriceView(false);
    for (let i = 0; i < 30; i++) {
      const marker = streetKey ? liveState.streetMarkers[streetKey] : null;
      if (marker) {
        const st = ((liveState.streetData && liveState.streetData.streets) || []).find(x => x.street_key === streetKey);
        liveState.selDistrict = null;
        liveState.selStreetKey = streetKey;
        markSelection(marker.getLatLng(), st ? `${st.name} · ${Z.fmtInt(Math.round(st.avg_unit_price || 0))} 元/㎡` : "已选街道", "location");
        return true;
      }
      await new Promise(r => setTimeout(r, 220));
    }
    return false;
  }
  function ensureRegionOption(value, label) {
    const sel = $("#m-district");
    if (!sel) return;
    if (![...sel.options].some(o => o.value === value)) {
      let og = [...sel.querySelectorAll("optgroup")].find(g => g.label === "搜索定位");
      if (!og) { og = document.createElement("optgroup"); og.label = "搜索定位"; sel.appendChild(og); }
      const opt = document.createElement("option");
      opt.value = value; opt.textContent = label;
      og.appendChild(opt);
    }
    sel.value = value;
  }
  function clearFilterFields() {
    ["m-district", "m-source", "m-rooms", "m-min", "m-max", "m-type", "m-status", "m-build", "m-age",
      "m-orientation", "m-decoration", "m-building", "m-floor", "m-floor-exact", "m-area",
      "m-tf-min", "m-tf-max", "m-tp-min", "m-tp-max"].forEach(id => { const el = $("#" + id); if (el) el.value = ""; });
  }
  async function pickSearchItem(it) {
    if (!it) return;
    if (map._popup) map.closePopup();
    closeSearchResults();
    const input = $("#map-search-input"), clear = $("#map-search-clear");
    if (input) input.value = it.name || "";
    if (clear) clear.hidden = !(input && input.value);
    if (it.type === "street") {
      clearFilterFields();
      const scope = scopeFromSearchItem(it);
      openResults(scope);
      await openStreetAt(it.street_key || it.id, it.lon, it.lat);
      return;
    }
    if (it.type === "business") {
      const wasOpen = resultState.open;
      const scope = scopeFromSearchItem(it);
      setResultScope(scope);
      ensureRegionOption("b:" + it.name, "商圈 · " + it.name);
      if (it.lon != null && it.lat != null) map.setView([Number(it.lat), Number(it.lon)], 12.25, { animate: false });
      await applyFilters();
      if (!wasOpen) openResults(scope);
      return;
    }
    if (it.type === "district") {
      const wasOpen = resultState.open;
      const scope = scopeFromSearchItem(it);
      setResultScope(scope);
      ensureRegionOption("d:" + it.name, it.name);
      if (it.lon != null && it.lat != null) map.setView([Number(it.lat), Number(it.lon)], homeView.zoom, { animate: false });
      await applyFilters();
      if (!wasOpen) openResults(scope);
      return;
    }
    // Communities and listing keywords are located regardless of the current filter set.
    // Clearing filters guarantees the target location is present in the loaded point layer.
    clearFilterFields();
    openResults(scopeFromSearchItem(it));
    if (it.location_key) await openLocationAt(it.location_key, it.lon, it.lat);
    else if (it.lon != null && it.lat != null) await openLocationAt(null, it.lon, it.lat);
  }
  function bindSearch() {
    const input = $("#map-search-input"), clear = $("#map-search-clear"), results = $("#map-search-results");
    if (!input || !results) return;
    input.addEventListener("input", () => {
      if (clear) clear.hidden = !input.value;
      clearTimeout(searchState.timer);
      searchState.timer = setTimeout(runSearch, 240);
    });
    input.addEventListener("focus", () => {
      if (input.value.trim() && results.hidden) runSearch();
    });
    input.addEventListener("keydown", e => {
      if (e.key === "ArrowDown") { e.preventDefault(); moveSearchActive(1); }
      else if (e.key === "ArrowUp") { e.preventDefault(); moveSearchActive(-1); }
      else if (e.key === "Enter") {
        e.preventDefault();
        clearTimeout(searchState.timer);
        if (searchState.active >= 0 && searchState.items[searchState.active]) pickSearchItem(searchState.items[searchState.active]);
        else if (searchState.items.length === 1) pickSearchItem(searchState.items[0]);
        else runSearch();
      } else if (e.key === "Escape") { closeSearchResults(); input.blur(); }
    });
    if (clear) clear.addEventListener("click", () => {
      input.value = ""; clear.hidden = true;
      searchState.items = []; searchState.seq += 1;
      closeSearchResults(); input.focus();
    });
    results.addEventListener("click", e => {
      const btn = e.target.closest && e.target.closest(".sr-item");
      if (!btn || !results.contains(btn)) return;
      const it = searchState.items[Number(btn.dataset.idx)];
      if (it) pickSearchItem(it);
    });
    document.addEventListener("click", e => {
      if (e.target.closest && e.target.closest(".map-search")) return;
      closeSearchResults();
    });
  }
  function bind() {
    bindSearch();
    bindResults();
    bindFavourites();
    initResizer();
    $("#m-apply").addEventListener("click", applyFilters);
    $("#m-reset").addEventListener("click", async () => {
      clearFilterFields();
      $("#m-metric").value = "reference"; refreshDistrictStyles();
      map.setView(homeView.center, homeView.zoom);
      if (resultState.open) setResultScope(scopeFromSidebar());
      await applyFilters();
    });
    $("#m-district").addEventListener("change", async () => {
      if (resultState.open) setResultScope(scopeFromSidebar());
      await applyFilters();
    });
    ["m-source", "m-rooms", "m-type", "m-status", "m-build", "m-age", "m-orientation", "m-decoration", "m-building", "m-floor", "m-floor-exact", "m-area"].forEach(id => {
      const el = $("#" + id); if (el) el.addEventListener("change", applyFilters);
    });
    ["m-tf-min", "m-tf-max", "m-tp-min", "m-tp-max", "m-min", "m-max"].forEach(id => {
      const el = $("#" + id); if (el) el.addEventListener("change", Z.debounce(applyFilters, 350));
    });
    $("#m-metric").addEventListener("change", () => { refreshDistrictStyles(); updateHud(); });
    $("#l-districts").addEventListener("change", () => {
      if (zoomMode() !== "city") liveState.districtAutoOff = false;
      syncZoomLayers();
    });
    const streetToggle = $("#l-streets"); if (streetToggle) streetToggle.addEventListener("change", syncZoomLayers);
    $("#l-listings").addEventListener("change", () => { syncZoomLayers(); if (zoomMode() === "detail" && $("#l-listings").checked) loadPoints(false); });
    $("#l-poi").addEventListener("change", async e => {
      if (e.target.checked) await loadPois();
      applyPoiVisibility();
    });
    const namesToggle = $("#l-osm-names"); if (namesToggle) namesToggle.addEventListener("change", updateLocalLabelVisibility);
    document.querySelectorAll("[data-osm-group]").forEach(el => el.addEventListener("change", updateLocalLabelVisibility));
    document.querySelectorAll("[data-poi-cat]").forEach(el => el.addEventListener("change", () => { updateLocalLabelVisibility(); scheduleOverlay(); }));
    const osmSelAll = document.querySelector('[data-osm-select="all"]');
    if (osmSelAll) osmSelAll.addEventListener("click", () => { document.querySelectorAll("[data-osm-group]").forEach(el => { el.checked = true; }); updateLocalLabelVisibility(); });
    const osmSelNone = document.querySelector('[data-osm-select="none"]');
    if (osmSelNone) osmSelNone.addEventListener("click", () => { document.querySelectorAll("[data-osm-group]").forEach(el => { el.checked = false; }); updateLocalLabelVisibility(); });
    $("#l-communities").addEventListener("change", async e => {
      if (e.target.checked) await loadCommunities();
      syncCommunityVisibility();
    });
    $("#m-admin").addEventListener("change", e => loadAdminOverlay(e.target.value));
    const zoomInBtn = $("#map-zoom-in"), zoomOutBtn = $("#map-zoom-out");
    if (zoomInBtn) zoomInBtn.addEventListener("click", () => map.zoomIn());
    if (zoomOutBtn) zoomOutBtn.addEventListener("click", () => map.zoomOut());
    map.on("zoomend", async () => {
      if (!liveState.initialized) return;
      if (zoomMode() !== liveState.mode) await refreshPriceView(false);
      else { syncZoomLayers(); if (zoomMode() === "detail") await loadPoints(false); }
    });
    map.on("moveend", () => {
      if (!liveState.initialized) return;
      const mode = zoomMode();
      if (mode === "detail") {
        if (liveState.popupOpen) { liveState.pendingReload = true; return; }
        loadPoints(false);
      }
      else if (mode === "street") refreshStreetLabels();
    });
    map.on("resize", () => {
      if (!liveState.initialized) return;
      scheduleOverlay();
      if (zoomMode() === "city") renderDistrictLabels();
      else if (zoomMode() === "street") refreshStreetLabels();
    });
  }
  async function init() {
    bindMapProgress();
    const localPromise = loadLocalBasemap();
    let summary = boot.summary || {}, districts = boot.districts || [];
    if (!Z.isFile) {
      try {
        const [summaryRes, districtsRes] = await Promise.all([Z.apiGet("/api/summary"), Z.apiGet("/api/districts")]);
        summary = summaryRes || {};
        districts = Array.isArray(districtsRes) ? districtsRes : (districtsRes.items || []);
      } catch (e) { switchOffline(); }
    } else { switchOffline(); }
    const names = [...new Set([...districts.map(d => d.district_name), ...Object.keys(ALIASES).filter(k => k.endsWith("区"))])];
    $("#m-district").innerHTML = regionOptionsHtml(names, null);
    if (!Z.isFile) {
      // 筛选下拉选项不阻塞首屏（/api/filters 可能需数秒），异步填充；列表使用默认“不限”
      Z.apiGet("/api/filters").then((facets) => {
        const regionSel = $("#m-district");
        if (regionSel) {
          const cur = regionSel.value;
          regionSel.innerHTML = regionOptionsHtml(names, facets);
          regionSel.value = cur;
        }
        const floorSel = $("#m-floor-exact");
        if (floorSel) {
          const cur = floorSel.value;
          const nums = (facets.floor_numbers || []).map(x => Number(x.value)).filter(n => Number.isFinite(n) && n > 0);
          if (nums.length) {
            floorSel.innerHTML = '<option value="">不限</option>' + nums.map(n => `<option value="${n}">${n} 层</option>`).join("");
            floorSel.value = cur;
          }
        }
        const fill = (id, list) => {
          const sel = $("#" + id); if (!sel || !list || !list.length) return;
          const cur = sel.value;
          sel.innerHTML = '<option value="">不限</option>' + list.map(x => `<option value="${esc(x.value)}">${esc(x.value)}（${Z.fmtInt(x.count)}）</option>`).join("");
          if (cur && [...sel.options].some(o => o.value === cur)) sel.value = cur;
        };
        fill("m-decoration", (facets.decorations || []).filter(x => x.value));
        fill("m-building", (facets.building_types || []).filter(x => x.value));
      }).catch(() => { /* optional facets */ });
    }
    districts.forEach(d => { if (d.district_name) liveState.districtSummary[d.district_name] = d; });
    if (liveState.live) {
      try {
        const res = await fetch("/api/geo/zz_districts.geojson");
        if (res.ok) loadDistrictPolygons(await res.json());
      } catch (e) { /* optional boundary layer */ }
    }
    bind();
    loadFavourites();
    renderFavourites();
    updateFavChrome();
    window.__mapGeo.search = { run: runSearch, pick: pickSearchItem, close: closeSearchResults, get items() { return searchState.items; } };
    window.__mapGeo.favorites = {
      toggle: toggleFavourite,
      list: () => favState.items.map(f => Object.assign({}, f)),
      isFav: isFavourite,
      open: openFavPanel,
      close: closeFavPanel,
      key: FAV_KEY,
    };
    window.__mapGeo.selection = { clear: clearSelection, mark: markSelection };
    window.__mapGeo.results = {
      open: openResults,
      close: closeResults,
      reload: () => loadResults(true),
      scopeFromSidebar,
      scopeFromDistrict,
      scopeFromStreet,
      scopeFromCommunity,
      scopeFromLocation,
    };
    syncLayerAuxState();
    if ($("#l-poi") && $("#l-poi").checked && liveState.live) await loadPois();
    const localOk = await localPromise;
    if (localOk) setBasemap();
    else {
      const failed = (localBase && localBase.failed) || [];
      mapNotice("本地 OSM 矢量底图未能加载" + (failed.length ? "（" + failed.join("、") + "）" : "") + "，请检查本地服务或数据文件后刷新。");
    }
    await refreshPriceView(true);
    liveState.initialized = true;
    schedulePrefetch();
    await focusFromQuery();
    setTimeout(() => $("#map-loading").classList.add("hidden"), 180);
  }
  // ---- 地图左上角加载进度条 ---------------------------------------------
  // 缩放 / 平移 / 换筛选之后，数据（街道行情、房源点位、列表）还没回来时显示。
  // 数据来自本地 IndexedDB 缓存时不显示（本来就没有等待）。
  let mapProgressCount = 0, mapProgressShowTimer = 0, mapProgressHideTimer = 0;
  function mapProgressLabel(path) {
    if (path.indexOf("/api/map/location-listings") === 0) return "正在加载房源列表…";
    if (path.indexOf("/api/listings") === 0) return "正在加载房源列表…";
    if (path.indexOf("/api/map/locations") === 0) return "正在加载房源点位…";
    if (path.indexOf("/api/map/streets") === 0) return "正在加载街道行情…";
    if (path.indexOf("/api/map/communities") === 0) return "正在加载小区…";
    if (path.indexOf("/api/search") === 0) return "正在搜索…";
    return "正在加载数据…";
  }
  function mapProgressBegin(path) {
    mapProgressCount += 1;
    const el = $("#map-progress");
    if (!el) return;
    const lab = $("#map-progress-label");
    if (lab && path) lab.textContent = mapProgressLabel(path);
    clearTimeout(mapProgressHideTimer);
    if (!mapProgressShowTimer && el.hidden) {
      mapProgressShowTimer = setTimeout(() => {
        mapProgressShowTimer = 0;
        if (mapProgressCount > 0 && liveState.initialized) el.hidden = false;
      }, 150);
    }
  }
  function mapProgressEnd() {
    mapProgressCount = Math.max(0, mapProgressCount - 1);
    if (mapProgressCount > 0) return;
    clearTimeout(mapProgressShowTimer); mapProgressShowTimer = 0;
    clearTimeout(mapProgressHideTimer);
    mapProgressHideTimer = setTimeout(() => {
      const el = $("#map-progress");
      if (el && mapProgressCount === 0) el.hidden = true;
    }, 240);
  }
  function bindMapProgress() {
    if (typeof Z.onApiActivity !== "function") return;
    Z.onApiActivity((delta, path) => {
      if (delta > 0) mapProgressBegin(path);
      else mapProgressEnd();
    });
  }

  // ---- 首屏之后的静默预热 ------------------------------------------------
  // 第一次打开就把行情页资源、行情接口、各区县街道价格预先取回并写进浏览器缓存，
  // 之后切页面 / 换区县 / 重复查看同一区域都能命中缓存，不用再等网络。
  let prefetchStarted = false;
  function warmAssets() {
    ["/houses/trends", "assets/trends.js?v=20270101i", "assets/business.css?v=20270101c", "vendor/chart.umd.min.js"]
      .forEach(u => { try { fetch(u, { priority: "low" }).catch(() => {}); } catch (e) { /* ignore */ } });
  }
  function schedulePrefetch() {
    if (prefetchStarted || Z.isFile) return;
    prefetchStarted = true;
    const tasks = [];
    tasks.push(warmAssets);
    const quiet = { silent: true };
    tasks.push(() => Z.apiGet("/api/stats/price_distribution", null, quiet));
    tasks.push(() => Z.apiGet("/api/trends", null, quiet));
    tasks.push(() => Z.apiGet("/api/screenshots", null, quiet));
    Object.keys(liveState.districtSummary || {}).forEach(name => {
      tasks.push(() => Z.apiGet("/api/map/streets", { district: name }, quiet));
    });
    let i = 0;
    const step = () => {
      if (i >= tasks.length) return;
      const fn = tasks[i++];
      // 每个预热任务最多等 15 秒，卡住的请求不阻塞后面的
      const guard = new Promise(r => setTimeout(r, 15000));
      Promise.race([Promise.resolve().then(fn), guard]).catch(() => {}).then(() => setTimeout(step, i <= 3 ? 800 : 1200));
    };
    setTimeout(step, 2500);
  }
  document.addEventListener("DOMContentLoaded", init);
})();

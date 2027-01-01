/* OSM 本地底图名称画布：把 OSM 地名（城市/街镇/社区/村庄）、道路、水系、绿地、轨道、用地
 * 以及 934 个有名称 POI 统一绘制到一个 Canvas 上。
 *
 * 设计目标：
 *   - 全部名称都进入同一画布；按优先级做重叠避让，保证可读（避让始终开启，不再提供“不避让”开关）；
 *   - POI 名称按分类筛选绘制，并上移给地图上的 POI 小图标留出位置；
 *   - 缩放/平移/窗口变化时重绘；离开本地 OSM 底图时隐藏；
 *   - POI 名称与地图图标共享分类筛选；POI 图标由 map.js 的 marker 绘制并响应点击。
 *
 * 用法（map.js）：
 *   const labels = window.ZZOSMLabels.create({ map, paneName: "osmNamesPane", paneZ: 345 });
 *   labels.setLocalData({ places, roads_major, water, waterway, green, rail, landuse });  // 本地底图加载后
 *   labels.setMinorData(d);                                                              // 小类道路懒加载后
 *   labels.setPoiData(poiGeoJSON.features);                                              // POI 加载后
 *   labels.setVisible(true); labels.setPoi(true, null);
 *   labels.getPlacedBoxes();  // 供楼型/POI 图标避让当前已绘制的名称
 */
(function () {
  "use strict";

  const POI_COLORS = {
    subway_station: "#2563eb", hospital: "#e11d48", education: "#d97706",
    park: "#15803d", shopping_mall: "#7c3aed", subway: "#2563eb", school: "#d97706",
    shopping: "#7c3aed",
  };
  const STYLES = {
    city: { size: 14, weight: 800, color: "#0f172a" },
    town: { size: 12.5, weight: 700, color: "#1e293b" },
    suburb: { size: 11.5, weight: 700, color: "#334155" },
    quarter: { size: 10.5, weight: 700, color: "#334155" },
    neighbourhood: { size: 10.5, weight: 600, color: "#475569" },
    village: { size: 9.5, weight: 500, color: "#64748b" },
    hamlet: { size: 9, weight: 400, color: "#7c8ba0" },
    poi: { size: 10, weight: 600, color: "#334155" },
    road_major: { size: 9.5, weight: 600, color: "#64748b" },
    road_minor: { size: 9, weight: 500, color: "#8a99ad" },
    water: { size: 10.5, weight: 600, color: "#2d7fa3", italic: true },
    green: { size: 10, weight: 600, color: "#3f7f5c" },
    rail: { size: 9, weight: 500, color: "#7c8ba0" },
    landuse: { size: 9.5, weight: 400, color: "#7c8ba0" },
  };
  const PLACE_PRIORITY = { city: 110, town: 104, suburb: 98, quarter: 92, neighbourhood: 90, village: 62, hamlet: 36 };
  const POI_PRIORITY = { subway_station: 96, subway: 96, hospital: 94, shopping_mall: 92, shopping: 92, park: 86, education: 84, school: 84 };
  const KIND_PRIORITY = { water: 88, green: 82, road_major: 78, rail: 54, landuse: 46, road_minor: 40 };
  // 图层筛选分组（与页面上的“OSM 名称图层筛选”复选框 data-osm-group 对应）
  const GROUP_KEYS = ["place-major", "place-detail", "place-village", "road-major", "road-minor", "water", "green", "rail", "landuse", "poi"];
  const PLACE_GROUPS = {
    city: "place-major", town: "place-major", suburb: "place-major",
    quarter: "place-detail", neighbourhood: "place-detail",
    village: "place-village", hamlet: "place-village",
  };

  function midLine(geom) {
    if (!geom || !geom.coordinates) return null;
    let parts = [];
    if (geom.type === "LineString") parts = [geom.coordinates];
    else if (geom.type === "MultiLineString") parts = geom.coordinates.slice();
    else return null;
    let best = null, bestLen = -1;
    for (const c of parts) {
      if (!c || c.length < 1) continue;
      let len = 0;
      for (let i = 0; i < c.length - 1; i++) len += Math.hypot(c[i + 1][0] - c[i][0], c[i + 1][1] - c[i][1]);
      if (len > bestLen) { bestLen = len; best = c; }
    }
    if (!best) return null;
    if (best.length === 1) return [best[0][0], best[0][1]];
    let total = 0;
    for (let i = 0; i < best.length - 1; i++) total += Math.hypot(best[i + 1][0] - best[i][0], best[i + 1][1] - best[i][1]);
    let acc = 0;
    for (let i = 0; i < best.length - 1; i++) {
      const seg = Math.hypot(best[i + 1][0] - best[i][0], best[i + 1][1] - best[i][1]);
      if (acc + seg >= total / 2) return [best[i][0], best[i][1]];
      acc += seg;
    }
    return [best[best.length - 1][0], best[best.length - 1][1]];
  }

  function centroidPoly(geom) {
    if (!geom || !geom.coordinates) return null;
    let rings = [];
    if (geom.type === "Polygon") rings = [geom.coordinates[0]];
    else if (geom.type === "MultiPolygon") rings = geom.coordinates.map((p) => p[0]);
    else return null;
    let best = null;
    for (const r of rings) { if (r && (!best || r.length > best.length)) best = r; }
    if (!best || !best.length) return null;
    let sx = 0, sy = 0, n = 0;
    for (const p of best) { sx += p[0]; sy += p[1]; n += 1; }
    return n ? [sx / n, sy / n] : null;
  }

  function buildLocalLabels(d) {
    const out = [];
    if (d.places && d.places.features) {
      const seen = new Set();
      for (const f of d.places.features) {
        const p = f.properties || {}; const name = String(p.name || "").trim(); const kind = p.place || "";
        if (!name || !STYLES[kind] || !f.geometry || !f.geometry.coordinates) continue;
        const c = f.geometry.coordinates;
        const key = `${kind}|${name}|${Math.round(c[0] * 300)}|${Math.round(c[1] * 300)}`;
        if (seen.has(key)) continue; seen.add(key);
        out.push({ name, lat: c[1], lon: c[0], kind, cat: kind, group: PLACE_GROUPS[kind] || "place-village", style: STYLES[kind], priority: PLACE_PRIORITY[kind] || 40 });
      }
    }
    const addLines = (features, kind, grid, useRef, group) => {
      if (!features || !features.features) return;
      const seen = new Set();
      for (const f of features.features) {
        const p = f.properties || {};
        const name = String(p.name || (useRef ? p.ref : "") || "").trim();
        if (!name) continue;
        const c = midLine(f.geometry); if (!c) continue;
        const key = `${name}|${Math.round(c[0] / grid)}|${Math.round(c[1] / grid)}`;
        if (seen.has(key)) continue; seen.add(key);
        out.push({ name, lat: c[1], lon: c[0], kind, cat: kind, group, style: STYLES[kind], priority: KIND_PRIORITY[kind] || 45 });
      }
    };
    const addPoly = (features, kind, grid, group) => {
      if (!features || !features.features) return;
      const seen = new Set();
      for (const f of features.features) {
        const p = f.properties || {}; const name = String(p.name || "").trim();
        if (!name) continue;
        const c = centroidPoly(f.geometry); if (!c) continue;
        const key = `${name}|${Math.round(c[0] / grid)}|${Math.round(c[1] / grid)}`;
        if (seen.has(key)) continue; seen.add(key);
        out.push({ name, lat: c[1], lon: c[0], kind, cat: kind, group, style: STYLES[kind], priority: KIND_PRIORITY[kind] || 45 });
      }
    };
    addLines(d.roads_major, "road_major", 0.03, true, "road-major");
    addPoly(d.water, "water", 0.02, "water");
    addLines(d.waterway, "water", 0.03, false, "water");
    addPoly(d.green, "green", 0.02, "green");
    addLines(d.rail, "rail", 0.05, false, "rail");
    addPoly(d.landuse, "landuse", 0.02, "landuse");
    return out;
  }

  function buildMinorLabels(d) {
    const out = []; if (!d || !d.features) return out;
    const seen = new Set();
    for (const f of d.features) {
      const p = f.properties || {}; const name = String(p.name || p.ref || "").trim();
      if (!name) continue;
      const c = midLine(f.geometry); if (!c) continue;
      const key = `${name}|${Math.round(c[0] / 0.02)}|${Math.round(c[1] / 0.02)}`;
      if (seen.has(key)) continue; seen.add(key);
      out.push({ name, lat: c[1], lon: c[0], kind: "road_minor", cat: "road_minor", group: "road-minor", style: STYLES.road_minor, priority: KIND_PRIORITY.road_minor });
    }
    return out;
  }

  function buildPoiLabels(features) {
    const out = [];
    for (const f of features || []) {
      const p = f.properties || {}; const name = String(p.name || "").trim();
      if (!name || !f.geometry || !f.geometry.coordinates) continue;
      const cat = String(p.category || p.poi_class || "other");
      const c = f.geometry.coordinates;
      const style = Object.assign({}, STYLES.poi, { color: POI_COLORS[cat] || STYLES.poi.color });
      out.push({ name, lat: c[1], lon: c[0], kind: "poi", cat, group: "poi", style, priority: POI_PRIORITY[cat] || 66, dy: -24 });
    }
    return out;
  }

  function create(opts) {
    const map = opts.map;
    const paneName = opts.paneName || "osmNamesPane";
    let pane = map.getPane(paneName);
    if (!pane) {
      pane = map.createPane(paneName);
      pane.style.zIndex = opts.paneZ || 345;
      pane.style.pointerEvents = "none";
    }
    pane.style.pointerEvents = "none";
    const canvas = document.createElement("canvas");
    canvas.className = "osm-name-canvas";
    canvas.style.position = "absolute";
    canvas.style.left = "0";
    canvas.style.top = "0";
    canvas.style.pointerEvents = "none";
    canvas.style.display = "none";
    pane.appendChild(canvas);

    let localLabels = [], minorLabels = [], poiLabels = [];
    let localReady = false, minorReady = false, poiReady = false;
    let visible = false, collision = true, poiOn = false, poiCats = null;
    let enabledGroups = null; // null = 全部图层；对象时按 {group:bool} 过滤
    let raf = 0;
    let placedBoxes = [];
    let stats = {
      visible: false, collision: true, localReady: false, minorReady: false, poiReady: false,
      poiOn: false, totalLocal: 0, totalPoi: 0, totalMinor: 0, drawn: 0, drawnByKind: {}, drawnPoi: 0,
      byKind: {}, byPlace: {}, poiByCat: {}, groupTotals: {}, groupEnabled: {}, groupDrawn: {},
      zoom: null, collisionSkipped: 0, canvas: { w: 0, h: 0 },
    };

    function groupOn(g) { return !enabledGroups || enabledGroups[g] !== false; }

    function recount() {
      const byKind = {}, byPlace = {}, poiByCat = {}, groupTotals = {}, groupEnabled = {};
      GROUP_KEYS.forEach((g) => { groupTotals[g] = 0; groupEnabled[g] = groupOn(g); });
      for (const l of localLabels) {
        const k = l.kind === "water" && l.cat === "water" ? "water" : l.kind;
        byKind[k] = (byKind[k] || 0) + 1;
        if (l.group) groupTotals[l.group] = (groupTotals[l.group] || 0) + 1;
        if (l.kind === "city" || l.kind === "town" || l.kind === "suburb" || l.kind === "quarter" || l.kind === "neighbourhood" || l.kind === "village" || l.kind === "hamlet") {
          byPlace[l.kind] = (byPlace[l.kind] || 0) + 1;
        }
      }
      for (const l of minorLabels) { byKind.road_minor = (byKind.road_minor || 0) + 1; groupTotals["road-minor"] = (groupTotals["road-minor"] || 0) + 1; }
      for (const l of poiLabels) { poiByCat[l.cat] = (poiByCat[l.cat] || 0) + 1; groupTotals.poi = (groupTotals.poi || 0) + 1; }
      stats.byKind = byKind; stats.byPlace = byPlace; stats.poiByCat = poiByCat;
      stats.groupTotals = groupTotals; stats.groupEnabled = groupEnabled;
      stats.totalLocal = localLabels.length; stats.totalMinor = minorLabels.length; stats.totalPoi = poiLabels.length;
      stats.localReady = localReady; stats.minorReady = minorReady; stats.poiReady = poiReady;
    }

    function poiVisible(l) {
      if (!poiOn) return false;
      if (!poiCats) return true;
      return poiCats[l.cat] !== false;
    }

    function draw() {
      const size = map.getSize();
      const z = map.getZoom();
      stats.zoom = z; stats.visible = visible; stats.collision = true; stats.poiOn = poiOn;
      if (!visible || !size.x || !size.y) {
        canvas.style.display = "none"; stats.drawn = 0; stats.drawnPoi = 0; stats.drawnByKind = {}; stats.groupDrawn = {}; stats.collisionSkipped = 0;
        placedBoxes = [];
        return;
      }
      const dpr = Math.min(2, window.devicePixelRatio || 1);
      const cssW = size.x, cssH = size.y;
      if (canvas.width !== Math.round(cssW * dpr) || canvas.height !== Math.round(cssH * dpr)) {
        canvas.width = Math.round(cssW * dpr); canvas.height = Math.round(cssH * dpr);
      }
      canvas.style.width = cssW + "px"; canvas.style.height = cssH + "px";
      stats.canvas = { w: cssW, h: cssH };
      // 保持画布对齐当前视口（Leaflet 平移/缩放会变换 map pane）
      try { L.DomUtil.setPosition(canvas, map.containerPointToLayerPoint([0, 0])); } catch (e) { /* ignore */ }
      canvas.style.display = "block";
      const ctx = canvas.getContext("2d");
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, cssW, cssH);

      const cands = [];
      for (const l of localLabels) { if (groupOn(l.group)) cands.push(l); }
      for (const l of minorLabels) { if (groupOn(l.group)) cands.push(l); }
      if (poiOn && groupOn("poi")) for (const l of poiLabels) { if (poiVisible(l)) cands.push(l); }
      cands.sort((a, b) => (b.priority || 0) - (a.priority || 0));

      const placed = [];
      const drawnByKind = {}, groupDrawn = {};
      let drawn = 0, drawnPoi = 0, skipped = 0;
      const zScale = z < 9.5 ? 0.88 : z >= 13 ? 1.08 : 1;
      const padX = 5, padY = 4;
      for (const l of cands) {
        const anchor = map.latLngToContainerPoint([l.lat, l.lon]);
        const pt = { x: anchor.x + (l.dx || 0), y: anchor.y + (l.dy || 0) };
        if (!isFinite(pt.x) || !isFinite(pt.y)) continue;
        if (pt.x < -90 || pt.y < -30 || pt.x > cssW + 90 || pt.y > cssH + 30) continue;
        const st = l.style || STYLES.poi;
        const fs = Math.round(st.size * zScale * 10) / 10;
        const font = `${st.italic ? "italic " : ""}${st.weight} ${fs}px "Noto Sans SC","Microsoft YaHei","PingFang SC",sans-serif`;
        ctx.font = font;
        const tw = ctx.measureText(l.name).width;
        const w = tw + padX, h = fs + padY;
        const box = [pt.x - w / 2, pt.y - h / 2, pt.x + w / 2, pt.y + h / 2];
        if (collision) {
          let hit = false;
          for (const b of placed) {
            if (box[0] < b[2] && box[2] > b[0] && box[1] < b[3] && box[3] > b[1]) { hit = true; break; }
          }
          if (hit) { skipped += 1; continue; }
        }
        placed.push(box);
        ctx.textAlign = "center"; ctx.textBaseline = "middle";
        ctx.lineJoin = "round";
        ctx.lineWidth = l.kind === "city" || l.kind === "town" ? 4 : 3;
        ctx.strokeStyle = "rgba(255,255,255,0.95)";
        ctx.strokeText(l.name, pt.x, pt.y);
        ctx.fillStyle = st.color;
        ctx.fillText(l.name, pt.x, pt.y);
        drawn += 1;
        drawnByKind[l.kind] = (drawnByKind[l.kind] || 0) + 1;
        if (l.group) groupDrawn[l.group] = (groupDrawn[l.group] || 0) + 1;
        if (l.kind === "poi") drawnPoi += 1;
      }
      stats.drawn = drawn; stats.drawnPoi = drawnPoi; stats.drawnByKind = drawnByKind; stats.groupDrawn = groupDrawn; stats.collisionSkipped = skipped;
      placedBoxes = placed.map(b => b.slice());
    }

    function schedule() {
      if (raf) return;
      raf = requestAnimationFrame(() => { raf = 0; draw(); });
    }

    map.on("moveend zoomend resize", schedule);

    const api = {
      canvas,
      setLocalData(d) {
        const main = buildLocalLabels(d || {});
        const minor = (d && d.roads_minor && d.roads_minor.features) ? buildMinorLabels(d.roads_minor) : [];
        localLabels = main; minorLabels = minor;
        localReady = true; minorReady = minor.length > 0;
        recount(); schedule();
      },
      setMinorData(d) {
        minorLabels = buildMinorLabels(d); minorReady = minorLabels.length > 0;
        recount(); schedule();
      },
      setPoiData(features) {
        poiLabels = buildPoiLabels(features || []); poiReady = poiLabels.length > 0;
        recount(); schedule();
      },
      setVisible(v) { visible = !!v; schedule(); },
      setPoi(on, cats) { poiOn = !!on; poiCats = cats || null; schedule(); },
      setGroups(groups) {
        if (groups && typeof groups === "object") {
          enabledGroups = {};
          GROUP_KEYS.forEach((g) => { enabledGroups[g] = groups[g] !== false; });
        } else {
          enabledGroups = null;
        }
        recount(); schedule();
      },
      getGroups() {
        const out = {};
        GROUP_KEYS.forEach((g) => { out[g] = groupOn(g); });
        return out;
      },
      getPlacedBoxes() { return placedBoxes.map(b => b.slice()); },
      redraw() { schedule(); },
      drawNow() { draw(); },
      stats() { return JSON.parse(JSON.stringify(stats)); },
    };
    window.ZZ_OSM_LABELS = api;
    return api;
  }

  window.ZZOSMLabels = { create };
})();

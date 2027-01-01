# 数据字典与文件说明

## 1. 交付文件

| 路径 | 内容 |
|---|---|
| `启动地图.bat` / `启动地图.ps1` / `停止地图.bat` / `停止地图.ps1` | 一键启动本地地图/API 服务并打开地图；只停止 `serve.py` 服务 |
| `data/web/index.html`（已移除） | 原 H5 概览/房源索引已删除；访问 `/`（302）或旧 `/index.html`（301）均重定向到 `/map.html`，直接进入地图 |
| `data/web/assets/business.css` | 基础商务主题覆盖层：白色/浅灰底、藏青主色、无衬线字体与统一卡片样式；在地图页与行情页加载；地图页其后加载 `atlas.css`，由现代 WebGIS 主题覆盖（仅 `body.map-page`） |
| `data/web/assets/atlas.css` | **地图页现代制图主题（2027-01-01 新增）**：仅作用于 `body.map-page`。左侧固定搜索/筛选面板 + 右侧“顶栏（图例/统计/贷款/列表）+ 地图画布 + 可展开的房源列表面板”工作区；浅色底图、6 档区县价格色带与 5 档房源/街道价格色带（随层级切换）、深色图注、楼型/POI 图标样式、内联 SVG 图标、滑动开关、右侧列表样式与响应式顶栏/抽屉。页脚 `Made by Open GIS Contributors`。行情页不受影响 |
| `data/web/assets/osm_labels.js` | **OSM 名称画布**：仅统计郑州市界内本地底图名称 — 6,282 个（地名 2,135、主干道 2,199、水系 143、公园 175、轨道 323、用地 1,307；另有小类道路 589 懒加载后计入）+ 934 个 POI 名称；`window.ZZ_OSM_LABELS.stats()` 返回类别计数/绘制数/开关状态、`groupTotals/groupEnabled/groupDrawn` 与 `collision:true`；`setGroups({...})` 按 10 个图层筛选；`setPoi(on, cats)` 按 POI 分类过滤名称；`getPlacedBoxes()` 返回当前已占用标签框供地图图标避让。2027-01-01 第二轮起避让始终开启（已删除“不避让”开关），POI 名称上移 24px 为图标让位；文字为石板灰阶 + 白色描边，POI 分类色为地铁蓝、学校琥珀、医院玫红、公园绿、商场紫 |
| `data/web/map.html` | 地图页（首页）：现代 WebGIS 工作区——左侧固定搜索框 + 可滚动筛选/图层（区县面 6 档分级、楼型图例、核心 POI 胶囊筛选、OSM 名称图层、行政边界对照）+ 底部 OSM 署名；右侧顶部工具条（图例、HUD、贷款计算器、房源列表开关）与下方地图画布 + 可展开的右侧房源列表。按缩放分级（市域 6 档区县均价 → 街道/板块均价 → 15 级后房源位置点/楼型图标/核心 POI 图标）；点开位置为同位置房源列表；含搜索框、列表内二次筛选、自定义缩放按钮、房源行“贷款计算”按钮与计算器弹窗；页脚 `Made by Open GIS Contributors`。已移除页眉 EPSG/快照、Leaflet 归属控件、“回到郑州市域”按钮与“不避让”开关 |
| `data/web/assets/map.js` | 地图页前端逻辑：Leaflet 画布与缩放分级、本地 OSM 底图样式与市域遮罩、6 档区县分层与 5 档价格色、街道级自动关闭均价面、区县/街道图注、楼型/价格标签与核心 POI 图标及其避让（读取 OSM 已占用框）、位置聚合弹窗与来源截图灯箱、搜索联想/键盘选择/定位（`/api/search`）、右侧房源列表（范围 + 二次筛选 + 分页 + 地图定位 + 贷款/灯箱）、筛选与图层同步、自定义缩放按钮及贷款计算器联动 |
| `data/web/trends.html` | 36 个月城市/区县行情曲线、区县对比、挂牌单价分布与明细表 |
| `data/web/gallery.html`（已移除） | 原截图档案页已下线；`/gallery.html` 以 302 重定向到 `/map.html`。127 张真实截图保存在 `raw/screenshots/`，通过房源图与 `/api/screenshots` 核验 |
| `data/web/gis.html`（已移除） | 原 Web GIS 工作台页面已下线；`/gis.html` 以 302 重定向到 `/map.html`。页面专属的 `assets/gis.js`、`assets/gis.css` 一并删除；后端 `/api/geo/*`、`/api/geoserver` 与 `data/geo/` 地理数据保留。前端现仅 `map.html` 与 `trends.html` 两个页面 |
| `data/web/assets/listing_shots.js` | 389 条真实来源页截图 → `source:source_id` 的映射（房天下 387：二手房 324、新房 63；安居客 2：新房）；由 `listing_screenshots.json` 生成，旧 `detail_fang_*.png` 仅作后备。命中房源首图显示真实“来源页截图”，其余房源显示 3 张本地档案图 |
| `data/web/assets/loan.js` | 地图页房贷计算器：已加载房源登记、选择具体房源或手动总价、公积金 / 商贷 / 组合贷、首套 / 二套、多子女额度上浮、期限与等额本息 / 等额本金、按年还款计划；政策与默认利率整理日期 2027-01-01，均可手动调整。无新增 API 或数据库字段 |
| `data/web/assets/loan.css` | 地图页“贷款计算器”按钮、房源行“贷款计算”按钮与贷款计算器弹窗样式（含移动端） |
| `raw/screenshots/compressed/*.webp` | **来源页实拍截图压缩图**：389 张（WebP 质量 76，412×900 移动端首屏），约 14.26 MB；其中 120 张由原房天下详情 PNG 压缩（120 张共 25.72 MiB → 4.23 MiB；`raw/screenshots/` 全部 127 张 PNG 约 28.1 MB 保留），269 张为本次新抓取。通过 `/screenshots/compressed/<source>_<source_id>.webp` 访问 |
| `data/web/listing_screenshots.json` | 压缩截图清单（按 `source:source_id`）：标题、来源/类型、区县、价格、页面 URL、最终 URL、页面标题、宽高、字节数、SHA-256、抓取时间、来源方式、校验结果；由 `capture_listing_shots.py` 维护 |
| `data/web/listing_screenshots_coverage.json` | 截图覆盖统计：389/368,427（0.1056%）、来源/类型分布、19 次拦截记录、访问状态与限制说明 |
| `data/zz_property.sqlite3` | 合并后的只读分析数据库（含 FTS5 trigram 索引、30 个筛选/位置索引、`listing_subway` 地铁口映射、`listings.price_quality` 价格质量列；约 1.23 GB / 1,170 MiB） |
| `data/zz_listings.csv.gz` | 全量入库挂牌（UTF-8 BOM，gzip） |
| `data/zz_listings.csv.gz` 同目录系列 | `zz_communities.csv.gz`、`zz_price_trends.csv.gz`、`zz_price_history.csv.gz` |
| `data/geo/zz_osm_local_*.geojson` / `zz_osm_poi.geojson` | 仅郑州市界内 OSM 底图 8 层（40,409 要素，10.81 MB）与 934 个有名称 POI；`osm_labels.js` 把其中全部有名称要素与 POI 名称绘制到地图画布；bbox 原始缓存已删除 |
| `data/geo/*.geojson` | WGS84 点/面地理数据；包括**全部房源点** `zz_property_points.geojson`、**位置聚合层** `zz_map_locations.geojson`、389 个有名称街道/板块均价 `zz_street_aggregates.geojson`、小区点、OSM / Overture Maps / geoBoundaries 边界与 POI，以及 8 个**按郑州市界裁剪**的本地 OSM 矢量底图图层 `zz_osm_local_*.geojson`（40,409 要素；元数据见 `zz_osm_local_basemap_metadata.json`） |
| `data/geoserver/shapefiles/` | 发布到 GeoServer 的 Shapefile 副本 |
| `raw/` | 原始 HTML/JSON gzip 与 PNG 截图；`raw/screenshots/compressed/` 为 WebP 压缩来源截图；`raw/bootstrap/` 是探测期原始响应 |
| `work/db/*.sqlite3` | 各来源独立数据库（构建统一库的中间产物） |
| `work/db/xinfang.sqlite3` | **新房楼盘库**（四站楼盘，`property_type='xinfang'`；构建时并入统一库；其它来源库为 `ke/lianjia/fang/anjuke.sqlite3`） |
| `work/logs/` | 采集清单、GeoServer 发布记录、截图说明等 |
| `work/geodata/` | 开源地理数据的原始下载与处理脚本 |
| `tools/` | 便携版 Temurin JRE 21 与 GeoServer 2.28.2（不依赖系统安装 Java） |
| `scripts/` | 可重跑采集、清洗、构建、发布、服务与校验脚本 |
| `docs/` | 方法、来源、字典、预览图 |

## 2. SQLite 表

### 2.1 `listings`（统一挂牌索引）

主键：`(source, source_id)`。**二手房**一行 = 一个站点的一张公开挂牌卡片（房天下详情不新增行，只回填）；**新房**一行 = 一个楼盘项目（来源 `source` 仍为 `ke/lianjia/fang/anjuke`）。

| 字段 | 说明 |
|---|---|
| `source` | `ke` / `lianjia` / `fang` / `anjuke`（二手房与新房共用来源名，用 `property_type` 区分） |
| `source_id` | 二手房：来源站点 ID（贝壳/链家/房天下为数字 ID，安居客为 `S...`/`R...`）；新房：贝壳/链家为项目 slug（如 `ftcdggbjnzt`）、房天下为数字 ID、安居客为数字 ID |
| `captured_at` | 最近一次采集/回填时间（ISO 8601，+08:00） |
| `url` | 来源详情链接 |
| `title` | 二手房：来源标题或摘要（不保证为小区名）；新房：楼盘名称 |
| `community_name` | 二手房：小区名；新房：楼盘名（可用 `community_id` 存项目 slug/ID） |
| `community_id` | 贝壳/链家小区 ID；其他来源为空 |
| `city` | 固定 `郑州市` |
| `district_name` | 区/县/功能区名；无法确认时为 `未标注`，不用猜测补齐 |
| `business_area` | 商圈/板块，来源卡片给出时才有 |
| `total_price_wan` | 二手房：挂牌总价（万元）；新房：总价下限/起价（万元，可能为空） |
| `unit_price_yuan_sqm` | 二手房：挂牌单价（元/㎡）；新房：参考均价/起价（元/㎡） |
| `layout` | 二手房：房型原文如 `3室2厅`；新房：户型区间如 `2室/3室`（`bedrooms` 为最小卧室数） |
| `bedrooms`, `living_rooms` | 从房型解析的卧室数/客厅数 |
| `area_sqm` | 二手房：建筑面积（㎡）；新房：建面区间下限（完整区间见 `extra.area_range`） |
| `floor_desc`, `total_floors` | 楼层描述/总楼层；贝壳、链家、安居客二手房列表与房天下详情有；新房通常无 |
| `orientation` | 朝向（安居客二手房卡片亦有） |
| `decoration` | 装修（链家二手房、部分新房详情有） |
| `building_type` | 二手房：楼型（板楼/塔楼/板塔结合…）；新房：物业类型（住宅/别墅等，来自列表或详情） |
| `build_year` | 二手房：建成年份（贝壳列表原生；链家/房天下由小区档案或同小区其他来源推断，见 `extra.build_year_source`）；新房：交房年份（无则开盘年份，见 `extra.build_year_basis`） |
| `house_age` | **房龄（年）**：二手房 = `2027 − build_year`（本快照有效 0–77 年；未知为空）；新房恒为 `0` |
| `price_quality` | **价格质量标记（2027-01-01 新增）**：空/NULL = 正常；`corrected` = 已按证据修正（18 条）；`suspect` = 价格/面积/户型冲突、保留原值但不纳入均价统计（13 条）；`low` = 二手房单价低于 1,000 元/㎡、保留原值但不纳入均价统计（158 条）。原值/说明在 `extra_json.price_raw_*`、`price_correction*`、`price_quality_note` |
| `property_type` | **`ershoufang`（二手房） / `xinfang`（新房楼盘）**；旧来源库默认 `ershoufang` |
| `follow_count`, `publish_age_text` | 关注人数、发布时长文本 |
| `tags_json` | 标签 JSON 数组 |
| `image_url` | 列表原图 URL |
| `raw_path` | 该行对应的压缩原始列表页（相对项目根目录） |
| `list_page` | 列表页码（房天下为 API 页码） |
| `list_sort` | 二手房：`default`、`homepage_featured` 或安居客叶子查询键（如 `b171__up3038`）；新房：`xinfang_list` |
| `extra_json` | 二手房：卡片原文/地址/标签/`build_year_source`/`building_type_source` 等；新房：`status, property_kind, address, area_range, total_price_range, open_date, delivery_date, developer, property_right, green_ratio, plot_ratio, property_fee, parking, property_company, sales_address, project_features, presale, planned_households, land_area, building_area, main_layout` 等；**价格质量**：`price_quality`、`price_quality_note`、`price_correction`、`price_correction_factor/method/peer_median/peer_count`、`price_raw_total_wan` 或 `price_raw_total_price_wan`、`price_raw_unit_price_yuan_sqm`、`price_quality_checked_at`；**建成年份**：`build_year_raw`、`build_year_raw_source`、`build_year_removed_reason`、`build_year_quality`；坐标：`_lon/_lat`（WGS84）、`source_bd09_lon/lat`（源 BD-09）、`coord_sys`、`coord_matched`（跨来源匹配来源）、`coord_match_note` |

### 2.2 `listing_points`（全部房源的地图位置）

主键 `(source, source_id)`。**每条入库房源都有一行**（含无坐标来源的贝壳/链家；不再只包含有源坐标的记录）。同一小区多条房源可落在同一楼栋/小区位置（同一 `location_key`），地图按位置聚合并以列表展示。

| 字段 | 说明 |
|---|---|
| `lon`, `lat` | WGS84 经度/纬度，EPSG:4326 |
| `coord_precision` | 位置精度：`building_inferred_title` / `building_inferred_attrs` / `building_inferred_roundrobin`（楼栋；归属为推断）、`building_approx_slot`（近似楼栋位，推断）、`community_centroid_xiaoqu`（贝壳/链家/房天下小区页坐标）、`community_centroid_from_matched_fang_details`（房天下详情标点聚合）、`business_area_centroid`（商圈兜底）、`district_centroid`（区县兜底）、`project_detail_coord`（新房详情页坐标，BD-09→WGS84）、`project_peer_coord`（按同名楼盘匹配其他来源坐标，推断） |
| `coord_origin` | `building_from_fang_loudong_api`、`fang_xiaoqu` / `ke_xiaoqu` / `lianjia_xiaoqu`、`fang_community_gazetteer`、`community_or_resolved_business_area_median`、`resolved_community_district_median` 等 |
| `unit_price_yuan_sqm`, `total_price_wan` | 用于地图着色/弹窗的冗余字段 |
| `community_key` | `<区县>|<规范化小区名>` |
| `location_key` | 聚合位置键：`b:<小区键>:<楼栋序号>`（楼栋）、`b:<小区键>:v<seq>`（近似楼栋位）、`c:<小区键>` / `c:gaz:<区县>|<名称>`（小区）、`a:<区县>|<商圈>`（商圈兜底）、`d:<区县>`（区县兜底）、`xf:<source>:<source_id>`（新房楼盘） |
| `geo_level` | `building` / `community` / `business_area` / `district` / **`project`（新房楼盘）** |
| `building_name`, `building_seq` | 楼栋名/序号（仅楼栋级；楼栋坐标为房天下小区页真实坐标，归属为推断） |
| `match_method` | `title`（标题栋号）/ `attrs`（总层数/建成年份/建筑类型匹配）/ `roundrobin`（均衡分配）/ `synthetic`（近似楼栋位）/ `community` / `gazetteer` / `fallback_area` / `fallback_district` / `project_point`（新房楼盘坐标） |
| `property_type` | 同 `listings.property_type`（便于地图按类型筛选/构成统计） |

### 2.3 `community_summary`（小区聚合）

主键 `community_key`（`区县|规范化小区名`）。包含 `display_name`、`district_name`、`listing_count`、`source_count`、`source_counts` JSON、`avg_unit_price`、`median_unit_price`、`avg_total_wan`、`median_total_wan`、`avg_area`、`min_area`、`max_area`、常见 `top_layouts`、`top_tags`、`top_orientations`、可用的 `lon/lat` 与 `coord_precision`、示例房源 `sample_source/sample_source_id`。`listing_count` 为该小区全部二手房记录数；`avg_unit_price/median_unit_price` 只计 1,000–300,000 元/㎡ 且 `price_quality` 非 `suspect/low` 的记录，`avg_total_wan/median_total_wan` 同样排除 `suspect/low`（总价区间 5–50,000 万元）。

### 2.4 `fang_details`（房天下详情样本）

主键 `source_id`。字段包括：`url, captured_at, raw_path, title, community_name, district_name, business_area, address, total_price_wan, unit_price_yuan_sqm, layout, area_sqm, floor_desc, orientation, decoration, publish_date, subway_text, bd09_lng, bd09_lat, wgs84_lng, wgs84_lat, coord_precision, business_avg_price, business_mom_pct, extra_json`。

### 2.5 `price_history`（挂牌价观察）

主键 `(source, source_id, observed_at, kind)`。字段：`total_price_wan, unit_price_yuan_sqm, kind, evidence_url, raw_path`。`kind=asking_list_card` 为列表卡片观察，`asking` 为详情页观察；目前均为同一采集日，不是多日价格时间序列。

### 2.6 `price_trends`（公开行情序列）

主键 `(source, scope, period, metric)`。字段：`value, unit, yoy_pct, mom_pct, evidence_url, raw_path, captured_at`。`metric=reference_price`（元/㎡，月度参考均价；11 个口径×36 个月=396 行）；`metric=published_transactions`（套，页面公开的月度成交套数；仅保存源页面 `y2>0` 的月份，共 289 行，2026-12 全缺）。`scope` 为 `郑州市` 或区县/功能区规范名。`yoy_pct/mom_pct` 在 DB 中为 NULL，展示环比由序列重算；`captured_at` 为抓取时间（本快照 2026-12-30T12:10:16+08:00）。

### 2.7 `district_summary`

主键 `district_name`。包含 `short_name, listing_count, community_count, avg_unit_price, median_unit_price, latest_reference_price, reference_mom_pct, reference_period, price_points, sources_json, ershoufang_count, xinfang_count`。`reference_mom_pct` 由公开月度序列最新两点计算（带符号，10 个中心城区）；`avg_unit_price/median_unit_price` 按 1,000–300,000 元/㎡ 有效区间且 `price_quality` 非 `suspect/low` 的全部记录（含新房参考价）计算，`listing_count` 仍为全部记录数；`community_count` 仅统计二手房小区。

### 2.8 `source_summary` / `crawl_log` / `community_profiles`

- `source_summary`：每个来源的入库条数、小区数、带坐标数、最近采集时间、访问状态说明，以及 `ershoufang_count / xinfang_count`。`captured_at` 是该来源**二手房与新房中的最大值**（所以 ke/lianjia/fang 显示的是新房时间，安居客显示二手房时间）；按类型的采集时间见 `listings.captured_at` 或 `data_quality_audit.json`。
- 说明：`with_coords` 现在等于该来源全部入库房源数（**全部房源均已上图**）。
- `crawl_log`：每次网络抓取的来源、URL、原始路径、HTTP 状态、成功标志、备注、时间。
- `community_profiles`：安居客首页 8 个小区卡片的名称、区县、板块、竣工年份、参考均价等；为小样本。
- `listings_fts`：FTS5 trigram 全文索引（`source, source_id, title, community_name, district_name, business_area, layout, tags`）。

### 2.9 `work/db/geo_communities.sqlite3`（小区与楼栋坐标库）

- `community_geo`：`key`（`fang:<xqid>` / `ke:<community_id>` / `lianjia:<community_id>`）、`source, community_id, name, district, business_area, address, bd09_lng/lat, wgs84_lng/lat, building_count, map_building_count, house_amount, build_year, building_type, avg_price, url, raw_path, fetched_at`。
  - 房天下：`scripts/crawl_fang_xiaoqu.py` 抓 `m.fang.com/xiaoqu/zz/<id>.html` + `m.fang.com/ditu/getloudongpoints/zz/<id>`（楼栋点 JSON）。
  - 贝壳/链家：`scripts/crawl_community_xiaoqu.py` 抓 `zz.ke.com/xiaoqu/<id>/`、`zz.lianjia.com/xiaoqu/<id>/` 的 `resblockPosition` 坐标。
- `building_geo`：`community_key, seq, name, dong_id, floors, build_year, building_type, bd09_lng/lat, wgs84_lng/lat, source`。仅房天下小区页有真实楼栋坐标（部分小区 API 返回 0 坐标，无楼栋记录）。

### 2.10 新房楼盘数据（`work/db/xinfang.sqlite3`、`raw/xinfang/`）

- 来源库 `work/db/xinfang.sqlite3:listings` 与统一表同结构，`property_type='xinfang'`；`scripts/crawl_xinfang.py` 的 `list` 阶段写入，`detail` 阶段回填坐标与详情字段。
- 原始存档：`raw/xinfang/<site>/list/pNNN.html.gz`、`raw/xinfang/<site>/detail/<id>.html.gz`、`raw/xinfang/ke/xiangqing/<slug>.html.gz`（贝壳楼盘信息页；链家同 slug 借用）。
- 清单 `work/logs/manifest_xinfang.json`：`sites.<site>.projects`、`list_done / list_pages_done`、`detail_done`、`blocked`。
- 构建时：剔除开封/新乡/洛阳等外地楼盘 91 个（`clean_xinfang`）；按地址/商圈推断 19 个缺失区县；按价格单位归一新房价格（`data_quality.normalize_xinfang_prices`：只有总价时 `unit_price_yuan_sqm=NULL`、总价取 `price_text` 起点；`ke:hytywabnzl` 总价 460→450）；BD-09→WGS84（`enrich_xinfang_coords`）；未取得详情坐标的楼盘按同名楼盘匹配（`coord_matched`，280 个）；`build_year` 取交房/开盘年份，`house_age=0`。
- 原始坐标查询：`GET /api/listings?property_type=xinfang` → `extra._lon/_lat`（WGS84）、`extra.source_bd09_lon/lat`（源 BD-09）、`extra.coord_matched`。

### 2.11 筛选与位置索引（2027-01-01 补齐）

- `listings` 共 25 个显式索引：`district_name`、`source`、`unit_price_yuan_sqm`、`property_type`、`build_year`、`house_age`、`area_sqm`、`total_price_wan`、`follow_count`、`total_floors`、`bedrooms`、`layout`、`orientation`、`decoration`、`building_type`、`floor_desc`、`business_area`、`community_name`、`captured_at`、`json_extract(extra_json,'$.status')`，以及 `(property_type,district_name,unit_price_yuan_sqm)`、`(property_type,source,unit_price_yuan_sqm)`、`(property_type,unit_price_yuan_sqm)`、`(source,district_name)`、`(district_name,business_area)` 组合索引。
- `listing_points` 共 4 个位置索引：`(location_key,source,source_id)`、`(lon,lat)`、`district_name`、`community_key`。
- `listing_subway`（2027-01-01 新增）：`source, source_id, station, distance_m`，主键 `(source, source_id, station)`，另有 `idx_subway_station(station, source, source_id)`；记录房源位置 1 km 直线距离内的 OSM 地铁站。204 个 OSM 站名（210 个节点）中 195 个有房源覆盖，数据质量修复后共 374,382 条关系、225,738 条房源在 1 km 内（楼栋归属重排后关系数较原 374,442 少 60，覆盖房源数不变）。`scripts/build_subway_mapping.py` 生成，`build_dataset.py` 自动调用。
- 合计 30 个显式索引（`listings` 25、`listing_points` 4、`listing_subway` 1）；覆盖全部 368,427 条房源与对应位置记录。`build_dataset.py` 新建库时调用 `ensure_filter_indexes()` 并执行 `ANALYZE`；`scripts/ensure_filter_indexes.py` 可对现有库幂等建索引并刷新统计。
- 说明：朝向、装修、建筑类型、户型布局等筛选条件在 API 中为 `LIKE '%…%'` 子串匹配，B-tree 索引不会命中前导通配符；关键词搜索（3 字符以上）继续由 `listings_fts` FTS5 trigram 处理。

### 2.12 价格质量与有效统计口径（2027-01-01）

- 有效价格区间：**1,000–300,000 元/㎡**；`data_quality.price_valid_sql()` 同时要求 `COALESCE(price_quality,'') NOT IN ('suspect','low')`。社区、区县、街道、位置聚合、`/api/filters` 的单价范围、`/api/stats/price_distribution` 与审计共用该谓词；`/api/map/streets` 与 `/api/map/locations` 额外返回 `valid_price_count`（用于该位置/街道均价的实际样本数）。记录数 `count` 仍含全部记录。
- `corrected`（18 条）：安居客 12 条按同小区有效中位价选择 ÷100/÷1,000/÷10,000，新房 6 条按价格单位归一（5 条仅总价、1 条被推荐区块污染）。原值见 `price_raw_*`；修正依据见 `price_correction*`。
- `suspect`（13 条）：保留原总价/单价，`price_quality_note` 记录与同小区中位价/面积/户型的冲突；不参与均价/中位数/区间。`low`（158 条）：二手房单价低于 1,000 元/㎡，保留原值、不参与统计。171 条合计占 368,427 条的 0.046%。
- 行业务口径：`house_age=2027-build_year`；低于 1950 的源年份无效；房天下小区档案的 1905 占位不进入有效年份，也不作为同小区推断依据（但同小区其他有效年份仍可重推）。`extra_json.build_year_source` 记录推断来源，`build_year_raw`/`build_year_removed_reason` 保留被拒原值；1915 年那一行改为同小区推断的 2016 年。

## 3. 原始与导出格式

- 原始列表/详情/行情：gzip 压缩的 HTML 或接口响应文本，文件名包含来源与页码/ID；`work/logs/manifest_*.json` 记录参数与计划。
- 截图：原始 PNG 在 `raw/screenshots/`（127 张：120 张房天下详情 + 列表/行情/验证证据），说明在 `data/web/screenshots.json` 与 `work/logs/screenshot_manifest.json`；`screenshot_index.js` 与截图档案页面已移除。来源页截图压缩为 WebP 存于 `raw/screenshots/compressed/`（389 张），清单为 `data/web/listing_screenshots.json`，覆盖统计为 `data/web/listing_screenshots_coverage.json`；`data/web/assets/listing_shots.js` 由压缩清单生成（旧 PNG 仅后备），把真实来源截图对应到房源行首图。被采集房源第 2、3 张与未采集房源仍为本地档案图；拦截尝试记录在 `work/logs/listing_screenshots_blocked.json`。
- `data/file_manifest.csv`：`path, bytes, sha256, modified_utc`。
- 统一 GeoJSON 均为 WGS84（EPSG:4326），坐标为 `[经度, 纬度]`。

## 4. API 速查（`http://127.0.0.1:8788`）

| 方法/路径 | 说明 |
|---|---|
| `GET /api/health` | 健康检查与入库条数 |
| `GET /api/summary` | 计数、来源与访问状态 |
| `GET /api/districts` | 区县聚合/行情摘要 |
| `GET /api/filters` | 可选筛选值、数量与范围（`property_types, sources, sources_by_type, districts, business_areas, subway_stations, floor_numbers, orientations, decorations, building_types, xinfang_status, floor_levels, room_options, ranges, ranges_by_type`）；新增商圈 332、地铁口 195、具体楼层 32 个。数值范围合并为一次扫描，冷启动约 3.1 秒、缓存 300 秒；**2027-01-01 起单价范围按 1,000–300,000 元/㎡ 且排除 suspect/low 的有效样本计算**（`build_year` 范围 1950–2029、房龄 0–77） |
| `GET /api/listings` | 参数：`q, source, district, property_type, rooms, layout, orientation, decoration, building_type, floor_level, floor_exact, build_year_min/max, house_age_min/max, total_floors_min/max, area_min/max, unit_price_min/max, total_price_min/max`（旧 `price_min/max` 仍为总价万元）, `business_area, subway_station, follow_min, status, has_coords, sort, page, page_size`。**2027-01-01 第二轮新增 `scope_type / scope_key`**：`city`（忽略）、`district`（`district_name` 精确）、`business`（`business_area` 精确）、`street`（`s:<district>|<business_area>`，district + business_area 精确）、`community`（`p.community_key` 精确）、`location`（`p.location_key` 精确）、`subway`（`listing_subway.station` 精确）；非法类型/缺失或格式错误 key 返回 400，不传时行为不变。与筛选、排序、分页叠加；实测 城市 368,427、金水区 70,513、花园路商圈/街道 5,739、正弘数码公寓 1,056、单位置 212。返回 `items` 含 `listings` 全部列的语义：`tags_json` 解析为 `tags`、`extra_json` 解析为 `extra`（其余 31 列同名原样，含 `price_quality`），另加位置字段与房天下详情字段；信息无删减。`sort` 支持 `build_year_desc/asc, house_age_asc/desc, follow_desc, recent`；右侧列表默认 `recent`（最新入库） |
| `GET /api/communities` | 小区聚合查询：`q, district, source, has_coords, sort, page, page_size` |
| `GET /api/map/points` | 地图房源点：`source, district, price_min, price_max, limit` |
| `GET /api/map/streets` | **街道/板块均价聚合**（按当前筛选）：筛选参数同 `/api/map/locations`；返回 `streets`（389 个有名称的街道/板块，排除“未标注板块”；字段 `name, district_name, count, valid_price_count, avg_unit_price, min/max, n_xinfang, n_ershoufang, lon, lat`）、`districts`（区县汇总，含 `valid_price_count`）、`total_listings`、`priced_listings`、`valid_priced_listings`；均价/区间仅计 1,000–300,000 元/㎡ 且未标记 suspect/low 的样本；缓存 180 秒。用于 ~11.2–14.9 级，不加载房源点 |
| `GET /api/map/locations` | **位置聚合**（全部记录按楼栋/小区/商圈/区县/新房楼盘聚合）：`source, district, business_area, subway_station, rooms, property_type, orientation, decoration, building_type, floor_level, floor_exact, build_year_min/max, house_age_min/max, total_floors_min/max, area_min/max, price_min/max`（单价元/㎡）, `total_price_min/max`（总价万元）, `follow_min, status, limit`，以及 `bbox=minLon,minLat,maxLon,maxLat`（15 级后仅取当前视野）；返回 `total_locations, total_listings` 与每个位置的 `location_key, lon, lat, count, valid_price_count, avg_unit_price, min/max, geo_level, building_name, n_xinfang, n_ershoufang…`；均价/区间同样按有效价格口径，`count` 为全部记录数。**2027-01-01 第二轮新增** `building_kind`（`villa/garden/high/mid/multi/low/residential`，按位置内楼型分类众数，平票按 villa>garden>high>mid>multi>low>residential）、`building_kind_label`（别墅/洋楼/高层/小高层/多层/低层/住宅）、`avg_total_floors`（仅统计 >0 楼层，1 位小数）、`building_type`（原始楼型众数）。数据质量修复后全库 53,773 位置分布：高层 25,591、多层 20,945、小高层 3,932、住宅 2,311、低层 778、别墅 197、洋楼 19；中心区 851 位置中多层 642、高层 133、小高层 40、住宅 29、低层 7 |
| `GET /api/map/location-listings` | **某位置的全部记录列表**：`location_key` + 与 `/api/map/locations` 相同筛选 + `page, page_size`（分页；地图弹窗“加载更多”）；`items` 含 `listings` 全部列与 `extra/tags` |
| `GET /api/map/location-of` | 单条房源 → 地图位置：`source, source_id`（`map.html?focus=source:id` 定位用） |
| `GET /api/search` | **地图搜索（2027-01-01 新增）**：`q`（最长 60 字）、`limit`（1–20，默认 6）。返回 `{"q","groups":[{"type","label","items"}],"total"}`；分组为小区（`community_summary`，回溯代表 `location_key` 与坐标）、街道/板块、商圈、区县（后三类由 `data/geo/zz_street_aggregates.geojson` 汇总）与房源关键词（≥3 字走 `listings_fts` trigram 短语查询，1–2 字用 `LIKE` 兜底，按位置去重）。空 `q` 返回空结果；服务端缓存 300 秒（最多 128 条）。全部为本地查询，无外部请求 |
| `GET /api/map/communities` | 地图小区质心：`district, business_area, subway_station, source, limit` |
| `GET /api/trends` | 行情序列：`scope` 可选 |
| `GET /api/stats/price_distribution` | 挂牌单价 2,000 元/㎡ 分桶：`district, source`；**2027-01-01 起仅计 1,000–300,000 元/㎡ 且未标记 suspect/low 的记录**（与地图/社区/区县口径一致） |
| `GET /api/geo/{name}.geojson` | 地理图层（白名单文件名） |
| `GET /api/screenshots` | 原始 PNG 截图档案清单（127 条）；压缩来源截图清单见 `data/web/listing_screenshots.json` 与 `/screenshots/compressed/` |
| `GET /api/geoserver` | GeoServer 在线状态与 WFS 地址 |

注：Web GIS 前端页面已下线（`/gis.html` 302 → `/map.html`）；上表中的 `/api/geo/{name}.geojson`、`/api/geoserver`、`/api/map/communities` 等后端接口与地理数据继续保留，地图页自身也使用本地 OSM 底图、行政边界与街道聚合接口。贷款计算器为纯前端计算（`assets/loan.js`），不调用新接口、不修改数据库；其默认利率与政策口径整理日期为 2027-01-01，详见 `docs/METHODOLOGY.md` §16 与计算器内“政策与利率口径”。地图搜索同样只查询本地 SQLite 与街道聚合文件，不访问外部服务；地图页的 OSM 署名已从 Leaflet 默认归属控件移至左侧栏底部“© OpenStreetMap contributors”，并保留行情、地图两个页面。2027-01-01 第二轮起：右侧房源列表通过 `/api/listings` 的 `scope_type/scope_key` 与列表内条件查询本地数据，默认排序 `recent`；楼型/价格标签、核心 POI 图标与全部避让均在浏览器本地计算，不新增外部请求；页脚 `Made by Open GIS Contributors` 为制作署名。

## 5. GeoServer

- 地址：`http://127.0.0.1:8600/geoserver`
- 工作区：`zz`
- 图层：`zz:zz_districts`（面）、`zz:zz_overture_admin`（面，Overture 14 个郑州单元）、`zz:zz_listings`（点）、`zz:zz_communities`（点）、`zz:zz_pois`（点）
- WFS 示例：`http://127.0.0.1:8600/geoserver/zz/ows?service=WFS&version=1.1.0&request=GetFeature&typeName=zz:zz_districts&outputFormat=application/json`
- 管理员账号为 GeoServer 初始值 `admin / geoserver`，仅绑定本机回环地址；如要改变绑定地址或对外提供服务，必须先改密码并评估访问控制。

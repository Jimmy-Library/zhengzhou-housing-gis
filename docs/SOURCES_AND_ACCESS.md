# 数据来源、访问状态与许可

采集日期：2026-12-30 至 2026-12-31（Asia/Shanghai）。本文件记录本次快照实际访问的 URL、返回状态与使用边界，不把搜索摘要或猜测当作来源。**2026-12-31 15:22 更新**：贝壳、链家、安居客均在用户自行登录的会话下采集；四站新增**新房楼盘**（`scripts/crawl_xinfang.py`）；安居客二手房完成 16 个区县市全量（136,986 条）；最终快照 368,427 条 = 二手房 367,564 + 新房 863。**2027-01-01 补充**：地图页界面重设计与搜索定位不新增外部数据源，搜索只查询本地数据库与街道聚合文件；OSM 署名移至左侧栏底部，详见 §6。**2027-01-01 第二轮**：区县分层、楼型/核心 POI 图标与右侧房源列表仍只使用现有本地数据库、街道聚合与 OSM 数据，无新增外部来源。**2027-01-01 数据质量轮**：未新增或重抓外部房源，修正与标记仅依据已归档的源卡片/详情页、同小区有效记录和原始行情页；详见 §7。

## 1. 房产信息源

### 贝壳找房

- 入口：<https://zz.ke.com/>；城市二手房列表 <https://zz.ke.com/ershoufang/>（自报约 121,012 套）。
- 登录：用户通过 `work/login/login_helper.py` 在可见的专用浏览器窗口自行登录；Cookie 会话保存于 `work/login/state_ke.json`（敏感凭据，**不随交付分发**、不写入日志/文档）。脚本启动时先校验登录态；跳转 `clogin.ke.com` 视为登录失效并停止。
- 访问状态（登录态下）：分区列表 200，如金水区 23,779 条、中原区 13,163 条等；第 1 页及后续分页均可读。2026-12-30 14:02 两站并发时曾触发 `hip.ke.com/captcha` 风控；冷却后恢复。17:56 曾因 SSL EOF 网络中断停止；21:36 恢复续采并完成剩余区县。
- 采集方式：`scripts/crawl_ke_auth.py`。每个查询最多 100 页×30 条；超过上限的区县按 总价 p1–p7 → 户型 l1–l6 → 面积 a1–a8 → 朝向 f1–f5 → 楼层 lc1–lc3 逐级拆分，保证叶子查询 ≤ 100 页。1.6 s/页、每 450 页暂停 180 s；遇临时验证码冷却 900 s 重试（≤3 次）。
- 本次采用：16 个区县市、去重 **120,969 条**列表卡片；原始页 `raw/ke/listings_auth/`；进度/分叶计数 `work/logs/manifest_ke_auth.json`；未抓详情页/小区页。
- 小区页坐标（2026-12-31 新增）：`https://zz.ke.com/xiaoqu/<community_id>/`（登录态 200；含 `resblockPosition` 小区坐标、楼栋总数、房屋总数、地址等）。`scripts/crawl_community_xiaoqu.py` 在贝壳/链家列表采集全部结束后按小区房源量抓取（先 ≥5 套，约覆盖 95% 房源），仅用于把无源坐标的房源落到所属小区；原始页 `work/geodata/raw/ke/xiaoqu/`，结果入 `work/db/geo_communities.sqlite3`。**贝壳小区页只有小区坐标，没有楼栋坐标/每套房的楼栋号**。
- **新房**（2026-12-31）：`https://zz.fang.ke.com/loupan/`（`zz.ke.com/loupan/` 302 到新房站）列表 58 页×10，去重 400 个楼盘（含开封/新乡/洛阳等外地楼盘 91 个，构建时剔除，保留郑州 309 个）；项目页 `https://zz.fang.ke.com/loupan/p_<slug>/` 含 `data-coord="lat,lng"`、最新开盘、参考均价、总价区间；`/xiangqing/` 楼盘信息页含开发商、产权、绿化率、容积率、物业费、车位、物业公司、售楼处、规划户数、交房等。`scripts/crawl_xinfang.py` 抓取；详情成功 26 个（其余遇 `CAPTCHA` 页立即停止，冷却后可续采）。
- `robots.txt`（<https://zz.ke.com/robots.txt>）：具名搜索引擎之外，`User-agent: *` 为 `Disallow: /`。本次按用户要求使用其本人登录态、低频顺序采集，仅作个人本地研究；不对外分发原始页面与数据。
- 版权/条款：页面内容、图片与数据库权利归贝壳/链家及其许可方；仅作个人核对与有限引用，不主张再分发权。

### 链家

- 入口：<https://zz.lianjia.com/>；城市二手房列表 <https://zz.lianjia.com/ershoufang/>（自报约 23,787 套/金水区等）。
- 登录：同贝壳，用户自行登录；`work/login/state_lianjia.json` 保存会话（敏感、不随交付分发）。
- 访问状态：登录态下列表 200；**任意查询第 34 页及以后返回 0 条**（pg33 可返回，pg34/50/70 空），因此每个叶子查询最多 33 页×30 条 ≈ 990 条；脚本通过 总价/户型/面积/朝向/楼层 拆分覆盖。14:02 曾触发 `hip.lianjia.com/captcha`；之后改为顺序采集。23:45 在金水区第 837/1005 页（`pg23p6l3a6`）末页连续两次返回 0 卡片而中断，次日 08:00 复测该页已恢复 2 条（站点瞬时为空/限流，登录态仍有效）；脚本已加末页冷却重试（20s/45s）与“仍为空则记录并截断该叶”的容错，2026-12-31 08:01 从断点续采。
- 采集方式：`scripts/crawl_lianjia_auth.py`；与贝壳**顺序**执行（`work/logs/run_lianjia_after_ke.py` 调度器在贝壳进程结束后自动启动）。
- 本次采用：**102,114 条**二手房（16 个区县市全量完成；2026-12-31 11:25 最后重建前采完，5,088 页，`ALL DONE unique_total=102114`）；原始页 `raw/lianjia/listings_auth/`；`work/logs/manifest_lianjia_auth.json`；未抓二手房详情页。新房列表在登录态过期（`clogin`）前抓到 30 个楼盘，详情 9 个（遇 CAPTCHA 停止）。
- 小区页坐标：`https://zz.lianjia.com/xiaoqu/<community_id>/`（登录态 200；`resblockPosition` 小区坐标 + 楼栋总数/房屋总数）；与贝壳同一 `crawl_community_xiaoqu.py` 排队抓取，仅用于小区级定位，无楼栋坐标/楼栋号。
- `robots.txt`：`User-agent: *` 为 `Disallow: /`；版权同贝壳。

### 房天下

- 移动端二手房列表：<https://m.fang.com/esf/zz/>（200，GBK，首屏 30 条；站点页面元数据自报 122,321 套）
- 移动端列表 XHR：`https://m.fang.com/esf/?c=esf&a=ajaxGetList&city=zz&lsclass=defaultlist&firstPageSize=30&pagesize=100&page=...`；参数详细记录在 `work/logs/manifest_fang.json`
- 移动端详情：`https://m.fang.com/esf/zz/{type}_{houseid}.html`（UTF-8）；`scripts/crawl_fang_details.py --limit 7495` 对全部 7,495 条列表房源请求详情，2026-12-30 13:38–21:20（约 7 小时 42 分）成功解析 **7,276** 条，失败/失效 **219** 页跳过；其中 **7,271** 条有 WGS84 坐标；原始页 `raw/fang/details/`，逐页结果 `work/logs/manifest_fang_details.json`。
- 查房价：<https://m.fang.com/fangjia/zz/> 及 `zz_list_{district_id}/`（36 个月 `pageConfig` 序列；原始文件在 `raw/fang/market/`）
- 访问行为：列表约 120 页后重复率激增，采集在唯一数平台期停止；详情失败页直接跳过，不无限重试。
- 本次采用：列表 **7,495** 个唯一房源；详情 **7,276** 条（219 页失败）；行情 396 个价格点；相关截图在 `raw/screenshots/`。
- **小区页与楼栋坐标**（2026-12-31 新增，公开可访问）：`https://m.fang.com/xiaoqu/zz/<xqid>.html`（200；小区概况、楼栋分布静态图）与 `https://m.fang.com/ditu/getloudongpoints/zz/<xqid>`（200 JSON；全部楼栋 `dongname, dongid, floor, buildage, BuildCategory, baidu_coord_x/y`，BD-09；部分小区 `data` 为空或坐标为 0）。从 7,382 个详情原始页中提取 **2,492** 个小区 ID，由 `scripts/crawl_fang_xiaoqu.py` 抓取（多进程分片、限速/暂停）；**成功 1,979 个小区**（782 个有楼栋坐标、11,953 栋），之后触发房天下滑块验证页 `https://check.3g.fang.com/check.html`，已立即停止、未尝试绕过；剩余约 513 个未抓。结果入 `work/db/geo_communities.sqlite3`（`community_geo` + `building_geo`）。这是**楼栋级位置**的唯一真实坐标来源；它只提供楼栋位置，不提供“哪套房在哪个楼栋”，后者在构建时按标题栋号/总层数/年代/类型推断（见 METHODOLOGY §5.1）。原始页 `work/geodata/raw/fang/xiaoqu/`。
- **新房**（2026-12-31）：`https://zz.newhouse.fang.com/house/s/`（第 1 页；第 2 页起为 `/house/s/b92/`、`b93/`…，即页码+90）列表每页 20 个；卡片含楼盘名、户型/建面区间、区县、地址、销售状态、物业类别、标签、参考均价、总价起；项目页 JSON-LD 含开盘/交房时间、开发商、产权、装修、建筑类别、售楼地址与 geo（BD-09）。第 2 页起多次触发 `check.3g.fang.com` 滑块验证，脚本立即停止；最终保留 144 个楼盘列表记录、无详情/坐标。
- 版权/条款：房天下页面及其房源图片权利归原权利人；仅保留公开信息用于个人研究和核对。

### 安居客（2026-12-31 登录后采集）

- 首页：<https://zhengzhou.anjuke.com/>（200，约 369 KB HTML；早期匿名只保留 8 条精选二手房与 8 个小区价格样本）。
- 登录：2026-12-31 13:17 用户通过 `work/login/login_helper.py --site anjuke` 在可见 Chrome 中完成安居客登录；`work/login/state_anjuke.json` 保存 Cookie（敏感凭据，不随交付分发）。登录后 `zhengzhou.anjuke.com/sale/` 200（约 1.36 MB），无验证码；未登录/被风控时仍会跳 `callback.58.com/antibot/verifycode`（历史证据 `raw/screenshots/blocked_anjuke.png`），脚本不绕过。
- 二手房列表：`https://zhengzhou.anjuke.com/sale/<district>/...`。实测单查询硬上限 `total=3000`（50 页×60 条）；过滤页不返回 total，从分页锚点取最大页码。组合筛选 URL 必须为 `/sale/<district>/a<area>-b<room>-p<page>-up<price>/`（如 `a163-b169-p2-up3037`）；错误顺序（`b169/up3037/`、`p2/up3037/`）会被静默忽略。`scripts/crawl_anjuke_auth.py` 按 区县→房型（b169–b174）→单价（up3037–up3043）→面积（a163–a170）自适应拆分；2 workers、1.0 s/页、每 120 页暂停 20 s；遇 58 验证码立即停止。
- 本次采用：**136,986 条二手房**（16 个区县市全部完成；421 个叶子查询、4,009 页：金水 24,579 / 中原 15,655 / 二七 14,478 / 管城 13,211 / 新郑 11,973 / 郑东 11,940 / 惠济 8,694 / 荥阳 7,915 / 高新 6,910 / 中牟 6,314 / 航空港 5,421 / 经开 4,362 / 上街 4,227 / 新密 687 / 巩义 554 / 登封 64，另 2 条区县缺失）；原始页 `raw/anjuke/listings_auth/`；`work/logs/manifest_anjuke_auth.json`（state=done，无 blocked）。登录态过期后可重跑续采。未抓二手房详情页；卡片字段含户型、面积、朝向、楼层/总层数、建造年份、小区/商圈、总价/单价、标签，装修/建筑类型/关注/发布时间为空。
- 新房：桌面 `/loupan/` 被 58 反爬返回 723 字节占位；移动端 `https://m.anjuke.com/zz/loupan/all/pN/`（19 页，每页 20 个，共 380 个）可用，详情 `https://m.anjuke.com/zz/loupan/<id>/` 的 JSON-LD 含 geo（BD-09）、开盘时间、户型、物业类型、楼盘特点、开发商、预售证等；380 个详情全部成功并全部带坐标；原始页 `raw/xinfang/anjuke/`。
- 版权/条款：页面、图片与数据权利归安居客/58 集团及原权利人；仅作个人研究核对。

### 关于登录与用户授权

- 用户明确要求“登录后保存数据”，并自行在本机的专用可见窗口完成贝壳、链家与安居客登录（安居客 2026-12-31 13:17）；`work/login/login_helper.py` 检测登录成功后保存 state 文件并关闭窗口。房天下为公开移动端接口，无需登录。
- 采集脚本仅读取本地 state 文件；若会话过期（跳回 `clogin`）会停止并提示重新登录。**采集完成后已删除 `work/login/state_*.json`（含 partial）、`profile_*` 与登录成功截图等敏感会话文件**；如需重采，请通过登录助手重新登录生成新 state。
- 除用户主动登录的站点外，未读取系统其他浏览器配置、Cookie、密码管理器或登录数据，未尝试撞库、绕过验证码或伪造身份。安居客登录后若再遇 58 验证码仍立即停止；贝壳/链家/房天下新房详情遇 CAPTCHA/滑块/登录跳转均停止该站点、不绕过。
- 两站 `robots.txt` 对通用爬虫为 `Disallow: /`，本次采集完全基于用户本人登录态与明确要求，仅用于个人本地研究；原始页面/数据不对外分发。若再次公开或商业使用，应自行评估平台条款与授权。

## 2. 开源地理信息源

### OpenStreetMap（OSM）

- **本地底图名称与 POI 名称（2026-12-31 晚；数量已按市界裁剪更新）**：本地 8 个仅含郑州市界内要素的 OSM 图层中，有名称要素为：地名 2,135（城市 14、街镇 88、suburb 115、quarter 13、neighbourhood 10、村庄 997、小地名 898）、有名称主干道 2,199 处标注、小类道路 589 处标注（z≥11.6 随小类道路加载）、水系/河道 143、公园绿地 175、轨道线名 323、用地名称 1,307；本地名称合计 6,282 个（加载小类道路后 6,871 个）。另有 `zz_osm_poi.geojson` 的 934 个有名称 POI（教育 478/地铁 210/医院 70/公园 140/商场 36，均在中心城区 bbox 内，不受市界裁剪影响）。全部名称来自 OpenStreetMap（ODbL 1.0），随本地裁剪后的数据一次性下载，运行时零 OSM 在线请求；在 15 级及以上且开关开启时显示，市域/街道均价级自动隐藏。

- 边界：Nominatim 查询“郑州市”及辖区，`format=jsonv2&polygon_geojson=1`，结果原始保存于 `work/geodata/raw/osm/nominatim_lookup_probe.json`。
- 取得：郑州市（admin_level 5）、金水区、二七区、中原区、管城回族区、惠济区、上街区、中牟县、巩义市、荥阳市、新密市、新郑市、登封市（admin_level 6）、郑州航空港经济综合实验区（admin_level 7），共 14 个多边形。
- 未取得边界关系：郑东新区、高新区、经开区在 OSM 中为 `place=suburb` 节点，没有可作为行政边界的闭合关系；不伪造面。因此 `zz_districts.geojson` 目前仅 7 个有可验证边界的展示单元。
- POI：Overpass API 查询公共设施，原始 2,965 个元素（包含未命名绿地等），清洗为 934 个有名称的轨道/地铁站、医院、学校、公园、商场。
- 许可：© OpenStreetMap contributors，ODbL 1.0；署名与相同方式共享要求适用于衍生数据库。
- 底图（2026-12-30 本地化，2026-12-31 晚按郑州市界裁剪）：OSM 志愿瓦片服务器 `tile.openstreetmap.org` 对本应用返回 “App is not following the tile usage policy … http://osm.wiki/Blocked”，已**停用 OSM 在线瓦片**。郑州区域底图素材改为一次性从 Overpass API 按 bbox 下载，再由 `work/geodata/scripts/build_osm_basemap.py` 读取 `zz_osm_admin.geojson` 中 `name=郑州市` 的 OSM 行政边界，对道路、轨道、水系、绿地、用地、地名全部做点包含/线面求交裁剪，生成仅含郑州市界内要素的 WGS84 GeoJSON（`data/geo/zz_osm_local_*.geojson`，8 个文件共 40,409 个要素、10.81 MB / 10.31 MiB）与离线数据包 `data/web/assets/osm_basemap.js`（10.81 MB / 10.31 MiB，10,811,613 B，仅 `file://` 或接口不可达时加载）。**bbox 原始下载缓存（含其他地区要素，约 8.8 MB gzip）已在构建后删除**，项目内不再保留其他地区的底图数据；如需重采可重新下载，脚本会自动再次裁剪。两幅地图运行时只读取本站裁剪后的文件，**不再请求任何 OSM 在线瓦片/API**；底图固定为本地 OSM 矢量图层，不提供在线底图切换，地图页与 Web GIS 已移除底图选择控件和在线底图回退。Overpass 仅用于一次性素材下载，不是运行时依赖。

### geoBoundaries

- API：<https://www.geoboundaries.org/api/current/gbOpen/CHN/ADM2/>、`.../ADM3/`
- 文件：`work/geodata/raw/geoboundaries/geoBoundaries-CHN-ADM3.geojson`、ADM2
- 筛选：ADM2 仅 `Zhengzhoushi`（郑州中心城区聚合面，不是十个功能区）；ADM3 中 12 个郑州正式区县市（6 区 + 5 县级市 + 1 县）。已排除“Xinmin City”（辽宁新民，非郑州新密）。
- 许可：本快照所取 CHN ADM3 的 geoBoundaries API 元数据 `boundaryLicense` 为 **ODbL 1.0**（源为 Lee Beryman / OpenStreetMap），使用需署名 © OpenStreetMap contributors；`data/geo/zz_geoboundaries_admin.geojson` 为 12 个正式区县市。ADM2 源元数据为 PDDL v1.0，未交付（其 7 个旧称/聚合面不代表完整郑州市域）。

### Overture Maps Divisions

- 探测到的最新 release 路径：`release/2026-12-16.0/theme=divisions/type=division*/`；已在线验证 `division`/`division_area` 字段及郑州 14 个单元的 ID/名称/层级（`division_area` 的郑州要素位于 `part-00007-...`）。
- 结果：**已取得并交付 `data/geo/zz_overture_admin.geojson`**，包含 release `2026-12-16.0` 的 14 个郑州单元面（郑州市、金水区、二七区、中原区、管城回族区、惠济区、上街区、中牟县、巩义市、荥阳市、新密市、新郑市、登封市、郑州航空港经济综合实验区），WGS84，共 620,182 bytes；`overture.status=available_in_snapshot`。
- 取得方法：首次以远程 `ST_AsGeoJSON(geometry)` 扫描 S3 分区超时；随后获准做一次限时重试，单流下载唯一含郑州 14 行的 `part-00007-...parquet`（596.2 MB）到本地，使用 DuckDB `MATERIALIZED CTE` 先按 bbox 与 `division_id` 过滤 14 行，再仅对 14 个几何做 `ST_AsGeoJSON`，约 0.2 秒完成查询。原始 parquet 保留在 `work/geodata/raw/overture/cache/`，原始几何快照在 `work/geodata/raw/overture/zz_division_area_geom.json`。
- 比对结论：Overture 的 14 个同名面与 OSM 层逐一 `shapely.equals=True`，顶点数和面积一致（郑州市约 7778.7 km²），属于同一几何来源；Overture 的增量价值是 GERS ID、subtype/admin_level、parent、wikidata、population 等元数据，不应把两者的“一致”宣传成两个独立权威来源的相互验证。郑东新区、高新区、经开区在 Overture 中也只有 macrohood 记录而无面，未编造。
- 许可：Divisions 因含 OSM 等来源，适用 **ODbL 1.0**（© Overture Maps Foundation，含 © OpenStreetMap contributors，详见 <https://docs.overturemaps.org/attribution/>）。

### 行政层级统计口径

- “六区四功能区”是业务展示单元，不是同级行政区划。计算“十个中心城区单元参考均价最高/最低”时，功能区与市辖区并列展示并明确说明，不做人口或面积加权都市圈统计。
- 郑州市域合计只在城市行情的“郑州市”参考指数中出现；没有把采集到的县市挂牌与中心城区样本混成一个官方均价。

## 3. 软件与版本

| 组件 | 版本/位置 | 许可/来源 |
|---|---|---|
| Python | 3.11（系统环境） | PSF |
| FastAPI / Uvicorn / orjson / pydantic | 项目 `requirements.txt` 安装 | MIT / BSD / Apache/MIT 等（按各项目许可） |
| Playwright | 1.48+，Chromium 1140 本地 | Apache-2.0 |
| Leaflet | 1.9.4，`data/web/vendor/leaflet/` | BSD-2-Clause |
| Chart.js | 4.4.7，`data/web/vendor/` | MIT |
| pyshp / shapely | 3.2.0 / 2.x | MIT / BSD-3-Clause |
| Temurin JRE | 21.0.13.1+2，`tools/jre/` | GPLv2 with Classpath Exception |
| GeoServer | 2.28.2，`tools/geoserver/` | GPL-2.0；官方 OSGeo 镜像下载 |

GeoServer 下载 URL：<https://download.osgeo.org/geoserver/2.28.2/geoserver-2.28.2-bin.zip>（123,841,044 字节，已校验 ZIP CRC）。JRE 下载 URL：Adoptium Temurin 21 JRE Windows x64 zip（49,108,427 字节）。

## 4. 房贷计算器政策口径来源（2027-01-01 整理）

地图页贷款计算器为**纯前端测算工具**，不抓取、不存储个人贷款信息，也不调用任何外部接口；默认利率与政策参数静态写在 `data/web/assets/loan.js` 与 `map.html` 的政策口径折叠区，用户可在界面手动调整。默认值按 2027-01-01 可取得的公开资料整理：

- **公积金贷款利率、额度、首付与期限**：郑州住房公积金管理中心[《住房公积金贷款须知》](https://zzgjj.zhengzhou.gov.cn/gjjd/10004655.jhtml)（2025-09-08）；[《关于下调个人住房公积金贷款利率的通知》](https://zzgjj.zhengzhou.gov.cn/zxindt/9291816.jhtml)（2025-05-08，首套 5 年以下/以上 2.1%/2.6%，二套 2.525%/3.075%）；[《关于进一步稳定房地产市场的通知》涉及住房公积金贷款政策的解读](https://zzgjj.zhengzhou.gov.cn/gjjd/10067939.jhtml)（2026-04-16）；[河南省人民政府门户网站报道](https://www.henan.gov.cn/2026/04-22/3344891.html)（2026-04-22，贷款到期年龄男 68 / 女 63、最长 30 年、多子女 156 万元等）。
- **LPR**：[央广网 2026-12-21 报道](https://finance.cnr.cn/ycbd/20261221/t20261221_527911145.shtml)（1 年期 LPR 3.0%、5 年期以上 LPR 3.5%，连续 19 个月不变）。
- **郑州商贷首付与市场利率**：[郑州晚报 2026-01-15](https://wap.zzwb.cn/news/371816.html)（首套、二套最低首付统一 15%，主流银行商贷利率进入“3.0% 时代”）；[克而瑞《2026 年上半年郑州房地产市场研究报告》](http://m.fangchan.com/data/13/2026-07-07/7480073998081265853.html)（2026-07-07，郑州首付统一 15%、公积金新房首套首付最低 20%、公积金首套利率 2.6%）。商贷 3.0% 为市场口径估算（5 年期以上 LPR − 50BP），**不是银行报价**。

**限制**：利率与楼市政策可能随时调整；计算器未计提前还款、LPR 重定价、公积金账户余额、家庭收入认定、评估价、征信与银行上浮；2026 年阶段性“结清后改善型按首次贷款”政策标注实施至 2026-12-31，是否延续以最新公告为准。结果仅供测算参考，实际额度、利率与期限以郑州住房公积金管理中心及贷款银行审批为准。

## 5. 来源页截图抓取（2027-01-01 补充）

地图页每个具体房源行需要真实来源页截图；原有 120 张房天下详情 PNG（`raw/screenshots/detail_fang_*.png`）已压缩为 WebP，并新增抓取 `scripts/capture_listing_shots.py`。抓取只访问公开移动端页面，不绕过验证码，遇连续人机验证即停止该来源。

| 来源 | 可访问页面（实测 2027-01-01） | 本次结果 | 限制 / 证据 |
|---|---|---|---|
| 房天下 | `m.fang.com/esf/zz/...`（二手房）、`m.fang.com/xf/zz/<id>.htm`（新房）可访问 | 387 张（二手房 324：原 120 + 新 204；新房 63/144） | 成功抓取 261 张后触发 `recaptcharl.fang.com` 访问验证（滑块/拼图），记录 7 次拦截并停止 |
| 安居客 | 新房 `m.anjuke.com/zz/loupan/<id>/` 初期可访问；二手房 `m.anjuke.com/zz/sale/<id>/` 首批探测后触发安全验证 | 2 张（新房：未来·天奕、中铁泰和府） | 其二手房 4 次尝试全部跳 `esfcommon-captcha-geetest`；新房 2 张后跳 `captchaxf-verify`；共 8 次拦截，未继续请求 |
| 贝壳 | 桌面 `zz.ke.com/ershoufang/...`、移动 `m.ke.com/...` 与新房页均 302 到 `hip.ke.com/captcha` | 0 张 | 人机验证（点击/点选），无有效登录态；记录 2 次拦截 |
| 链家 | 桌面/移动详情页均 302 到 `hip.lianjia.com/captcha` | 0 张 | 人机验证；记录 2 次拦截 |

- **结果**：真实来源截图共 **389 条**（120 旧 + 269 新），占 368,427 条房源的 **0.1056%**；WebP 合计约 14.26 MB（平均约 37.5 KB/张）。覆盖统计见 `data/web/listing_screenshots_coverage.json`，抓取清单见 `data/web/listing_screenshots.json`，拦截记录见 `work/logs/listing_screenshots_blocked.json`。
- **使用位置**：`/screenshots/compressed/<source>_<source_id>.webp`；`data/web/assets/listing_shots.js` 由 `scripts/build_listing_shots.py` 生成，被采集房源行首图显示“来源页截图”，第 2/3 张与未采集房源仍为本地“档案图”。截图只用于房源核验与个人研究；原网站图片、文字与版面的权利属于原权利人，公开分发或商用前需评估授权。
- **继续采集**：访问验证解除或具备登录态后，可运行 `python scripts/capture_listing_shots.py --sources fang,anjuke --esf-limit 200 --xf-limit 200 --workers 2`（自动跳过已采集、保留原清单），再运行 `python scripts/build_listing_shots.py` 与 `python scripts/summarize_listing_shots.py`。脚本未实现、也不应实现验证码绕过。

## 6. 地图界面与搜索（2027-01-01 补充）

- 地图页重设计仅调整前端展示与本地查询，不新增外部数据源，快照仍为 368,427 条。
- 搜索 `GET /api/search` 只读取本地 `data/zz_property.sqlite3`（`community_summary`、`listings`、`listing_points`、`listings_fts`）与 `data/geo/zz_street_aggregates.geojson`；不请求任何在线搜索、底图、地名或地理编码服务。
- 底图仍为按郑州市界裁剪的本地 OSM 矢量数据（ODbL 1.0，© OpenStreetMap contributors）。界面按需求移除 Leaflet 默认归属控件，但署名保留在左侧面板底部“© OpenStreetMap contributors / 数据说明”，并未去掉 OSM 署名。
- 图标为 `map.html` 内联 SVG sprite，不加载外部图标字体或 CDN；字体使用系统本地字体（Inter / Segoe UI / Noto Sans SC 等）。
- 核心 POI 图标与 5 类筛选直接使用既有 934 个 OSM POI（教育 478、地铁站 210、医院 70、公园 140、商场 36）；楼型图标按 `listings.building_type` 与 `listings.total_floors` 在本地推导（规则见 `docs/METHODOLOGY.md` §19），不改写源数据；右侧房源列表调用本地 `GET /api/listings` 的 `scope_type/scope_key` 筛选，不访问外部服务。页脚 `Made by Open GIS Contributors` 为作者署名，不是数据来源。

## 7. 2027-01-01 数据质量核查与最新性边界

- **未新增外部来源、未重新登录或抓取**：本轮核对了已归档的安居客二手房卡片/JSON-LD、新房列表与详情、房天下行情原始页、房天下小区档案及同小区有效记录；`work/login/state_*.json` 等登录态在采集收尾后已清理，本轮确认均不存在，未绕过验证码、未使用第三方代抓。
- **最新时间**：房源最新 `captured_at` 为 **2026-12-31T15:12:57+08:00**（安居客二手房）；贝壳/链家二手房最晚分别为 2026-12-30T23:19:44 / 2026-12-31T11:21:49；房天下二手房 2026-12-30T12:12:32；新房最晚 2026-12-31T13:47:24。行情原始页抓取于 **2026-12-30T12:10:16+08:00**，序列最新月份 2026-12；该月抓取时点在月末前，属于月内读数。**2027-01-01 是修复/重建日期，不是采集日期。**
- **价格修复的证据均来自归档页面**：安居客 12 条的量级判断依据源卡片可见文本/JSON-LD、标题（如“个人直售5万可议”）与同小区有效挂牌中位价；新房 6 条依据 `price_text`、列表/主详情价与链家同房源交叉核对；`ke:hytywabnzl` 的 460–560 万来自详情页“好房为你推荐”推荐区块，已改回本项目 450 万/套起。不确定的 13 条高价/面积户型冲突与 158 条低价异常没有改写原值，只标记排除出统计。
- **采集覆盖限制仍在**：房天下二手房是移动端默认排序快照（7,495 条，详情 7,276 条）；房天下新房为前 2 页 144 个、无详情；链家新房仅 30 个（登录过期）；安居客 6 个叶子查询触及 3,000 条上限；房天下 104/144 个新房列表原始页未归档（DB 仍保留 `price_text`）。这些限制不会因为本轮数据修复而消失，需重新登录/解除验证后另行采集。
- **行情序列**：参考均价 396 点（11 个口径 × 36 个月）与原始页逐项一致；成交量 289 行仅含源页面 `y2>0` 的月份，2026-12 所有口径均缺、郑东新区/航空港区全缺，并非解析失败。`district_summary.reference_mom_pct` 使用序列重算的带符号值；爬虫 manifest 的 `latest_mom_pct` 只保存幅度（HTML 用 CSS 类区分涨跌）。
- **GeoServer/静态导出**：GeoServer 8600 未启动，未重新执行 REST 发布或 WFS 在线校验；`data/geoserver/shapefiles` 与 `data/geoserver_data/data/zz` 本地副本由修复后库重新生成。地图/API 本地 8788、CSV、GeoJSON、bootstrap 已重新核验；详见 `work/ui_check/data_quality_audit.json` 与 `data/file_manifest.csv`。

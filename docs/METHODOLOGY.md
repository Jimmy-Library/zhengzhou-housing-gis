# 数据方法与限制说明

## 1. 目标与结论先行

本项目在 `D:\个人帐单\郑州房产地图` 中交付一份**可核对、可重启、可复现**的郑州房产数据快照与地理信息系统。它覆盖：

- 四个房产信息站点：贝壳找房、链家、安居客、房天下。2026-12-30/31 用户明确要求登录后采集；贝壳、链家、安居客在用户自行完成的登录态下做了**分页拆分采集**，房天下为移动端默认排序全量快照 + 新房列表前两页；
- **新房楼盘（`property_type=xinfang`）与二手房（`ershoufang`）区分**：四站新房列表共 863 个郑州楼盘（安居客 380 个含全部详情坐标；贝壳 309、链家 30、房天下 144 为列表/部分详情）。
- 小区、挂牌总价、单价、房型、面积、朝向、装修、楼层、标签、来源链接等索引字段；
- 原始网页 gzip 存档、真实浏览器截图、价格观察记录；
- 房天下公开的 2024-01 至 2026-12 月城市和区县参考均价序列；
- OpenStreetMap 行政边界、公共设施与**本地化矢量底图**，geoBoundaries 区县边界，以及 Overture Maps Divisions 的 14 个郑州单元面与同源比对结果；
- 本地交互式 Leaflet 地图（`map.html`，现为首页；现代 WebGIS 工作区布局，内置搜索定位、右侧房源列表/二次筛选、楼型与核心 POI 图标及贷款计算器）、行情图表（`trends.html`）、FastAPI JSON 接口，以及 GeoServer WFS/WMS 图层。前端只保留地图与行情两个页面（原 Web GIS 页面已下线）；截图不再设独立档案页，改为每条具体房源的 3 张图（来源页截图/本地档案图）。

> **2026-12-31 晚界面调整**：品牌改为“郑州房产地理信息系统”；原 H5 概览页（`index.html` / `index.js`）已移除，`/` 与旧 `/index.html` 均重定向到 `/map.html`，导航不再含“概览”。四页统一加载 `data/web/assets/business.css` 商务主题。本文中涉及 H5 索引、H5 卡片/详情或旧测试的段落为当时开发与验收的历史记录；当前房源筛选在地图侧栏，全部字段在地图的同位置房源弹窗中查看（Web GIS 页随后也已下线，见 §15）。验收记录：`work/ui_check/business_theme_check.json`（跳转、四页品牌/导航、响应式无溢出、地图与 GIS 分级、行情与截图数量）。

> **2027-01-01 房源明细与筛选升级**：截图档案页退出前端（`/gallery.html` 重定向到地图）；行情页、地图、Web GIS 的小字说明精简；地图/GIS 每条具体房源显示 3 张图（120 条房天下详情使用真实存档截图，其余为本地生成的房源概览/楼层户型/来源位置档案图）；新增“具体楼层”与“地铁口/商圈”筛选，移除关注人数筛选；新增 `listing_subway` 与 1 个索引（显式索引合计 30）。详见 §14。

> **2027-01-01 Web GIS 页面退出前端**：`gis.html`、`assets/gis.js`、`assets/gis.css` 与 `docs/previews/gis*.png` 已删除；`/gis.html` 302 → `/map.html`；导航只保留“地图 / 行情”。后端 `/api/geo/*`、`/api/geoserver`、`/api/map/communities` 与 `data/geo/`、GeoServer 图层保留。本文中涉及 Web GIS 页面、图层开关、元数据弹窗与 GIS 测试的段落均为历史记录。详见 §15。

> **2027-01-01 隐藏解释小字与贷款计算器**：地图页移除缩放模式说明条、弹窗解释性小字与标签括注；新增“贷款计算器”按钮与房源行“贷款计算”入口，支持公积金 / 商贷 / 组合贷、等额本息 / 等额本金、首套 / 二套、多子女额度上浮与二手房公积金期限限制；利率口径整理至 2027-01-01，可在界面修改。详见 §16。

> **2027-01-01 来源截图补充**：新增房天下/安居客移动页抓取与 WebP 压缩管线，真实来源截图由 120 条增至 **389 条**（房天下 387、安居客 2；新房 65、二手房 324），并更新 `listing_shots.js` 映射；贝壳、链家及安居客二手/新房部分页面触发人机验证，未绕过，详见 §17。

> **2027-01-01 地图界面重设计**：地图页改为“左侧搜索/筛选栏 + 右侧地图上方统计/图例/工具条 + 下方圆角地图画布”；移除页眉 EPSG/快照、Leaflet 归属行与“回到郑州市域”按钮；新增 `/api/search` 与左侧搜索框（小区/街道/商圈/区县/关键词）；重做底图配色、价格色带、区县/街道图注、弹窗、开关与 SVG 图标。详见 §18。

> **2027-01-01 第二轮：区县分层、楼型/POI 图标与右侧房源列表**：区县均价面改为 6 档价格配色，顶栏图例随层级切换，放大到街道/街区级默认关闭均价面；删除“不避让”开关，名称、楼型标签与 POI 图标统一避让；`/api/map/locations` 新增楼型分类字段，地图以“形状=楼型、颜色=单价”的小图标+价格标签呈现，并在街区级加入 5 类可分类开关的核心 POI 图标；`/api/listings` 新增 `scope_type/scope_key`，新增右侧房源列表（点击街道/区域/小区自动打开，支持范围与列表内二次筛选、分页、定位、贷款与截图灯箱）；页脚新增 `Made by Open GIS Contributors`。本节更新 §18 中的 5 段图例、仅圆点标记与避让开关描述，详见 §19。

> **2027-01-01 数据质量核查与修复**：新增安居客 12 条总价/单价量级纠正、新房 6 条价格字段纠正；建立统一有效价格口径（1,000–300,000 元/㎡，排除标记为 `suspect/low` 的记录）；拒绝房天下档案的 1905 占位年份并优先用同小区有效年份重推；房龄参考年改为 2027。详见 §20。原始采集仍为 2026-12-30 至 2026-12-31，房源最新抓取 2026-12-31 15:12:57；本轮没有新的站点抓取。

**口径与边界（2027-01-01 数据质量修复后重建；房源采集截至 2026-12-31 15:12:57；总量 368,427 条 = 二手房 367,564 + 新房 863）**

| 站点 | 本次采集范围 | 采集方式 | 边界 / 限制 |
|---|---|---|---|
| 贝壳找房 | 二手房 **120,969 条**（16 个区县市全量）+ 新房 **309 个**（列表 58 页去重 400 个，剔除开封/新乡/洛阳等外地 91 个） | `scripts/crawl_ke_auth.py`；`scripts/crawl_xinfang.py --stage list/detail --sites ke` | 二手房仅列表卡片；新房详情仅 26 个成功（其余 CAPTCHA 停止）；`robots.txt` 对通用爬虫为 `Disallow: /`，仅个人研究 |
| 链家 | 二手房 **102,114 条**（16 个区县市全量）+ 新房 **30 个**（列表登录态过期前已抓部分，详情 9 个） | `scripts/crawl_lianjia_auth.py`；`scripts/crawl_xinfang.py` | 新房列表在 `clogin` 跳转后停止；详情遇 CAPTCHA 停止；二手房列表卡片无建成年份（由小区档案/其他来源推断补齐） |
| 房天下 | 二手房 **7,495 条**列表 + 详情成功 **7,276 条**（7,271 含 WGS84 坐标）+ 新房 **144 个**（列表前两页） | `scripts/crawl_fang.py` + `scripts/crawl_fang_details.py`；`scripts/crawl_xinfang.py` | 列表约 120 页后重复平台期；新房第 2 页起多次触发 `check.3g.fang.com` 滑块验证，无新房详情/坐标 |
| 安居客 | 二手房 **136,986 条**（16 个区县市全部完成：金水 24,579 / 中原 15,655 / 二七 14,478 / 管城 13,211 / 新郑 11,973 / 郑东 11,940 / 惠济 8,694 / 荥阳 7,915 / 高新 6,910 / 中牟 6,314 / 航空港 5,421 / 经开 4,362 / 上街 4,227 / 新密 687 / 巩义 554 / 登封 64，另 2 条区县缺失）+ 新房 **380 个**（移动端 19 页全量 + 380 详情全部成功、380 坐标） | `scripts/crawl_anjuke_auth.py`（登录后，区县→房型→单价→面积自适应拆分）；`scripts/crawl_xinfang.py --sites anjuke` | 单查询硬上限 3000 条/50 页；组合筛选必须 `a-b-pN-up` 连字符 URL；**未抓二手房详情**（装修/建筑类型/关注/发布时间为空）；58 验证码/登录失效即停，不绕过 |

**“全量”在本项目中的含义**：截至 2026-12-30 采集时点，站点登录后搜索索引中能通过分页与筛选拆分稳定翻到的去重挂牌。它不等于官方全部库存、成交记录或历史下架房源，也不保证平台自身无重复、无遗漏。各来源数量以 `data/zz_summary.json` 与 `/api/summary` 为准；H5、CSV 与本文档均显式标注口径。

## 2. 采集口径

### 2.1 时间与范围

- 快照采集日期：2026-12-30 至 2026-12-31（Asia/Shanghai）；贝壳/链家登录后采集主要发生在 12-30 13:40–12-31 上午，房天下详情 12-30 13:38–21:20，安居客二手房 12-31 13:23–15:12，新房 12-31 13:31–13:47；最新房源抓取为 2026-12-31 15:12:57。2027-01-01 为数据质量修复与重建日期，不是新的采集日期。
- 数据范围：郑州市域（含下辖县市）；H5 与地图默认突出六个市辖区 + 四个功能区：金水区、二七区、中原区、管城回族区、惠济区、上街区、郑东新区、高新区、经开区、航空港区。
- 研究单元说明：郑东新区、高新区、经开区、航空港区属于功能区/规划区，不是民政部序列的市辖区；统计和制图时单独标注为“功能区”。上街区是远离主城的市辖区，解读均价时应避免把它与主城板块直接平均。

### 2.2 贝壳 / 链家（登录后分页全量采集）

- **登录**：用户通过 `work/login/login_helper.py` 在可见的专用浏览器窗口自行完成贝壳、链家登录；采集期间会话 Cookie 保存在本地 `work/login/state_ke.json`、`work/login/state_lianjia.json`，**采集收尾后已删除这些登录态文件与浏览器 profile**。采集脚本不读取系统其他浏览器的配置、密码或 Cookie，不尝试撞库、绕过验证码或伪造身份；重采时需重新登录生成新会话。
- **程序**：`scripts/crawl_ke_auth.py`、`scripts/crawl_lianjia_auth.py`。启动时先校验登录态（访问区县列表；未登录或跳转 `clogin` 时报 `LOGIN_EXPIRED` 并停止）。
- **翻页上限与拆分**：贝壳每个查询最多 100 页×30 条（约 3,000 条）；链家实测任意查询第 34 页起返回 0 条（每个查询最多 33 页×30 条 ≈ 990 条）。脚本先按区县探测“共找到 N 套”，超过单查询上限时依次按总价 `p1..p7` → 户型 `l1..l6` → 面积 `a1..a8` → 朝向 `f1..f5` → 楼层 `lc1..lc3` 逐级拆分，直至每个叶子查询不超过上限；每个叶子按页采到 `total_page` 或上限（贝壳 100 页 / 链家 33 页）。仍超过上限的叶子会在日志中告警并封顶，这是覆盖边界的已知来源。
- **原始页**：`raw/ke/listings_auth/<区县slug>/<筛选token>/pgNNNN.html.gz` 与 `raw/lianjia/listings_auth/...`；每个叶子的 count、页数、记录数保存在 `work/logs/manifest_ke_auth.json`、`work/logs/manifest_lianjia_auth.json`，支持断点续采（已存在的页直接复用并在 `crawl_log` 标注 `resumed`）。
- **频率与风控**：两站**顺序**采集（不同时跑）；1.6 s/页；每 450 页主动暂停 180 s；遇临时验证码跳转（`hip.ke.com/captcha`、`hip.lianjia.com/captcha`）自动冷却 900 s 后重试，最多 3 次并继续降速；只有登录态失效才停止并要求重新登录。14:02 曾因两站并发触发验证码，之后改为顺序、降速并加入暂停/冷却，恢复后完成剩余采集。
- **解析**：`scripts/crawl_lj.py` 的 `parse_card` 解析列表卡片：标题、来源 id、小区名/小区 id、区县、商圈、总价、单价、房型（室/厅）、面积、朝向、装修、楼层/总楼层、建筑类型、建成年份、关注人数、发布时长、标签等；跨站相同挂牌未合并，主键 `(source, source_id)`。列表卡片**不含坐标**，贝壳/链家的坐标来自后续同名小区匹配（见 2.3）。
- **结果**：贝壳二手房 **120,969 条**（16 个区县市全量）；链家二手房 **102,114 条**（16 个区县市全量完成，5,088 页，`ALL DONE unique_total=102114`）；四站新房合计 **863 个**郑州楼盘（安居客 380、贝壳 309、房天下 144、链家 30）；详见 §2.4.1 与 §9。各区县计数见 `data/zz_summary.json`。
- **合规说明**：两站 `robots.txt` 对通用爬虫为 `Disallow: /`。本次是在用户明确要求下、使用用户自行登录的会话、低频率顺序采集，仅用于个人本地研究；不对外分发原始页面与数据，不用于商业转售。若再次使用或公开部署，请自行评估平台条款、数据库权利与授权。

### 2.3 房天下

- 程序：`scripts/crawl_fang.py`。先访问移动端 `https://m.fang.com/esf/zz/` 保存第 1 页（GBK 编码），再调用页面自身的公开 `a=ajaxGetList` XHR 参数分页，每页请求 `pagesize=100`。
- 每次响应原样 gzip 保存到 `raw/fang/api/page_XXXXX.json.gz`，同时记录请求时间、状态码与参数说明到 `work/logs/manifest_fang.json`。
- 约第 120 页后，去重数量进入平台期（约 7,490 条），后续页面主要重复已见记录。最终入库 **7,495** 个唯一 `houseid`。没有把接口继续翻页能返回的重复页当作新增房源。
- 列表卡片的“未标注”区域并非猜测：部分推广/经纪人类卡片标题不显示行政区。只有存在房天下详情页证据或唯一同名小区匹配时才补充区域。
- **详情页**：`scripts/crawl_fang_details.py --limit 7495`（全量请求列表中的 7,495 条）；manifest 记录 `requested=7495, fetched=7276, parsed=7276, failed=219, elapsed_s=27734`（约 7 小时 42 分，2026-12-30 13:38–21:20）。219 个失败/失效页直接跳过并记录，未无限重试。每页保存原始 HTML 到 `raw/fang/details/`；解析总价、单价、房型、面积、楼层、朝向、装修、发布日期、地铁文本、地址、小区、商圈均价和地图标点；共 **7,276** 条详情入库，其中 **7,271** 条有 WGS84 坐标。
- 坐标：详情 HTML 中百度静态地图的 `markers=lng,lat` 为 BD-09。按标准公式 BD-09 → GCJ-02 → WGS-84 近似转换后，写入 `fang_details.wgs84_lng/lat` 与 `listing_points`。这是来源页面展示的小区/房源标点，不是测绘坐标，也没有做实地控制点校正。
- 小区质心匹配：对 `fang_details` 中的小区按 `(规范化小区名, 区县)` 取 WGS84 中位数。其他卡片（包括贝壳/链家/安居客）只要小区名规范化后唯一匹配且有区县，就赋予“小区质心”坐标；同时保留 `coord_precision` 和 `coord_origin`。这类点不表示具体楼栋。贝壳/链家列表卡片本身没有坐标，其点位全部来自同名小区匹配，因此不是“每套都有坐标”。
- H5 的“有坐标”标记只表示存在上述点坐标，不表示官方不动产测绘成果。

### 2.4 安居客（2026-12-31 登录后采集）

- 2026-12-31 13:17 用户在可见窗口完成安居客登录；采集期间登录态存 `work/login/state_anjuke.json`，**收尾后已删除该登录态与浏览器 profile**。此前 58 反爬曾要求验证码；登录后 `zhengzhou.anjuke.com/sale/` 正常返回 200（约 1.36 MB），无验证码。
- 桌面新房 `/loupan/` 仍被 58 反爬拦截（723 字节占位），新房改用移动端 `https://m.anjuke.com/zz/loupan/all/pN/`（19 页，每页 20 个，共 380 个）；详情页 `https://m.anjuke.com/zz/loupan/<id>/` 的 JSON-LD 提供 geo（BD-09）与开盘/开发商等字段。
- 二手房列表脚本 `scripts/crawl_anjuke_auth.py`（已登录 cookies + 桌面 UA）：
  - 实测任意查询（含单区县、单房型、单价×面积组合）硬上限 `total=3000`（50 页×60 条）；过滤页不返回 total，需从分页锚点取最大页码；
  - 组合筛选 URL 必须为 `/sale/<district>/a<area>-b<room>-p<page>-up<price>/` 连字符格式（如 `/sale/jinshui/a163-b169-p2-up3037/`）；错误顺序（如 `/sale/jinshui/b169/up3037/`、`/sale/jinshui/p2/up3037/`）会被静默忽略，返回未过滤页或第 1 页；
  - 自适应拆分维度：区县 → 房型 `b169..b174` → 单价 `up3037..up3043` → 面积 `a163..a170`；节点 total≥3000 或最大页码≥50 判为触顶继续拆分，否则按最大页码采完；
  - 二分页并发（2 workers），1.0 s/页 + 抖动，每 120 页暂停 20 s；遇 `callback.58.com/antibot/verifycode` 立即停止；原始页 `raw/anjuke/listings_auth/<district>/<leaf>/pNNN.html.gz`；manifest `work/logs/manifest_anjuke_auth.json` 支持断点续采。
- 最终完成：**16 个区县市全部完成，共 421 个叶子查询、4,009 页**（金水 59/749、二七 46/464、中原 46/509、郑东 32/356、管城 32/428、高新 19/188、新郑 26/345、荥阳 26/232、惠济 19/226、中牟 19/170、航空港 26/169、经开 6/76、上街 6/73、新密 1/12、巩义 1/10、登封 1/2）；合计 **136,986 条二手房**，manifest `state=done`、无 blocked。登录态过期后可重跑脚本续采。
- 卡片解析字段：标题、`/prop/view/S...`/`R...` ID、户型（室/厅/卫）、面积、朝向、楼层（如“高层(共26层)”）、总层数、建造年份、小区、区县/商圈/地址、总价、单价、标签。**未抓二手房详情页**，故装修/建筑类型/关注人数/发布时间为空（不臆造）。
- 早期首页样本（8 条 + 8 个小区价）已被新采集合并/保留为历史来源记录；`raw/screenshots/blocked_anjuke.png` 是未登录时的验证码证据。

### 2.4.1 新房楼盘（`scripts/crawl_xinfang.py`）

- 列表：贝壳 `zz.fang.ke.com/loupan/`（58 页×10，去重 400 个；含开封/新乡/洛阳等外地楼盘 91 个，构建时剔除）；链家 `zz.fang.lianjia.com/loupan/`（同结构，登录态过期前抓 30 个）；房天下 `zz.newhouse.fang.com/house/s/`（第 1 页；第 2 页 `/house/s/b92/` = 页码+90；b92 起多次触发滑块验证，最终 144 个）；安居客移动端（380 个）。
- 详情：贝壳项目页 `data-coord="lat,lng"` + `/xiangqing/` 信息页（开发商、产权、绿化率、容积率、物业费、车位、物业公司、售楼处、规划户数、交房等）；链家项目页同样有 `data-coord`，其 `/xiangqing/` 需额外登录（返回登录页），故链家详情借用同 slug 贝壳信息页补全；房天下/安居客详情用 JSON-LD（geo、offers、additionalProperty）；安居客移动端正文 SSR 很少，主要取 JSON-LD。
- 结果：863 个郑州楼盘；详情成功：安居客 380、贝壳 26、链家 9、房天下 0；其余列表字段仍可用。坐标：416 个本来源详情坐标 + 280 个同名楼盘匹配（`coord_matched`，推断）+ 167 个商圈/区县兜底。
- 坐标系：四站新房详情 geo 与房天下二手详情同为 **BD-09**（实测与 WGS84 小区坐标中位偏移 +0.01265° 经度 / +0.00475° 纬度）；构建时统一 BD-09→GCJ-02→WGS84，源坐标保留在 `extra.source_bd09_lon/lat`。

### 2.5 登录、授权与访问控制
### 2.5 登录、授权与访问控制

- 用户要求“登录后保存数据”，并在本机通过专用可见浏览器窗口自行登录贝壳、链家与安居客（2026-12-31 13:17）；`work/login/login_helper.py` 检测到登录成功后自动保存 state Cookie 文件并关闭窗口。
- 采集脚本仅在本地读取上述 state 文件；若会话过期（跳回 `clogin`）会停止并在日志提示重新登录。**全部采集结束后已删除 `work/login/state_*.json`、`profile_*` 及登录成功截图等敏感会话文件**；如需重新采集，请重新登录生成新 state。
- 除用户主动登录的三个站点外，未尝试读取其他浏览器配置、Cookie、密码管理器或登录数据；未尝试撞库、绕过验证码或伪造身份。安居客登录后若再遇 58 验证码仍立即停止，不绕过。
- 原始网页与截图仅用于本地核对；再次分发、商业使用或公开部署前，须自行重新评估各平台条款、数据库权利与授权。

## 3. 清洗与索引

1. 每个来源先写入独立的 SQLite（`work/db/{ke,lianjia,fang,anjuke}.sqlite3` 与新房 `work/db/xinfang.sqlite3`），避免并发写锁和口径污染；旧库在构建前自动 `ALTER TABLE` 补齐 `property_type/house_age`。
2. `scripts/build_dataset.py` 合并四个来源为 `data/zz_property.sqlite3`，主键 `(source, source_id)`；每条记录保留 `captured_at`、`url`、`raw_path`、`list_page`。
3. 统一字段：总价（万元）、单价（元/㎡）、房型（室/厅）、卧室数、面积（㎡）、朝向、楼层、总楼层、装修、建筑类型、建成年份/交房年份、**房龄**、关注人数、发布时长文本、标签、**房源类型**。缺失保持 NULL，不用 0 或猜测填补（新房房龄按定义恒为 0）。
4. 小区聚合：按 `(区县, 规范化小区名)` 聚合。`规范化小区名` 只做大小写、空格、中文/英文括号、间隔号等轻量归一化，不删除“一期/二期/东区/西区”等关键分支。聚合产生 `community_summary`，含挂牌条数、来源数、单价均值/中位数、总价均值/中位数、面积范围、常见房型/标签/朝向、可用的质心坐标。
5. SQLite 建立 `listings_fts` FTS5 trigram 索引（若 SQLite 支持），供 3 个字符以上的中文关键词快速查询；短关键词回退到参数化 LIKE。API 的搜索条件全部参数化。
6. 价格观察：每条列表记录生成一条 `asking_list_card` 观察；房天下详情页另生成 `asking` 观察。只有**一个采集日**，所以这些是同一日的不同来源/页面观察，不构成多日时间序列；不得伪造成价格历史。
7. 价格质量校验（2027-01-01 修订）：
   - 明确错误先修正：安居客 12 条源卡片总价/单价整体放大（按同小区有效挂牌中位价逐个选择 ÷100 / ÷1,000 / ÷10,000）；新房 5 条仅总价被写入单价字段（总价移至 `total_price_wan`、单价置空）；`ke:hytywabnzl` 被详情页推荐区块覆盖为 460 万，按列表/主详情/链家同房源修正为 450 万。原值写入 `extra_json.price_raw_*`，修正说明写入 `price_correction*`，`price_quality='corrected'`。
   - 无法可靠修正的高价/面积户型冲突（13 条）标记 `price_quality='suspect'`，单价低于 1,000 元/㎡ 的二手房（158 条）标记 `low`；原值不删除，但均价/中位数/最小最大单价只统计 1,000–300,000 元/㎡ 且未标记 `suspect/low` 的记录。记录数/地图 `count` 仍包含全部房源。
   - 社区汇总的总价均值/中位数同样排除 `suspect/low`，总价区间 5–50,000 万元；面积 5–2,000 ㎡仅用于面积统计。聚合规则集中在 `scripts/data_quality.py:price_valid_sql()`；构建、街道/位置聚合、API 与审计共用。
   - 建筑年代：低于 1950 的源值视为无效，不再进入有效年份或同小区推断；房天下小区档案的 1905 占位值被拒绝后，仍可用同小区其他有效记录重推；1 条 1915 年源卡片由同小区有效记录重推为 2016 年并保留原值。

## 4. 价格行情序列

- 程序：`scripts/crawl_fang_market.py`。
- 城市页 `https://m.fang.com/fangjia/zz/` 和十个中心城区页面内嵌 `pageConfig.esfCityDealChartData3` / `areaChartData3`，保存 2024-01 至 2026-12 共 36 个月的 `y1` 参考价格序列；`y2` 是该页面公开的月度成交量/套数序列，仅在其大于 0 且页面给出时保存。
- 最新月均值与涨跌方向由页面文本抽取；爬虫 manifest 只保留幅度（源页面用 CSS 类区分涨跌），**带符号环比统一由序列相邻两月重算**并入库于 `district_summary.reference_mom_pct`，展示/API 采用该带符号值。本快照 10 个中心城区全部与序列重算一致。
- 口径：房天下“参考均价/挂牌价指数”，不是郑州市住房保障和房地产管理局的成交备案价，也不是国家统计局 70 城价格指数。
- 入库 `price_trends`：城市 36 个价格点 + 10 个中心城区单元各 36 个价格点 = 396 个月度参考价；成交量仅保存源页面 `y2>0` 的月份，共 289 行（2026-12 在所有口径均缺失；郑东新区、航空港区全缺；郑州市止于 2025-08）。参考价 2026-12 抓取于 2026-12-30，是月末前月内读数，不是终值。原始页面保存在 `raw/fang/market/`。

## 5. 开源地理数据

- **OpenStreetMap**：通过 Nominatim（边界）和 Overpass API（公共设施）取得郑州市及区县边界与 POI；OSM 数据版权归 OpenStreetMap contributors，许可 ODbL 1.0。另一次性从 Overpass API 按郑州 bbox 下载底图素材（道路、轨道、水系、绿地、用地、地名），随后按 OSM 郑州市界（relation/3283765）对全部点/线/面做裁剪，只将郑州市域内部分写入 `data/geo/zz_osm_local_*.geojson`（8 个文件、40,409 个要素、10.81 MB / 10.31 MiB，WGS84，简化容差道路 4–8 m / 面 5–8 m）与离线数据包（10.81 MB / 10.31 MiB，10,811,613 B）。bbox 原始下载缓存已在构建后删除；项目内不保存其他地区的底图要素。公开瓦片服务器 `tile.openstreetmap.org` 因使用政策拦截本应用，已停用 OSM 在线瓦片；两幅地图运行时固定渲染本地矢量底图，不再请求任何在线底图或 OSM 瓦片/API，保留 “© OpenStreetMap contributors” 署名。
- **geoBoundaries**：下载 gbOpen CHN ADM2 与 ADM3，筛选郑州相关单元。本快照实际交付的是 CHN ADM3 的 12 个正式区县市；其 API 元数据 `boundaryLicense` 为 **ODbL 1.0**（源为 Lee Beryman/OSM），需保留“© OpenStreetMap contributors”署名。ADM2 在郑州范围内为 7 个旧称/聚合单元（其中 `Zhengzhoushi` 仅中心城区聚合，不是全市域），未纳入交付层；原始下载仍保留在 `work/geodata/raw/geoboundaries/`。
- **Overture Maps Divisions**：最终已取得 release `2026-12-16.0` 的 `division_area` 几何并交付 `data/geo/zz_overture_admin.geojson`（14 个郑州单元面：郑州市、6 个市辖区、5 个县级市、中牟县、郑州航空港经济综合实验区），全部为 WGS84、仅含郑州范围，字段包含 GERS `overture_division_id`、subtype/admin_level、parent、wikidata、population、area 等。首次远程扫描因在过滤前对超大 geometry 列做 GeoJSON 序列化而超时；最终改为单次下载包含郑州 14 行的 `part-00007`（596.2 MB）到本地，用 DuckDB `MATERIALIZED CTE` 先过滤出 14 行、再序列化几何，约 2 分钟完成。**与 OSM 同名 14 面逐一 `shapely.equals=True`、面积与顶点数一致**，说明 Overture 的郑州界线与 OSM 同源；其价值主要是 release/GERS/层级元数据与独立管道校验，不是独立于 OSM 的权威边界。Divisions 主题因整合 OSM 等来源，适用 **ODbL 1.0**（© Overture Maps Foundation 与 contributors）。郑东新区/高新区/经开区在 Overture 中也只有 macrohood 记录而无面，未编造。
- **功能和边界**：郑东新区、高新区、经开区在 OSM 中只有 `place=suburb` 节点而无行政边界关系；这些功能区可能没有面几何。合并层 `zz_districts.geojson` 仅包含有正式边界来源的单元（六个市辖区 + 有 OSM 边界关系的航空港区），缺失者不补造，详见元数据。
- **POI 清洗**：保留有名称的地铁站/轨道站、医院、学校、公园绿地、商场，统一字段 `name, poi_class, osm_id, source`，过滤无名称或以草坪/林地为主的重复面要素，去重。

## 5.1 地图位置模型：全部房源、楼栋级位置与同位置列表（2026-12-31 新增）

**目标**：所有入库房源都上图；同一小区按楼栋展示；同一位置的多套房源以列表展示。

**数据事实（重要，决定能做到什么程度）**

- 三个平台的**列表卡片都不含坐标**；房天下详情页地图标点是小区级；贝壳/链家详情页与小区页只有“楼栋总数”，**没有单套房的楼栋号**。
- 房天下移动端小区页（`https://m.fang.com/xiaoqu/zz/<id>.html`）与楼栋点接口（`https://m.fang.com/ditu/getloudongpoints/zz/<id>`）提供**真实楼栋坐标与栋号**（如“1号楼…28号楼”，部分小区返回 0 坐标/缺失）。`scripts/crawl_fang_xiaoqu.py` 从已有房天下详情页提取 2,492 个小区 ID；**实际成功抓取 1,979 个**（其中 782 个小区有楼栋坐标、共 11,953 栋），随后房天下返回滑块验证页（`check.3g.fang.com/check.html`），脚本立即停止、**未绕过**；剩余约 513 个小区未抓。结果存 `work/db/geo_communities.sqlite3`（`community_geo` + `building_geo`）。
- 贝壳/链家小区页（`xiaoqu/<community_id>/`）的 `resblockPosition` 提供**小区坐标**（没有楼栋坐标），并含楼栋总数/房屋总数/地址。`scripts/crawl_community_xiaoqu.py` 在列表采集结束后按小区房源量顺序抓取（先抓 ≥5 套的小区，约覆盖 95% 房源），由 `work/logs/run_community_after_listings.py` 排队自动执行。
- OSM 郑州建筑数据仅作核查（32,797 栋，其中带门牌号仅 59 栋），不足以做楼栋归属，未使用。

**位置分配（`scripts/build_dataset.py: build_points`）**

1. **楼栋**：小区有房天下真实楼栋坐标时，优先按标题中的“N号楼 / 五号楼”匹配；否则按房源总层数（权重 3）、建成年份（2）、建筑类型（1）与楼栋属性匹配，在同分楼栋间按当前分配数均衡；无可用属性则均衡分配。`match_method=title / attrs / roundrobin`，`coord_precision=building_inferred_*`。**楼栋坐标是真实的，“哪套房在哪栋”是推断**，不是官方楼栋号，不能当作门牌/产权依据。
1b. **近似楼栋位**：小区没有真实楼栋坐标、但小区页给出楼栋总数（`building_count`）时，在小区中心周围按网格生成 `min(building_count, 120)` 个**示意**楼栋位（`location_key=b:<小区键>:v<seq>`、`coord_precision=building_approx_slot`、`match_method=synthetic`、`building_name=楼栋位 N（近似）`）；有标题栋号则优先对应，否则均衡分配。弹窗明确标注“楼栋位近似：按小区楼栋总数在小区中心周围均匀布点（非实测楼栋坐标、非官方栋号）”。这是为了在缺少楼栋坐标时仍能按楼栋分组展示，**不是实测楼栋位置**。
2. **小区**：贝壳/链家小区页坐标（按 `community_id` 直接匹配）、房天下小区页坐标、或房天下详情标点聚合（同名 + 区县）。
3. **商圈兜底**：无法定位小区的，使用同区县/商圈的已知小区/楼栋坐标中位数（`business_area_centroid`）。
4. **区县兜底**：仍无商圈时用同区县已知点中位数或市中心（`district_centroid`）；**保证每一套房源都有位置**。

同一位置的多套房源共享 `location_key`：`b:<小区键>:<楼栋序号>`（楼栋）、`c:<小区键>` / `c:gaz:<区县>|<名称>`（小区）、`a:<区县>|<商圈>`（商圈兜底）、`d:<区县>`（区县兜底）。`listing_points` 每条房源一行（新增 `location_key, geo_level, building_name, building_seq, match_method`）；`zz_map_locations.geojson` 为位置聚合（`count`、均价、位置精度、楼栋名）；`zz_property_points.geojson` 仍导出全部房源逐条点位（约 74 MB）供开放数据使用。

**展示**

- `map.html`：`/api/map/locations` 渲染位置圆点（半径随该位置房源数增长、颜色按均价）；点开弹窗即该位置房源列表（`/api/map/location-listings`，每页 30，可“加载更多”）；来源/区县/户型/单价筛选同时作用于位置聚合与列表；HUD 显示当前筛选下**全部房源套数**与位置数；`?focus=source:id` 先解析位置再定位并打开列表。
- `gis.html`：房产图层改为 `zz_map_locations.geojson`（圆点大小=位置房源数、颜色=均价）；弹窗列表同上；图层副标题与顶部计数显示“覆盖 N 套房源”；图例保留均价分级并注明圆点大小含义。
- 位置精度在弹窗中明示：楼栋（标题栋号/属性推断/均衡分配）、小区（小区页/详情标点聚合）、商圈兜底、区县兜底；楼栋弹窗固定提示“非官方楼栋号/门牌”。

**测试**：`work/geodata/webgis_check/test_locations.py`（API 总房源=入库数、位置计数求和=入库数、地图标记数=位置数、楼栋弹窗列表与“推断/非官方”说明、大位置“加载更多”、来源筛选 HUD 与 API 一致、GIS 同位置列表）；结果见 `test_result_locations.json`。

**限制**：楼栋归属是数据驱动的推断；房天下小区页无有效楼栋坐标的小区会使用**近似楼栋位**（`building_approx_slot`，示意布点）或小区点；房天下小区页仅抓取 1,979/2,492 个后触发滑块验证停止；贝壳/链家小区在小区页抓取完成前先落商圈/区县兜底，抓取完成后自动重建提升覆盖率。

## 5.2 新房楼盘位置、筛选与“全部字段”展示（2026-12-31 新增）

**位置**
- 新房楼盘不使用二手房小区/楼栋模型：`build_points` 对新房优先读取 `extra._lon/_lat`（已转 WGS84），生成 `location_key=xf:<source>:<source_id>`、`geo_level=project`、`match_method=project_point`、`coord_precision=project_detail_coord|project_peer_coord`，一个楼盘一个点；不参与“近似楼栋位/楼栋均衡分配”。
- 无坐标的新房不匹配到同名二手房小区/楼栋，直接按 `business_area` → `district` 质心兜底（`geo_level=business_area|district`），弹窗会显示“商圈/板块质心（兜底）”或“区县质心（兜底）”。
- 地图位置聚合层新增 `n_xinfang / n_ershoufang` 构成计数；`/api/map/locations` 的 `property_type=xinfang` 只返回含新房的点及其计数。

**统一筛选**
- `scripts/serve.py` 的 `_apply_common_filters` 为 `/api/listings`、`/api/map/locations`、`/api/map/location-listings` 提供同一套条件：`property_type, source, district, layout, rooms, orientation, decoration, building_type, floor_level, build_year_min/max, house_age_min/max, total_floors_min/max, area_min/max, unit_price_min/max, total_price_min/max, follow_min, status`。
- `rooms` 对二手房按 `bedrooms` 或 `layout LIKE '%N室%'`，对新房户型区间（如“2室/3室”）能按含 N 室匹配；`status` 用 `json_extract(extra_json,'$.status')`，仅新房有值。
- H5 与地图前端共享同一组控件语义（建筑年代/房龄/面积用区间下拉，总层数/单价/总价用最小–最大输入，朝向/装修/建筑类型/楼层位置/关注人数/新房状态用下拉；装修与建筑类型选项由 `/api/filters` 动态填充）。
- 已处理异步请求乱序：H5 `loadListings` 与地图 `loadPoints` 带递增序号，过期响应直接丢弃；快速切换/重置不会出现 HUD 与卡片不一致。

**全字段可见**
- `GET /api/listings`、`GET /api/map/location-listings` 返回 `l.*` 全部列（`tags/extra` 解析）+ 位置字段 + 房天下详情字段；`extra` 中原样包含新房扩展字段与坐标来源。
- `app.js` 的 `ZZ.allFieldsHTML(it)` 将基础字段与 `extra_json` 展平为“标签 + 原始键名 + 值”的表格；H5 详情弹窗默认展开 `<details open>`；地图与 GIS 的每个同位置房源行带“查看全部字段（N 项）”`<details>`。字段中文名映射见 `FIELD_LABELS`。
- 新房卡片/行显示“新房 · 在售/待售/售罄”徽标、参考均价（元/㎡）与总价下限；二手房显示总价（万）与单价；详情中明确新房“一行=一个楼盘，非单套挂牌”。

**验证**
- `work/geodata/webgis_check/test_filters_types.py`：四站新房存在性、`/api/filters`、17 组筛选及 API/地图一致性、新房 `house_age=0`、地图楼盘级点位、H5 卡片徽标/筛选/详情全字段（≥20 项）、地图楼盘弹窗全字段、启动文件。

## 6. H5 与 GIS 架构

- `data/web/`：纯静态 HTML/CSS/JS，无前端构建依赖。Leaflet 1.9.4 与 Chart.js 4.4.7 已本地化到 `data/web/vendor/`，不依赖 CDN。
- `scripts/serve.py`：FastAPI + Uvicorn，绑定 `127.0.0.1:8788`；提供静态页面、参数化搜索 API、地图点 API、行情 API 和 CSV/SQLite 下载。
- `bootstrap.js`：内嵌约 1,200 条分层样本 + 汇总/行情，用于直接双击 HTML 时的离线浏览；样本含 `property_type/build_year/house_age/orientation/floor_desc/total_floors/extra` 等字段，支持离线同口径筛选；**只有启动本地服务后才会查询全量 368,427 条记录（2026-12-31 15:22 重建）**。
- 底图：两幅地图固定使用**仅含郑州市界内要素的本地 OSM 矢量底图**——Leaflet 直接渲染 `data/geo/zz_osm_local_*.geojson`（道路、轨道、水系、绿地、用地、地名，共 40,409 个要素、10.81 MB / 10.31 MiB），由本站 `/api/geo/*.geojson` 提供，运行时零 OSM 在线请求、可完全离线。底图素材通过 Overpass 一次性按 bbox 下载到 `work/geodata/raw/osm/basemap/`，`work/geodata/scripts/build_osm_basemap.py` 在生成时对所有点/线/面按郑州市界裁剪后输出；**原始 bbox 缓存（含其他地区要素）构建完成后已删除**，只留郑州市域内的裁剪结果。8 个 GeoJSON 另打包为 `data/web/assets/osm_basemap.js`（`bundle_osm_basemap.py`，10.81 MB / 10.31 MiB，10,811,613 B），仅在 `file://` 或 `/api/geo` 不可达时按需加载；HTTP 正常时不加载。底图固定为本地 OSM 矢量底图，不提供在线底图切换；本地底图图层加载失败时仅提示检查本地服务或数据文件。OSM 志愿瓦片因 tile usage policy 已停用。直接双击（file://）打开时，本地 OSM 底图经数据包渲染、无任何网络请求。
- GeoServer 2.28.2（Temurin JRE 21）：位于 `tools/`，数据目录 `data/geoserver_data/`，绑定 `127.0.0.1:8600`。`scripts/configure_geoserver.py` 将数据写为 Shapefile 并 zip 发布到工作区 `zz`，提供 `zz_districts`、`zz_overture_admin`、`zz_listings`、`zz_communities`、`zz_pois` 的 WFS/WMS。

## 7. 质量与复核

- 所有行情和地图 UI 数字均应能回到 `data/zz_property.sqlite3` 与 `data/geo/`；原始 HTML 让每条记录可回查。
- `python scripts/build_dataset.py` 后检查 SQLite `integrity_check`；`data/zz_summary.json` 记录各来源数量/捕获时间/访问口径。
- `scripts/make_manifest.py` 生成 `data/file_manifest.csv`，记录原始存档、导出文件、脚本、文档的字节数和 SHA-256。
- 已知限制清单：
  1. **“全量”是分页口径**：贝壳/链家受单查询页数上限约束，靠价格/户型/面积/朝向/楼层拆分覆盖；平台自身可能对细分结果去重或封顶，仍可能存在少量遗漏或重复；各叶子计数与页数记录在 `work/logs/manifest_*_auth.json` 可复核。
  2. 贝壳/链家只采集列表卡片，**没有逐条详情页**（梯户比、产权年限、详细地址等缺失），也没有每套房的楼栋号。全部房源均已上图，但位置精度分层：楼栋级来自房天下小区页真实楼栋坐标 + **推断的楼栋归属**（标题栋号或总层数/年代/类型匹配，非官方楼栋号）；小区级来自小区页/详情标点聚合；其余按商圈/区县质心兜底。不能用这些位置做门牌、楼栋或产权判断。
  3. 房天下默认排序只到接口重复平台期；其他排序/筛选可能露出不同库存，本次未做。详情 7,495 页中 219 页失败/失效已跳过，共 7,276 条详情；只有这些详情有独立字段与源地图标点，其他匹配点是小区质心。
  4. 没有官方成交价、产权、抵押、学区确认或房龄核验；页面价格可能是经纪人挂牌、推广、重复信息或录入错误。本轮已修正有明确证据的 18 条、标记 13 条高价/面积户型冲突与 158 条低价异常；其余价格仍应视作来源挂牌口径，不能替代评估或成交价。
  5. 跨站相同实体未合并交易；`community_summary` 可同名不同分期精度不够，只是信息检索辅助。
  6. 只有单日快照，无法计算单套挂牌真实调价历史；36 个月曲线是房天下参考指数，不是官方成交价指数。2026-12 抓取于 2026-12-30、为月内读数；成交量序列只在源页面有非零值时入库（2026-12 全缺）。
  7. 底图为 2026-12-30 的本地 OSM 矢量快照，2026-12-31 晚按郑州市界裁剪后为 40,409 个要素（10.81 MB），只含郑州市域内部分；不含建筑轮廓与门牌，OSM 后续编辑需重新下载/打包才会更新。两幅地图固定使用本地 OSM 矢量底图，不提供在线底图切换。
  8. 安居客二手房已完成 16 个区县市 136,986 条（421 个叶子查询、4,009 页），但未抓二手房详情（装修/建筑类型/关注/发布时间为空）；登录态过期或再遇验证码需用户重新登录后续采。
  9. 新房详情覆盖不均：安居客 380/380、贝壳 26/309、链家 9/30、房天下 0/144；其余楼盘坐标为同名匹配（280）或商圈/区县兜底（167）。链家新房列表仅 30 个（登录过期），房天下新房 144 个（滑块验证）。新房价格是参考均价/起价，不是单套挂牌。
  10. 链家/房天下二手房建成年份为推断补齐（房天下小区有效档案 36,713 条 + 同小区其他来源 100,602 条），非来源卡片原生字段；`extra_json.build_year_source` 可逐条核对。房天下档案的 1905 占位年份被拒绝；2,256 条受影响记录中 2,239 条由有效同小区年份重推、17 条未知；1 条源卡片 1915 年重推为 2016 年并保留原值。
  11. 价格质量标记：`corrected` 18、`suspect` 13、`low` 158。`suspect/low` 只被排除出均价/中位数/价格区间统计（171 条，占 0.046%），仍在明细、列表、CSV 与 source link 中保留；标记含义见 DATA_DICTIONARY。没有做无依据的大规模改价；修正规则与逐条原始值见 `work/ui_check/data_quality_audit.json` 与 `extra_json.price_raw_*`。
  12. 新房坐标原为 BD-09，已统一转 WGS84；按同名楼盘匹配的坐标（`project_peer_coord`）是推断，可能与实际售楼处/地块位置有偏差。
  13. 小区坐标库持续采集中（贝壳小区已完成 2,634 个；链家小区尚未抓）；后续重跑 build_dataset.py 会改变楼栋/小区位置数量与坐标精度。

## 8. 合规与再次使用

- 本快照保存用户登录后可见的房源摘要、原始页面（用于核对）与少量截图；**登录态 Cookie、storage state 与浏览器 profile 已在采集收尾后删除**；不包含联系方式、身份证件、账号密码、验证码或私密会话。
- 房产平台页面的著作权、数据库权利和房源图片权利属于原权利人。再次分发、商业使用或公开部署前，应重新评估平台条款、取得必要授权并删除不再需要的数据。
- 不建议也不能将本项目用于电话营销、骚扰、自动化联系经纪人、绕过风控或虚假房源发布。
- 本项目是研究与信息检索工具，不构成评估、投资或法律意见。

## 9. 2026-12-31 最终快照交付清单（历史：15:22 重建；当前数据见 §20）

> 本节保留 2026-12-31 交付时的原始数字。2027-01-01 数据质量修复后，建筑年代/房龄、价格聚合口径、静态导出与 GeoServer 图层已更新；当前数字以 §20 与 `work/ui_check/data_quality_audit.json` 为准。

- **总量**：368,427 条 = 二手房 367,564 + 新房楼盘 863；四站新房均存在（安居客 380、贝壳 309、房天下 144、链家 30）。
- **安居客**：137,366 条（二手房 136,986 + 新房 380）；16 个区县市全部完成，421 个叶子查询、4,009 页；没有抓二手房详情。`work/logs/manifest_anjuke_auth.json` 记录每个叶子的页数/记录数（state=done，无 blocked）；登录过期后可续采。
- **地图**：全部 368,427 条记录 100% 上图；53,789 个位置 = 楼栋 52,458（真实坐标 37,237 + 近似楼栋位 255,545）、小区 435（8,349 条）、商圈 183（48,665 条）、区县 17（17,935 条）、新房楼盘 696（696 条）。`test_locations.py` 验证位置计数求和 = 入库数。
- **建筑年代/房龄**：二手房 364,625 条有 `build_year`（99.20%）；房天下小区档案补齐 38,969、同小区其他来源推断 98,362；`house_age=2026−build_year`。新房 `build_year` 392 条（交房/开盘年份），`house_age=0`。
- **启动文件**：`启动地图.bat`、`启动地图.ps1`、`停止地图.bat`、`停止地图.ps1` 位于项目根目录；双击 bat 即启动 `serve.py`（8788）并打开 `map.html`；首次运行缺库时自动构建。
- **页面**：H5 新增“更多筛选”面板（房源类型、建筑年代、房龄、朝向、装修、建筑类型、楼层位置、总层数、面积、单价、总价、关注人数、新房销售状态、重置）；卡片新增新房/二手房徽标与新房价格口径；详情弹窗含要点 + 全部字段表；地图同步筛选、楼栋/小区/商圈/区县/新房楼盘五类位置、每行“查看全部字段”；GIS 同位置弹窗同样展示全部字段（`gis.html` 引入 `app.js` 以复用 `ZZ.allFieldsHTML`）。
- **测试**：`work/geodata/webgis_check/run_final_tests.py` 顺序运行 7 套（含新增 `test_filters_types.py`），结果写 `test_result_*.json` 与 `final_tests.log`；本轮最终结果见 `test_result_locations.json`、`test_result_filters_types.json` 及前 5 套结果文件。
- **文档**：`README.md`、`docs/METHODOLOGY.md`（§2.4/2.4.1/2.5/§3/§5.2/§7/§9）、`docs/SOURCES_AND_ACCESS.md`、`docs/DATA_DICTIONARY.md`、`work/geodata/README.md` 已同步；预览图（`docs/previews/`）在最终快照上重拍。
- **未完成/受限项**：链家新房列表仅 30 个（登录过期）、房天下新房 144 个（滑块验证）、贝壳新房详情 26 个（CAPTCHA）；安居客二手房已 16 区县市全量完成（无详情）；链家小区坐标尚未抓（贝壳小区 2,634 个已完成）。这些均在界面、README 与 manifest 中如实标注，未以样本冒充全量。

## 10. 2026-12-31 晚：OSM 底图全部地理名称与 POI 名称显示

> 注：本节中的名称数量、绘制数量与测试数字是 **底图按郑州市界裁剪之前** 的历史记录；2026-12-31 晚裁剪后的现行数量见 §12。

**需求**：用户要求“Openstreet 底图的各个地理名称，POI 位置和名称也都要显示”。

**此前状态**：本地 OSM 矢量底图只把 `places` 中的 town/suburb/neighbourhood/quarter/village 做成 DOM 标签，且阈值分别为 z≥9.5 / 10.6 / 11.75 / 13.4；city、hamlet 与“郑州市”被跳过；道路、水系、公园、轨道、用地的 `name` 完全没有显示；map 页 POI 图层默认关闭、POI 名称只在悬停时显示（GIS 的 POI 名称同样仅悬停）。

**实现**（`data/web/assets/osm_labels.js`，map.js / gis.js 共用）：

- 输入：本地底图 8 层（places、roads_major、roads_minor、water、waterway、green、rail、landuse）与 `zz_osm_poi.geojson`（934 个有名称 POI）。
- 名称清单（两幅地图运行时可从 `window.ZZ_OSM_LABELS.stats()` 复核）：
  - 地名 4,474：city 19、town 166、suburb 125、quarter 22、neighbourhood 31、village 2,339、hamlet 1,772（含“郑州市”与周边城市；不再排除）；
  - 主干道 2,965 处标注：8,847 个命名路段 / 1,000 个路名，按 `name + 0.03° 网格` 去重取中点；无 name 时可用 ref；
  - 小类道路 716 处标注：898 个命名路段 / 613 个路名，按 `name + 0.02°` 网格；在 z≥11.6 小类道路懒加载后加入画布；
  - 水系/河道 219（water 57 + waterway 162，按名称+0.02/0.03° 去重）、公园绿地 196、轨道 361（1,816 个命名路段 / 72 个线名按 0.05° 去重）、用地 1,545（1,566 个命名面 / 1,532 个名称按 0.02° 去重）；
  - POI 934：education 478、subway_station 210、hospital 70、park 140、shopping_mall 36。
  - 合计本地底图名称 9,760 个 + POI 名称 934 个。
- 渲染：单个 Canvas（位于自定义 pane；map zIndex=440，GIS zIndex=475，高于房源圆点/POI 点位，`pointer-events:none`）；在 `moveend/zoomend/resize` 与开关变化时用 `requestAnimationFrame` 重绘；用 `map.containerPointToLayerPoint([0,0])` 对齐视口；白色描边 + 分类颜色/字号/字重；城市/街镇字号最大。
- 避让：按优先级（city 110 > town 104 > suburb 98 > 地铁 96 > 医院 94 > 商场 92 > quarter 92 > neighbourhood 90 > 水系 88 > POI 公园 86 > POI 教育 84 > 公园 82 > 主干道 78 > 村庄 62 > 轨道 54 > 用地 46 > 小类道路 40 > 小地名 36）依次放置；与已放置文本框相交则跳过，默认保留最多可读名称；关闭避让时按同样顺序绘制全部候选。
- 开关：
  - map：`#l-osm-names`（OSM 全部地名，默认 checked）、`#l-osm-names-all`（不避让，默认 unchecked）、`#l-poi`（OSM 公共设施与名称，**改为默认 checked**；init 时主动 `loadPois()`）；
  - GIS：`#lyr-osm-names`、`#lyr-osm-all` 新增；`#lyr-poi` 与 5 个 POI 分类同时控制 marker 与画布名称（`applyPoiVisibility` → `setPoi`）；resetDefaults 恢复默认；
  - 底图固定为本地 OSM 矢量图层（无在线底图切换）；`file://` 模式本地名称来自 `osm_basemap.js` 数据包，仍可显示（POI 需 HTTP 服务）。
- 实测（2026-12-31，368,427 条快照）：
  - map 默认 z11：避让模式绘制 1,174 个（POI 88，城市 13、街镇 75、片区 50、村庄 327、小地名 100、水 74、主干道 411 等）；“不避让”绘制 7,412 个（POI 934）；
  - GIS 默认城市视图 z≈10：避让模式 673 个（POI 17；城市 17、街镇 138、片区 24、村庄 111、小地名 37、水 72、主干道 241 等）；“不避让”绘制 10,693 个（POI 934）；GIS 中心城区视图 z≈11.75 避让模式 1,001 个（POI 167、小类道路名 8、用地 12）。
  - `test_local_zoom.py` 重写后通过；`test_gis.py`、`test_local_file_mode.py` 改用画布 stats 检查；POI 开关/分类/点击逻辑保持通过。
- **限制/折中**：默认避让会隐藏与更高优先级名称重叠的标签（城市全景下主要是学校等低优先级 POI 与小地名），因此 `drawnPoi` 远小于 934；勾选“不避让”可同屏强制显示全部 934 个 POI 名称与全部本地名称（会重叠，截图可见）；放大到街区级后避让可容纳的名称显著增多。用户要求“都要显示”通过“全部进入画布 + 默认最大可读 + 一键不避让全量”满足。

### 10.1 OSM 名称图层筛选（2026-12-31 追加）

- 需求：“OSM 地名可以筛选图层显示”。
- `osm_labels.js` 为每个名称增加 `group`：`place-major`（城市/街镇/片区 310）、`place-detail`（社区/街区 53）、`place-village`（村庄/小地名 4,111）、`road-major`（2,965）、`road-minor`（716，懒加载后计入）、`water`（219）、`green`（196）、`rail`（361）、`landuse`（1,545）、`poi`（934）；新增 `setGroups(groups)` / `getGroups()`；绘制时跳过被关闭的组，`stats()` 增加 `groupTotals / groupEnabled / groupDrawn`。
- UI：`map.html` 与 `gis.html` 的“OSM 全部地名 / 不避让”下方均新增默认展开的 `<details class="osm-layer-filter">`，“OSM 名称图层筛选（N/10 类）”+ 10 个 `data-osm-group` 复选框 + “全选/清空”按钮 + 实时摘要（全部显示 / n/10 类 / 全部隐藏）。`map.js`/`gis.js` 的 `updateLocalLabelVisibility()` 读取复选框 → `setGroups()`；POI 位置圆点仍由 `#l-poi`/`#lyr-poi` 与分类开关控制，图层筛选仅控制名称。GIS `resetDefaults` 会恢复 10 类全选。
- 验证（`test_local_zoom.py`）：10 类计数；GIS 关闭村庄/主干道/水系 → `groupEnabled` 为 false、`drawnByKind` 无 village/hamlet/road_major/water、drawn 673→285、摘要 `7/10 类`；“清空”→ drawn 0 / 摘要“全部隐藏”；“全选”恢复；仅 POI+水系 → 只绘制 poi 与 water；再勾选“不避让”→ `drawnPoi=934` 且 water 仍绘制；map 关闭村庄/主干道 → 摘要 `8/10 类`、对应名称消失，重新勾选恢复“全部显示”。
- 实测：仅 POI+水系+不避让：GIS drawn=1,152（POI 934 + water 218）、map drawn=1,086（POI 934 + water 152）；关闭村庄/主干道/水系：GIS 285（POI 22）、map 411（POI 88）。

## 11. 按缩放级别换层：区县均价 → 街道均价 → 街区/小区房源点（2026-12-31 晚）

需求：“市区级别只显示地区的平均价格，不要显示小点；区级和街区级显示街道的平均价格；只有放大到街道和小区分辨率时才显示具体房源的点，避免太乱、加载太慢、卡顿。”

### 11.1 规则

| 缩放级别（`map.html` 与 `gis.html` 一致） | 显示 | 隐藏/不请求 |
|---|---|---|
| `z < 11.2`（初始地图 `z=10.25` / Web GIS 约 `z=9.75–10.2`） | 区县均价面（`map.html` 可切换行情参考/挂牌样本；`gis.html` 参考均价填色）+ 区县名称/均价标签；OSM 底图道路/水系等矢量保留 | 街道/板块气泡、房源位置点、小区质心、POI、OSM 名称画布全部不显示；不请求街区聚合或位置点接口 |
| `11.2 ≤ z < 15` | 389 个有名称街道/板块的均价气泡（颜色=均价、大小=记录数）和自动避让的价格标签；点开显示区县、均价、区间、二手房/新房构成及“放大到街区级查看具体房源”按钮（排除“未标注板块”，避免把未知位置当街道） | 房源位置点、小区质心、POI 圆点仍不加载/不显示；不请求 `/api/map/locations` |
| `z ≥ 15` | 按当前视野 bbox 外扩 2% 懒加载房源位置点（`/api/map/locations?limit=16000&bbox=...`）；点开同位置全部房源列表（每页 30 条，可加载更多）。POI 圆点/名称、小区质心按各自开关恢复 | 街道均价气泡与标签隐藏；区县均价面仅作极淡背景；`map.html` 的区县面可按开关隐藏 |

阈值是业务可读性选择，不是行政边界：11.2 级相当于“能分辨区县/板块的范围”，15 级相当于“约 2–3 公里宽街区、可分辨小区/楼栋位置”。网关阈值并不改变原始数据的坐标或精度。

### 11.2 实现

- **轻量街道聚合**：`scripts/build_zoom_aggregates.py` 生成 `data/geo/zz_street_aggregates.geojson`（389 条）与 `zz_street_centroids.json`。`GET /api/map/streets` 共享完整 H5 筛选参数，只对 `listings` 表 GROUP BY（不 JOIN 36.8 万条位置的几何），再合并预计算板块质心，跳过 17 个无名称“未标注板块”分组；结果按筛选组合缓存 180 秒。首次调用 4–35 秒受磁盘缓存影响，之后重复约 0.03–0.7 秒；带来源/类型筛选约 0.6–1 秒。对比：原先全量 `/api/map/locations` 每次 9–15 秒、返回 33 MB / 5.4 万个位置。
- **地图页**：`map.js` 把首页重置/定位改为 `refreshPriceView()`：先取街道聚合→按 `zoomMode()` 渲染；`#l-streets` 为新增街道均价开关。`#l-listings` 仅在 z≥15 且勾选时才加载位置点；`#l-communities`、`#l-poi` 开关保留，但受缩放自动显隐。`#zoom-mode-strip`、HUD `#hud-unit`、`#hud-scope` 明确标注当前级别、显示对象和位置/板块数量。地图移动（`moveend`）在 z≥15 只按新 bbox 取位置，拖动不会反复取全量。
- **Web GIS**：`gis.js` 启动时不再下载 `zz_map_locations.geojson`（35 MB），改为读取 0.2 MB 的 `zz_street_aggregates.geojson` 和 `/api/summary`、`/api/districts` 轻量元数据；`store.street` 承载街道气泡/标签，`store.prop` 仅在 z≥15 按视野懒加载位置点。`POLY.districts` 由固定绿填充改为依区县参考均价填色（图例标明“市域只显示区县均价”），`districtPopup` 展示参考均价/挂牌样本均价/入库记录数。市域级同时绘制 16 个区县/功能区名称+均价标签（7 个有边界面、3 个功能区虚线文字、6 个郊县），带碰撞避让；街道/街区层级只显示街道/板块气泡与标签。`lyr-poi` 与分类开关仍保存，但 z<15 时不绘制任何 POI 组与 POI 名称，z≥15 恢复。
- **POI 与名称**：这是对上一节“POI 名称全部显示”的缩放层补充：POI 数据仍是 934 个，开关仍勾选，但为避免市域/街道均价级出现小圆点与文字拥挤，POI 圆点/名称与整张 OSM 名称画布（地名/道路/水系/公园/轨道/用地）在 z<15 自动隐藏，放大到 15 级及以上才按“OSM 全部地名”“不避让”“OSM 名称图层筛选”与 POI 开关恢复显示。底图道路、水系、绿地等矢量继续显示，不受影响。
- **街区级弹窗与视野重载（2026-12-31 修复）**：在 z≥15 打开同位置房源点弹窗时，Leaflet 的自动平移会触发 `moveend`，原逻辑立即按新视野重载并 `clearLayers()`，导致弹窗约 0.6 秒后关闭；异步列表变长后也未重新测量，可能把标题顶出屏幕。两页现在都在弹窗打开期间暂缓视野重载，关闭弹窗后再补载；列表写入后调用 `_updateLayout()` 与 `_adjustPan()` 重新测量/平移，不调用会重绘初始占位内容的 `popup.update()`。实测 30→60 条“加载更多”保持打开，关闭后按新视野补载（GIS 4,020→4,021 个位置；map 3,502→3,303 个位置）。

### 11.3 验证

- 桌面 1440×1000：`map.html` 初始 z=10.25，HUD 展示 `368,427`、`市域 · 区县均价`；网络请求仅 `/api/map/streets`（无 `/api/map/locations`）；DOM 中街道/房源/POI 圆点为 0，OSM 名称画布隐藏，显示 10 个中心城区单元的均价标签（7 个有边界面 + 3 个功能区虚线标注）。`setZoom(12.25)` 后显示 389 个有名称街道/板块的均价气泡与自动避让标签，未新增任何位置点请求。`setView([34.758,113.67],15)` 才发起 `/api/map/locations?bbox=...`，实测返回约 2,300 个位置、约 1.8 万条房源；缩小回 z=10.25 后位置层清空、恢复 10 个区县/功能区标签。无 JS 报错。
- 同法检验 `gis.html`：初始仅请求 `zz_street_aggregates.geojson`，显示 16 个区县/功能区（含 6 个郊县）名称+均价标签，OSM 名称画布隐藏；z=11.75 时 `streetOn=true`、`propOn=false`、POI 组全部隐藏、区县文字隐藏、图例显示街道均价；z=15 时位置点数约 2,300–3,000（随视野）且 30 条列表弹窗正常、POI 五类恢复、OSM 名称恢复；回到 z=10.2 后街道/位置层/POI 全部移除。无 JS 报错。
- 街区级弹窗回归：`map.html?focus=anjuke:A7627453380` 打开 30 条后 1.5 秒仍保持，加载更多至 60 条仍保持，标题完整可见；`gis.html` 点击最近房源点弹窗，自动平移后保持 30/60 条、重测高度 489 px、标题 y≈103 px；关闭后两页均按新视野补载位置点。裁剪后完整回归另见 §12 与 `work/geodata/README.md` §8。
- 实际瓦片/底图请求仍为 0 次在线 OSM 请求。该改动不影响数据库、CSV、GeoServer 的几何与属性内容。

## 12. 本地 OSM 底图仅保存郑州市界内数据（2026-12-31 晚）

**需求**：“openstreet 底图只保存郑州地区范围切片就行了，不要其他地区的。”

此前做法：Overpass 用矩形 bbox（112.66–114.26E、34.20–35.03N）下载，面图层只与 bbox 相交，线/点图层未裁剪，因此本地 GeoJSON 与 `osm_basemap.js` 里保存了部分新乡、焦作、开封等周边地区的道路、水系、地名。地图运行时有”郑州市域外遮罩“，视觉上不显示，但数据实际仍在本地缓存中。

本次修正：

1. `work/geodata/scripts/build_osm_basemap.py` 在构建时读取 `data/geo/zz_osm_admin.geojson` 中 `name=郑州市` 的 OSM relation/3283765 边界（admin_level=5，WGS84）作为唯一裁剪面。
2. 所有图层统一裁剪：
   - 点（places）：仅保留 `CITY.covers(Point)` 的地名点；
   - 线（道路主/次、铁路、水系线）：`LineString.intersection(CITY)`，保留市界内的 LineString/MultiLineString 片段；
   - 面（水域、绿地、用地）：`Polygon.intersection(CITY)`，只保留市界内的 Polygon/MultiPolygon 并简化；
   - 坐标取整后再次与 `CITY` 求交，避免舍入导致越界。
3. 重建结果：8 层合计 **40,409 个要素、10.81 MB（10.31 MiB）GeoJSON、10.81 MB（10.31 MiB，10,811,613 B）`osm_basemap.js`**（此前 58,620 个、15.4 MB 数据包）。各层要素数：
   - places 2,135（city 14、town 88、suburb 115、quarter 13、neighbourhood 10、village 997、hamlet 898）
   - rail 4,146；waterway 426；water 907；green 1,886；landuse 2,805；roads_major 16,007；roads_minor 12,097
4. 名称画布现行数量（`ZZ_OSM_LABELS.stats()`）：本地名称 **6,282** 个（城市/街镇/片区 217、社区/街区 23、村庄/小地名 1,895、主干道名 2,199、水系/河道 143、公园绿地 175、轨道线名 323、用地名称 1,307）；小类道路加载后另有 **589** 个道路名，本地名称合计 **6,871** 个；POI 名称仍为 934 个，全部 POI 本就在中心城区范围内，未受裁剪影响。
5. **其他地区底图要素不再保存**：`work/geodata/raw/osm/basemap/` 的 10 个 bbox 原始 Overpass JSON 缓存（约 8.8 MB gzip）已在构建完成后删除；只留一个 `README.txt` 说明。项目内不再保留其他地区的底图原始或派生要素。为保持可复现性，`build_osm_basemap.py` 保留了裁剪逻辑和元数据；如需重新生成，需先重新下载对应 Overpass 源数据。
6. `data/geo/zz_osm_local_basemap_metadata.json` 新增 `clip_boundary`、`raw_cache_removed=true`、`raw_cache_policy` 等字段，并更新说明与大小；`data/web/assets/osm_basemap.js` 从裁剪后的 GeoJSON 重新打包，加载 URL 增加 `?v=20261231clip1` 防缓存。
7. 校验：8 层 40,409 个要素全部可解析、几何有效；在 1e-6° 容差下全部被郑州市界覆盖（外扩 0.11 km 的缓冲区内 0 个遗漏；少数边界要素有 ≤7e-8 deg² 的浮点舍入差，属于数值噪声，不是保留了其他地区数据）；places 全部严格在市界内。不生成新的市外独立 feature。
8. 地图行为不变：`map.html` / `gis.html` 仍按缩放级别显示（市域均价 → 街道均价 → 15 级后房源点），OSM 名称与 POI 圆点在市域/街道均价级仍自动隐藏；市域遮罩继续保留。未来若重跑底图构建，仍会按此裁剪规则执行。回归中顺带修复了街区级房源弹窗自动平移触发视野重载而被关闭的问题（见 §11.2）；最终页面资源版本为 `v=20261231z14`。完整验收记录：`work/geodata/webgis_check/osm_clip_final_check.json`（40,409 个要素逐层越界/有效几何检查、两页缩放层级、无外部请求、弹窗 30→60 条、移动端无溢出、无 JS 报错）。

## 13. 2027-01-01：底图固定为本地 OSM、删除侧栏小字、补齐筛选索引

**需求**：“删除左边栏：按缩放自动换层……小字；所有房产尽可能都要建立筛选索引；底图不需要可以设置，只有 OSM 本地矢量就行了。”

1. **侧栏小字**：删除 `map.html` 左侧栏底部 `.layer-note` 整段说明（标题为“按缩放自动换层，避免卡顿”的那段）；筛选控件、图层开关、OSM 名称筛选与按钮保留。缩放规则本身未变。
2. **底图简化**：地图页删除“底图”下拉（本地/Esri/高德/无底图），Web GIS 删除底图切换按钮（OSM 本地/Esri/高德/浅色/深色）。`map.js` / `gis.js` 删除在线瓦片地址、`TILE_PROVIDERS`/`TILE_FALLBACK`、瓦片监听与自动回退逻辑，固定使用本地 OSM 矢量图层；本地加载失败只在提示条中要求检查本地服务/数据文件，不再请求或切换到任何外部底图。页面文案和 `map-provider` 固定为本地 OSM 署名；`?v=` 资源版本升至 `20261231z15`。
3. **筛选索引**：`scripts/common.py` 新增 `FILTER_INDEX_STATEMENTS` / `ensure_filter_indexes()`：
   - `listings` 25 个显式索引：原有来源、区县、房源类型、单价、面积、建成年份、房龄 7 个；新增总价、关注人数、总楼层、卧室数、户型、朝向、装修、建筑类型、楼层位置、板块、小区名、采集时间、新房状态表达式索引 13 个；新增 `(property_type,district_name,unit_price_yuan_sqm)`、`(property_type,source,unit_price_yuan_sqm)`、`(property_type,unit_price_yuan_sqm)`、`(source,district_name)`、`(district_name,business_area)` 5 个组合索引。
   - `listing_points` 4 个索引：`(location_key,source,source_id)`、`(lon,lat)`、`district_name`、`community_key`。
   - 合计 29 个显式索引（另有 SQLite 自动主键索引与 FTS5 trigram 表）。`scripts/ensure_filter_indexes.py` 幂等升级现有库并 `ANALYZE`；`build_dataset.py` 新建库时调用相同函数并在末尾 `ANALYZE`。数据库 953.7→1120.9 MiB，仍包含全部 368,427 条房源与位置。（下一轮新增 `listing_subway` 后显式索引为 30 个、数据库 1,170 MiB，见 §14。）
   - 本机查询计划验证：总价范围、关注人数、总楼层、状态、同位置列表、bbox 均从 `SCAN` 变为 `SEARCH ... USING INDEX/COVERING INDEX`。实测总价 475.7→7.5 ms、关注 529.2→<1 ms、总楼层 446.3→6.5 ms、状态 933.6→<1 ms、地图组合聚合 3462.7→740.3 ms、同位置列表 197.1→8.0 ms、bbox 118.1→14.5 ms。朝向/装修/建筑类型/户型等 `LIKE '%…%'` 仍无法使用 B-tree 前导通配符；`rooms` 的 `bedrooms = ? OR layout LIKE '%N室%'` 仍为扫描（已为两列建索引），关键词检索继续走 FTS5 trigram。
4. **验收**：`work/ui_check/filter_local_check.json` 记录索引清单/大小、代表性 `EXPLAIN QUERY PLAN` 与耗时、API 计数、侧栏及底图 UI 断言、无外部请求与无 JS 报错。本轮不再修改数据内容、CSV、GeoJSON 或 GeoServer 图层。

## 14. 2027-01-01：房源截图、楼层/区域筛选与截图档案下线

**需求**：“……等小字都删除；截图档案不需要在前端显示，地图界面具体房源都加上3张截图；有具体楼层数据的房源和总楼高的房源都要加上；筛选字段不需要关注人数；区域筛选在区县下再加入地铁口和商圈分类。”

1. **小字删除**：行情页删除页头说明、4 处图表注释、明细表说明与页脚免责声明；地图图例只保留“元/㎡”；Web GIS 删除面板副标题、3 处 group-note、OSM 筛选提示与底图说明；地图侧栏说明、底图切换、OSM 提示已在上一轮删除。保留指标名、图表副标题与单位、图例、数据来源/许可清单和地图署名。
2. **截图档案退出前端**：删除 `gallery.html`、`assets/gallery.js`、`data/web/screenshot_index.js`，导航与页脚移除“截图档案”，`/gallery.html` 302 → `/map.html`；`docs/previews/gallery.png` 删除。`raw/screenshots/` 的 127 张真实截图、`data/web/screenshots.json`、`/api/screenshots`、`/screenshots/*` 保留作数据核验，不再有独立画廊页面。
3. **每条房源 3 张图**：`app.js` 新增 `listingShots()` / `listingShotsHTML()` 与本地灯箱；`map.js` / `gis.js` 在每个 `.loc-item` 内插入“房源截图（3 张）”缩略图行。`data/web/assets/listing_shots.js` 将 120 条房天下详情截图映射到 `fang:<source_id>`：命中时显示“来源页截图 + 档案图 2/3 + 档案图 3/3”；其余 368,307 条统一显示 3 张本地 SVG 档案图（房源概览 / 楼层与户型 / 来源与位置）。档案图由真实字段生成，带“档案图”标签，不冒充来源网站截图；所有图片均本地生成/本地文件（SVG data URI 或 `/screenshots/`），无外部图片请求。**局限：现有数据仅 120 条房天下详情有真实来源页截图，其余房源无法在不重新登录采集/授权的情况下补成真实来源截图。**
4. **具体楼层与总楼高**：
   - `listings.floor_desc` 中明确为 `N层` 的记录共 **3,509 条**（32 个楼层值 1–34，全部来自链家），`total_floors` 非空 **355,888 条**；“高层(共N层)”等带总楼高的描述均已解析到 `total_floors`。
   - `/api/listings`、`/api/map/locations`、`/api/map/streets`、`/api/map/location-listings`、`/api/map/communities` 和新版筛选共享 `floor_exact`（SQL：`floor_desc = '17层' COLLATE NOCASE`，走 `idx_listings_floor_desc`）与 `total_floors_min/max`；`/api/filters` 新增 `floor_numbers`。
   - 侧栏新增“具体楼层”下拉（32 个值），原“总层数”改为“总楼高下限/上限”；“关注人数”下拉与前端参数删除（API `follow_min` 保留兼容，索引保留）。
5. **区域筛选扩展**：
   - `m-district` 变为三组：区县（16，去重别名）、地铁口（1 km 内，195 个有房源的站名）、商圈（332）。选择值编码为 `d:区县` / `m:站名` / `b:商圈`，`currentFilterParams()` 解码为 `district` / `subway_station` / `business_area`。
- `scripts/build_subway_mapping.py`：取 `zz_osm_poi.geojson` 中 204 个地铁站名（210 个节点），对全部 368,427 个位置做 1 km 直线距离（等距圆柱近似）匹配，同站多名去重取最近，写入 `listing_subway`（数据质量修复后 374,382 条关系，225,738 条房源在 1 km 内；楼栋归属重排使关系数较原 374,442 少 60，覆盖房源数不变）。OSM POI 无独立出入口坐标，“地铁口”即站点 1 km 服务范围近似。`build_dataset.py` 在 `build_map_locations` 后自动调用。
   - API：新增 `business_area`、`subway_station` 参数；`/api/map/locations`、`/api/map/location-listings` 对地铁筛选改为从 `listing_subway` 驱动（站点索引→位置主键→房源主键）而非相关 EXISTS；`/api/map/streets` 加 `listing_subway` JOIN；`/api/map/communities` 用 `IN (子查询)` 计算受影响小区。`/api/filters` 新增 `business_areas`、`subway_stations`、`floor_numbers`。
   - `/api/filters` 的数值范围由 17 次 MIN/MAX 扫描改为 3 次单行聚合（全部/二手房/新房）：冷启动约 9.3→3.1 秒，缓存约 26 ms。地铁口位置聚合冷启动约 5.6→0.18 秒（热缓存 0.03 秒），商圈小区过滤约 65 ms。
6. **索引与数据**：`listing_subway` 主键 + `idx_subway_station`，显式索引合计 **30**（`listings` 25、`listing_points` 4、`listing_subway` 1）；数据库现有 **1,170 MiB（约 1.23 GB）**，`quick_check=ok`，368,427 条房源/位置不变，CSV/GeoJSON/GeoServer 图层未改。
7. **验收**：`work/ui_check/listing_upgrade_check.json`。地图与 GIS 每个 30 行位置弹窗均有 30 个截图区、90 张图（每行 3 张）；抽检房天下 `fang:1006740751` 的首图为 `/screenshots/detail_fang_1006740751.png`，其余为 SVG 档案图；灯箱可打开/关闭。地图区域组为区县 16 / 地铁口 195 / 商圈 332；应用“商圈·花园路”计数 5,739、1 个街道气泡；“地铁口·白庙”计数 7,464、36 个街道气泡；具体楼层 17 层计数 33；均无 JS 报错、无外部请求。

## 15. 2027-01-01：Web GIS 页面退出前端，仅保留地图与行情

**需求**：“webgis按钮界面也不需要前端显示；前端只保留地图和行情这两个界面就行了。”

1. **页面与资源**：删除 `data/web/gis.html`、`data/web/assets/gis.js`、`data/web/assets/gis.css`，以及 `docs/previews/` 下 5 张 GIS 预览图（`gis.png`、`gis_street.png`、`gis_mobile.png`、`gis_osm_names_center.png`、`gis_locations_popup.png`）。前端现有页面仅 `map.html` 与 `trends.html`；导航只保留“地图 / 行情”，行情页脚只保留“打开地图 / 数据方法”。
2. **旧地址与缓存**：`serve.py` 新增 `GET /gis.html` → 302 `/map.html`（`/` 302、`/index.html` 301、`/gallery.html` 302 保持）；地图与行情页静态资源版本升级为 `?v=20270101c`。`start_map.ps1` 启动输出只提示地图与行情地址。`/assets/gis.js`、`/assets/gis.css` 返回 404。
3. **保留的后端与数据**：本次只移除前端页面。`/api/geo/{name}`、`/api/geoserver`、`/api/summary`、`/api/districts`、`/api/map/communities`、`/api/map/locations`、`/api/map/streets` 与全部 `data/geo/` 图层、GeoServer shapefile 保留；地图页仍使用本地 OSM 底图、行政边界和街道聚合，外部调用不受影响。`business.css` 中仅 GIS 使用的覆盖规则保留为无匹配元素的选择器，不影响地图样式。
4. **文档与预览**：README、本文件、`docs/DATA_DICTIONARY.md` 更新当前入口与文件说明；旧章节中 Web GIS 相关的图层、元数据弹窗和测试描述均标注为历史记录；README 删除 3 处 GIS 预览引用（`gis.png`、`gis_locations_popup.png`、`gis_osm_names_center.png`），当时保留 7 张现有预览图并全部重拍，页眉导航已无“Web GIS”（后续新增 `loan_calculator.png`，见 §16）。
5. **验收**：`work/ui_check/gis_removed_check.json`。地图与行情导航均为 `["地图", "行情"]`；两页无 `gis.html` / `Web GIS` 引用与 GIS 资源请求；`/gis.html` 302 → `/map.html`，`/assets/gis.js`、`/assets/gis.css` 404；地图页区域筛选与 30 行位置弹窗（90 张图）仍正常，行情页 3 图 10 行正常；无 JS 报错、无外部请求。`data/file_manifest.csv` 已重建，已删除的 8 个文件不在清单。

## 16. 2027-01-01：隐藏解释性小字、新增贷款计算器

**需求**：“街道气泡/房源圆点越大=样本越多等这样解释的小字都隐藏；地图界面加入一个贷款计算器按钮；参考目前公积金和市场贷款方式和利率，可以选中具体房源根据价格设置计算器计算。”

1. **解释性小字隐藏**：
   - 删除 `map.html` 侧栏的 `#zoom-mode-strip`（原显示“市域 / 街道 / 街区”及缩放说明），并移除 `map.js` 的 `updateZoomModeNote()`；当前缩放模式仍由 HUD 的 `市域 · 区县均价` / `区级/街道 · N 个街道/板块` / `街区/小区 · N 个位置` 数据标签体现。
   - 街道气泡弹窗删除“当前缩放级别只显示街道/板块平均价格；房源位置点将在放大到街区/小区级后加载”提示；房源位置弹窗删除 `precisionLabel()` 生成的坐标精度说明（楼栋近似、楼盘坐标来源等），只保留单价区间、房源构成等数据；小区质心弹窗删除“同名小区匹配质心 · 经纬度”说明。楼盘单一价格由“14,200–14,200 元/㎡”改为“14,200 元/㎡”。
   - 图层开关去掉括注（“（区级视图）”“（仅街区/小区级加载）”“（街区级显示）”“（可能重叠）”等），按钮“回到郑州市域（区县均价）”改为“回到郑州市域”；移除区域、具体楼层下拉与来源链接的 `title` 悬停解释。保留数据标签、图例及单位、来源/许可署名、加载与错误提示、运行状态和操作按钮。
   - 坐标精度、匹配方式等数据未删除：仍在 `listings` / `listing_points` 字段、API 与“查看全部字段”原始记录中，README 与数据字典也有口径说明。
2. **入口与选中房源**：
   - 新增 `data/web/assets/loan.js`、`data/web/assets/loan.css`；`map.html` 加载 `loan.css`（位于商务主题之后）与 `loan.js`（`app.js` 之后、`map.js` 之前），静态资源版本升为 `?v=20270101d`。
   - 地图 HUD 新增 `#loan-open`“贷款计算器”按钮；`map.js` 的 `listingRowHTML()` 在房源行 `.li-flags` 中插入 `button.li-loan[data-loan-key]`，并通过 `window.ZZ_LOAN.register(it)` 登记已加载的房源（弹窗翻页或更换位置后继续累积到当前会话）。`loan.js` 对 `#loan-open` 与 `.li-loan` 做事件委托打开 `#loan-modal`。
   - 弹窗“选择房源”下拉框列出已登记房源（显示类型、总价、小区、区县），也可选“手动输入总价”；从房源行打开时自动选中该房源并写入挂牌总价 `total_price_wan`。新房 `total_price_wan` 为空时，用 `unit_price_yuan_sqm × area_sqm / 10000` 估算并明确标注“估算”；房源详情中的户型、面积、区域等一并显示。
3. **计算方式与界面**：
   - 贷款方式：公积金贷款 / 商业贷款 / 组合贷款；公积金套数认定：首套/首次使用、二套/二次使用；多子女家庭（公积金最高额度上浮 20%）；首付比例；期限 1–30 年；还款方式：等额本息 / 等额本金；公积金与商贷年利率可手动修改，也可“恢复当前利率”。低于最低首付比例（公积金 20%，商贷/组合 15%）时自动按最低值计算并提示。
   - 组合贷拆分：贷款需求 = 总价 × (1 − 首付比例)；公积金部分 = min(贷款需求, 公积金上限, 总价 × 80%)；商贷部分 = 贷款需求 − 公积金部分；纯公积金 = min(贷款需求, 上限, 总价 × 80%)，不足部分使首付提高并提示可改用组合贷；纯商贷 = 贷款需求。多子女上限 = 对应首套/二套上限 × 1.2。
   - 公积金期限：最长 30 年；选中二手房（`property_type=ershoufang` 且有 `house_age`）且使用公积金 / 组合贷时，按 `min(30, 50 − 房龄)` 自动限制期限并提示；纯商贷不套用此限制。借款人年龄（到期年龄上限男 68 / 女 63）与家庭收入（月还款额 ≤ 家庭收入 60%）未作为输入项，写入弹窗政策口径供核对。
   - 公式：等额本息 `月供 = P·r·(1+r)^n / ((1+r)^n − 1)`；等额本金 `首月 = P/n + P·r`，每月本金固定 `P/n`，利息按剩余本金计；`r = 年利率 / 12 / 100`，`n = 期限 × 12`；组合贷为各部分之和，末月本金取剩余本金以保证归零。结果展示首付、贷款总额、月供（等额本金显示首月 / 末月）、总利息、还款总额、分项明细及按年还款计划（当年还款 / 本金 / 利息、年末本金）。`window.ZZ_LOAN._compute()` 暴露纯计算函数供验收。
4. **默认政策与利率（整理日期 2027-01-01，界面可修改）**：
   - 公积金利率（2025-05-08 起）：首套 5 年以下（含）**2.10%**、5 年以上 **2.60%**；二套 5 年以下（含）**2.525%**、5 年以上 **3.075%**。
   - 公积金额度、首付与条件：首套/首次使用最高 **130 万元**、二套/二次使用最高 **100 万元**；多子女家庭对应额度上浮 20%（156 / 120 万元）；新建商品住房、二手房公积金贷款比例不超过房产总价 80%；贷款期限最长 30 年，二手房贷款年限 + 房屋建成年限 ≤ 50 年；月还款额不超过家庭收入 60%；需连续、正常缴存 6 个月（含）以上；拟购住房区县已有 2 套及以上或上笔公积金贷款未结清不能办理。多子女家庭购买第二套改善性住房、结清上一笔公积金贷款后，可按首套政策执行（最高 156 万元、首套利率）——计算时选“首套/首次使用”并勾选多子女。2026 年阶段性“结清后改善型按首次贷款”政策标注实施至 2026-12-31，是否延续以最新公告为准。
   - 商贷：郑州首套、二套最低首付统一 **15%**；市场主流利率按 **3.00%** 估算（5 年期以上 LPR 3.5% 减 50BP；2026-12-21 LPR：1 年期 3.0%、5 年期以上 3.5%）；实际利率、额度、期限以银行审批为准。
   - 来源：郑州住房公积金管理中心[《住房公积金贷款须知》](https://zzgjj.zhengzhou.gov.cn/gjjd/10004655.jhtml)（2025-09-08）、[《关于下调个人住房公积金贷款利率的通知》](https://zzgjj.zhengzhou.gov.cn/zxindt/9291816.jhtml)（2025-05-08）、[《关于进一步稳定房地产市场的通知》公积金政策解读](https://zzgjj.zhengzhou.gov.cn/gjjd/10067939.jhtml)（2026-04-16）、[河南省人民政府门户网站](https://www.henan.gov.cn/2026/04-22/3344891.html)（2026-04-22）；[央广网 2026-12-21 LPR 报价](https://finance.cnr.cn/ycbd/20261221/t20261221_527911145.shtml)；[郑州晚报 2026-01-15](https://wap.zzwb.cn/news/371816.html)、[克而瑞《2026 年上半年郑州房地产市场研究报告》](http://m.fangchan.com/data/13/2026-07-07/7480073998081265853.html)（2026-07-07）。公开资料会更新，默认值仅代表整理时点，界面可手动调整。
5. **验证**：`work/ui_check/loan_calculator_check.json`。
   - 60 万二手房（正弘数码公寓）组合贷、首付 15%、30 年等额本息：公积金 48 万（2.6%）+ 商贷 3 万（3.0%），月供 **2,048.11 元**、总利息 **22.73 万**、还款总额 **73.73 万**，与独立 Python 公式结果一致。
   - 手动 200 万组合贷 → 月供 **6,890.83 元**、总利息 78.07 万；200 万纯公积金 → 受 130 万上限限制、实际首付 70 万（35%）、月供 **5,204.42 元**；200 万纯商贷 → 月供 **7,167.27 元**；二套 5 年组合贷 → 公积金利率 2.525%、上限 100 万；多子女二套 → 上限 120 万；等额本金 200 万组合贷 → 首月 8,538.89 元、末月 4,732.82 元、总利息 68.89 万。
   - 二手房东三街北段 4 号院（2027 房龄参考年下为 27 年，40 万）→ 组合贷期限自动限制 23 年并提示（月供 1,642.06 元，总利息 11.32 万）；切换纯商贷恢复 30 年；手动修改公积金利率后切换期限保留手动值，“恢复当前利率”恢复 2.6%；“重置”恢复组合贷 / 首付 15% / 30 年 / 等额本息；按年还款计划 30 行；新房（中海湖滨世家二期）按参考均价 × 面积估算为 167.56 万。
   - 地图页无上述解释性小字；图层标签已简化；区域筛选（区县 16 / 地铁口 195 / 商圈 332）、具体楼层 33 项、30 行弹窗 90 张图与灯箱仍正常；导航仍只有地图 / 行情；无 JS 报错、无外部请求；390px 移动端无横向溢出，贷款弹窗宽 374px 位于视口内。数据库 368,427 条、30 个索引、`quick_check=ok` 未变；API 与数据库未新增或修改。预览新增 `docs/previews/loan_calculator.png`，6 张地图预览重拍（共 8 张预览）。

## 17. 2027-01-01：从来源网站补充真实房源截图并压缩为 WebP

**需求**：“从各个房源来源的网站寻找对应房源的截图保存压缩图。”

**背景**：2027-01-01 早些时候地图页每条房源有 3 张图，但只有 120 条房天下房源是真实来源页截图，其余为本地生成的“档案图”。本轮在不绕过站点人机验证的前提下，补充抓取真实来源页截图、压缩保存并接入地图映射。

1. **新增脚本**：
   - `scripts/capture_listing_shots.py`：抽样、抓取、截图、压缩与清单维护；`--sources`、`--esf-limit`、`--xf-limit`、`--sources-only`、`--workers`、`--quality`、`--max-blocked`、`--max-failed`、`--compress-existing`、`--force`、`--dry-run`。默认 412×900 移动端视口、WebP 质量 76、Pillow method 4；保存到 `raw/screenshots/compressed/<source>_<source_id>.webp`；清单 `data/web/listing_screenshots.json`（按 `source:source_id` 记录标题、来源、区县、价格、原始 URL、最终 URL、页面标题、图片宽高、字节数、SHA-256、抓取时间、来源方式、校验结果）。每批写入后原子更新；`--compress-existing` 把 120 张 `detail_fang_*.png` 压缩为 WebP 并登记（`origin=archive_png_compressed`）。
   - `scripts/build_listing_shots.py`：以 `listing_screenshots.json` 为准生成 `data/web/assets/listing_shots.js`，旧 `detail_*.png` 只在没有压缩条目时后备；检查目标文件存在，跳过缺失项。`build_dataset.py` 在构建末尾调用同一函数（替换原先仅扫描 PNG 的逻辑）。
   - `scripts/summarize_listing_shots.py`：生成 `data/web/listing_screenshots_coverage.json`（覆盖数、来源/类型分布、拦截记录、访问状态与说明）。
   - `serve.py` 注册 `mimetypes.add_type("image/webp", ".webp")`，`/screenshots/compressed/*.webp` 返回 `image/webp`；`make_manifest.py` 增加 `raw/**/*.webp` 模式；`map.html` 的 `listing_shots.js` 版本升为 `?v=20270101e`。
2. **抽样与选房**：
   - 二手房（房天下、安居客）：先按区县轮转，再在各区县内按位置房源数降序；每个位置优先取该来源单价最高的房源（与地图弹窗按 `unit_price_yuan_sqm DESC` 排序的前排逻辑一致），使已采集截图更可能出现在弹窗首屏；排名靠前的区县优先。已采集 key 自动跳过。
   - 新房：按区县轮转、参考单价降序；每个项目 1 条。安居客/房天下新房全部项目在计划内，实际受验证拦截只完成部分。
   - 页面 URL：房天下二手房用库内 `m.fang.com/esf/zz/...`；房天下新房 `https://m.fang.com/xf/zz/<id>.htm`；安居客二手房 `https://m.anjuke.com/zz/sale/<id>/`；安居客新房库内 `https://m.anjuke.com/zz/loupan/<id>/`；贝壳/链家分别尝试 `m.ke.com/zz/ershoufang/<id>.html`、`m.lianjia.com/zz/ershoufang/<id>.html` 与新房 URL（均被验证拦截）。
3. **校验与压缩**：
   - 人机验证检测：最终 URL 含 `captcha` / `antibot` / `verifycode` / `callback.58.com`，或标题/正文前 500 字含 `CAPTCHA`、`人机验证`、`请输入验证码`、`访问过于频繁`、`请完成验证` 等，记为 `blocked`，不保存为房源截图；连续拦截达到 `--max-blocked`（默认 3）即中止该来源；连续失败达到 `--max-failed` 也中止。记录写入 `work/logs/listing_screenshots_blocked.json`。
   - 页面校验：最终 URL 含 `source_id`，正文（去空白）含标题/小区名片段；二手房还要求含 `总价 + 万` 文本（如 `60万`）；新房仅校验标题/小区与 URL。校验失败不写入清单（`--debug` 可留截图排查）。
   - 截图：先等主图（≥250px 宽且位于视口上部）加载（最多 7 秒），再等待 650ms；二手房/新房均取首屏（可见标题、价格、户型面积与主图）；转 WebP 质量 76、method 4，平均约 37.5 KB/张。
4. **实际执行与结果（2027-01-01）**：
   - 原 120 张 `detail_fang_*.png`：共 25.72 MiB → 4.23 MiB（WebP），全部登记；`raw/screenshots/` 全部 127 张原始 PNG 约 28.1 MB 保留。
   - 房天下：首轮 6 张验证（4 二手 + 2 新房）；批量计划 342 张（200 二手 + 142 新房），成功 261、触发访问验证 7、超时/失败 2，随后中止。合计房天下 387 条（二手房 324 = 120 旧 + 204 新；新房 63）。房天下新房 144 个中完成 63 个。
   - 安居客：二手房移动页首批 4 次尝试全部跳转 `esfcommon-captcha-geetest`（安全验证）；新房移动页成功 2 张（未来·天奕、中铁泰和府）后跳转 `captchaxf-verify`，累计拦截 8 次后中止。合计安居客 2 条（均新房）。
   - 贝壳：桌面/移动/有头浏览器访问均 302 到 `hip.ke.com/captcha`（人机验证），记录 2 次拦截；链家：同样跳转 `hip.lianjia.com/captcha`，记录 2 次拦截；均为 0 张。验证码未尝试点击/破解，也未使用第三方代抓或缓存绕过。
   - 合计真实来源截图 **389 条**（120 旧 + 269 新），占 368,427 条的 **0.1056%**；389 张 WebP 合计 14.26 MB（新增 10.03 MB + 旧图压缩 4.23 MB）。拦截记录共 19 次（安居客 8、房天下 7、贝壳 2、链家 2）。覆盖统计见 `data/web/listing_screenshots_coverage.json`。
5. **前端映射与展示**：
   - `listing_shots.js` 现有 389 条映射（房天下 387、安居客 2）；`app.js` 的 `listingShots(it)` 对命中映射的房源第 1 张显示真实 WebP 并标“来源页截图”，第 2/3 张仍为“档案图 2/3、3/3”；未命中房源仍为 3 张档案图。地图弹窗 30 行/90 张图的 3 图结构和灯箱不变。`raw/screenshots/` 的 127 张原始 PNG 保留，`/api/screenshots` 仍为原始 PNG 档案清单（127 条）；新压缩清单独立在 `listing_screenshots.json`。
   - 预览：`map_locations_popup.png` 改用瀚海思念城（30 行，其中前两行首图为真实来源 WebP）；`map_xinfang_popup.png` 改用越秀郑轨金水观萃（真实 WebP 首图）；`loan_calculator.png` 与其余地图预览未受映射变化影响，保持原图。
6. **限制与后续**：
   - 36.8 万条全量逐页截图不现实：按本轮实测约 3–4 秒/页，仅全量房天下二手房（7,495 条）也需数小时，且各站有访问验证与频率限制；目前是覆盖 0.106% 的分批抽样，不是“全量真实截图”。未采集房源仍显示档案图，界面标注如实。
   - 继续扩展：验证冷却/登录态有效后，运行 `python scripts/capture_listing_shots.py --sources fang,anjuke --esf-limit 200 --xf-limit 200 --workers 2`（或指定 `--sources-only`），随后运行 `python scripts/build_listing_shots.py` 与 `python scripts/summarize_listing_shots.py`；脚本自动跳过已有 key，保留原清单。贝壳/链家需要有效登录态并可能仍需通过站点验证；本轮未绕过。
   - 版权与合规：截图包含来源站点的图片、文字与版面，权利属于原网站及原权利人；仅作个人研究核验，再次公开分发或商用前须评估平台条款与授权（同 §许可与合规）。抓取遵守公开页面访问边界，遇验证即停止。
7. **验证**：`work/ui_check/listing_screenshots_check.json`。389 条映射与清单一致、文件全部存在；抽检 WebP HTTP 200 且 `Content-Type: image/webp`；瀚海思念城弹窗 30 行/90 图且前两行首图为真实来源截图、越秀郑轨金水观萃首图为真实截图；未采集房源仍 3 张档案图；原 120 条映射现指向压缩 WebP；无外部请求、无 JS 报错；数据库 368,427 条、30 个索引、`quick_check=ok` 与 API 未变；`make_manifest.py` 已纳入 WebP 与清单。

## 18. 2027-01-01：地图界面重设计、搜索定位与工具区外置

**需求**：“图注和图标的UI都太丑了，参考一些国外webgis设计界面，让地图的图注和配色更美观，同时也要适合对应的信息；左边栏加入一个搜索框，可以根据关键词或者小区名或者街道名检索到对应位置；删除右上角 EPSG:4326 · WGS84 / 快照和右下角 Leaflet | © OpenStreetMap contributors（本地 OSM 矢量底图）信息；贷款计算器和郑州 · 全部来源 · 全部类型 · 区级/街道 · 389 个街道/板块 / 368,427 套房源 · 街道均价等信息放在右上角位置，不要放在地图上；删除回到郑州市域按钮。”

1. **布局重构**：地图页由“全幅地图 + 浮层侧栏/浮层 HUD”改为现代 WebGIS 工作区：
   - `body.map-page .map-layout` 为两列网格：左列 `.map-panel`（360px，白底圆角 16px；固定搜索框 + 可滚动筛选/图层 + 底部来源行），右列 `.map-main`（上方 `.map-topbar` 统计/图例/工具条 + 下方 `.map-canvas-wrap` 圆角地图画布）。
   - `.map-hud`（`#hud-scope/#hud-count/#hud-unit`）与 `#loan-open` 移入 `.map-topbar` 右侧；`.map-legend` 放在同一顶栏左侧；`.map-topbar` 与 `.map-canvas-wrap` 是兄弟节点，顶栏位于地图上方，不覆盖地图。搜索框移到 `.panel-body` 之外、`.map-search` 固定在面板顶部，筛选列表滚动时搜索始终可见。
   - 顶栏高度 75px（1680）/69px（1440）；1440 时顶栏 bottom=151、地图 top=162；1680 时 151/162，1024 时 209/220，768 时 184/193，390 时 172/181，均不重叠。
2. **删除项**：
   - `map.html` 页眉删除 `.header-meta`（`EPSG:4326 · WGS84` 与 `2026-12-30 快照`）；地图页不再输出 `data-captured`。行情页页眉不变。
   - `map.js` 的 `L.map` 设置 `attributionControl: false`，删除 `map.attributionControl.addAttribution(...)` 与 `L.control.zoom({position:"bottomright"})`；不再生成 Leaflet 归属行/默认缩放条。为满足 OSM 署名，左侧栏底部 `.panel-foot` 保留“© OpenStreetMap contributors · 数据说明”。
   - 删除 `#zoom-home` 按钮、CSS 与 `map.js` 中对应点击事件；“回到郑州市域”文本不再出现（`m-reset` 仍会把地图设回 `homeView`，筛选重置功能保留）。右下角 `#map-zoom-in/#map-zoom-out` 为自定义 SVG +/− 按钮，调用 `map.zoomIn()/map.zoomOut()`。
3. **搜索定位（前端 + `/api/search`）**：
   - 前端：`#map-search` 含搜索输入、清空按钮与结果下拉；`bindSearch()` 在 `bind()` 中初始化。输入 240ms 防抖调用 `ZZ.apiGet("/api/search", {q, limit: 6})`；`renderSearchResults()` 按服务端 `groups` 分组渲染，带类型图标（`ic-building/ic-road/ic-pin/ic-compass/ic-home`）、高亮 `<mark>` 与摘要；支持 ↑/↓ 移动、Enter 选择、Esc 关闭、清空、点击外部关闭；键盘选中项通过 `pickSearchItem()` 定位。
   - 点击行为：街道 → `openStreetAt()`：`setView` 到 13.1–13.6 级（街道模式）并打开 `streetMarkers[street_key]` 的街道均价弹窗；小区、关键词房源 → 先 `clearFilterFields()` 清空当前筛选，再由 `openLocationAt()` 飞到 15.25 级、等待 `liveState.markers[location_key]` 并打开同位置房源弹窗（无 `location_key` 时按最近点位兜底）；商圈/区县 → 通过 `ensureRegionOption()` 写入 `#m-district`（`b:名称` / `d:名称`，必要时临时加“搜索定位”分组）、飞到中心并调用 `applyFilters()`，HUD 与列表按区域筛选更新。
   - 后端 `GET /api/search?q=&limit=`：小区来自 `community_summary.display_name LIKE`（按精确/前缀/包含与房源数排序），并为每个结果查 `listing_points` 取代表 `location_key` 与点位均值；街道、商圈、区县由 `zz_street_aggregates.geojson` 的 389 个街道记录在内存中汇总（商圈、区县按房源数加权经纬度与均价）；关键词：长度 ≥3 用 `listings_fts` 短语查询（trigram，`ORDER BY rank`，按 `location_key` 去重），长度 1–2 用 `listings.title/community_name LIKE` 兜底（并优先小区名匹配）；响应 `{q, groups:[{type,label,items}], total}`，按 q+limit 缓存 300 秒（最多 128 条）；`limit` 默认 6、上限 20。
   - 实测：`花园路` 11 条（小区 3、街道 1、商圈 1、关键词 6；首次约 52 ms，缓存 10 ms）；`正弘数码公寓` 6 条（小区 1、关键词 5；约 5–22 ms）；`华润悦府` 6 条（小区 1、关键词 5）；`金水区` 12 条（小区 5、区县 1、关键词 6）；`地铁`（2 字）6 条关键词（首次约 1.97 秒，浏览器含防抖/等待 2.65 秒返回，缓存约 3 ms）；`不存在xyz` 0 条。全部为本地查询，无外部请求。
4. **视觉重设计（`assets/atlas.css` 仅作用于 `body.map-page`）**：
   - 设计取向参考 Felt / Mapbox / CARTO 等现代 WebGIS：浅色克制底图、深色数据注记、单一强调色、胶囊/圆角卡片与图标化控件；新 token：`--ink:#0f172a`、`--muted:#64748b`、`--accent:#0f766e`、页面底 `#eef2f6`、地图底 `#eef1f5`。行情页仍用原 `business.css`。
   - 本地 OSM 底图（`map.js` 的 `LOCAL_STYLE` 与各样式函数）：用地浅灰蓝、绿地柔和（`#d9ecdd` 等）、水系灰蓝（`#cfe4f2`）、路网改为低饱和浅暖色（motorway `#e8a9a9`、trunk `#efc2a8`、primary `#f5d6a6`、secondary `#f8e8c2`、tertiary 白）配冷灰描边 `#d3d8e0`；轨道 `#9c8fc4/#b6bcc6`；市域外遮罩 `#eef1f5`；`osm_labels.js` 文字改为石板灰阶（城市 `#0f172a`、道路 `#64748b`、水系 `#2d7fa3` 等）、白色描边 `rgba(255,255,255,.95)`，POI 分类色更新为蓝/玫红/琥珀/绿/紫。
   - 价格色带：`priceColor()` 改为 5 档 **`#0f6f8a`（<7千）→ `#2f9e8f`（7千–1万）→ `#d9a441`（1万–1.4万）→ `#e08a4c`（1.4万–2万）→ `#c8435a`（≥2万）**；区县面 `choroplethColor()` 改为同色系浅渐变（`#dcebf1/#c9e2e2/#f0e2c0/#f3d0ae/#eeb89e/#e39aa6`）配白边；`districtStyle` 选中边框 `#0f172a`；街道气泡/点位统一改用新 `priceColor()`、白色描边与调整后的半径/透明度；图例改为 5 段等宽色带（`legend-bar`）+ 刻度标签。
   - 区县图注（`renderDistrictLabels()`）：去掉白卡/边框，改为白描边深色区名 + 深色胶囊价格，功能区由“功能区 · 无边界面”缩短为小号“功能区”；`h` 42/54、`w` 78–166。街道图注（`refreshStreetLabels()`）：半透明胶囊 + 价格色点 `.sl-dot` + 深色价格；点位/气泡映射调色。摘要按钮、标签与分隔线统一新 token。
   - 弹窗：`.leaflet-popup-content-wrapper` 14px 圆角、更宽 `minWidth:380/maxWidth:460`（实测宽 419px）；`.pop-title` 17px/700、价格 22px/750、来源行/类型徽标/分隔线重新配色；房源行 `.li-price` 用深墨而非红色、类型徽标/状态/来源按钮/贷款按钮/缩略图/加载更多按钮统一；弹窗关闭按钮为浅灰圆角；保留 3 张图与来源 WebP 首图。
   - 图标与控件：新增内联 SVG sprite（`sprite` 内 15 个符号：search/x/sliders/layers/calculator/check/rotate/plus/minus/pin/building/road/compass/home/arrow），用于搜索、清空、筛选、图层、应用/重置、贷款、缩放、搜索分组；图层复选框改为滑动开关（32×18，选中 `#0f766e`）；下拉框自定义箭头（`appearance:none` + SVG data URI）；按钮、输入、开关统一高度 36–40px、圆角与焦点环；贷款弹窗沿用 `loan.css` 但通过 `.map-page` token 自动换新配色并微调圆角/阴影。
5. **保留与兼容**：所有筛选 ID/参数、区域三组、具体楼层/总楼高、缩放分级（市域→街道→街区）、OSM 名称筛选、弹窗 30 行/90 图、灯箱、贷款计算器逻辑均未改；`/api/listings`、`/api/map/*` 等既有接口与数据库/索引/CSV/GeoJSON 未改，仅新增 `/api/search`；行情页、`trends.html` 与既有 trends 预览未改。`serve.py` 增加搜索缓存与静态 index，未改库结构。
6. **验证**：`work/ui_check/map_redesign_check.json`。
   - 静态：无 `header-meta`/EPSG/快照、无 `zoom-home`/“回到郑州市域”、`attributionControl:false` 且无 `L.control.zoom`；`map.html` 内含 SVG sprite、`atlas.css?v=20270101f`、搜索输入；`map.js` 不含旧价格色，包含 5 个新价格色；图例 5 色；数据库 368,427 / 30 索引 / `quick_check=ok` 未变。
   - 桌面 1440：`.map-topbar` 包含 `#loan-open/#hud-scope/#hud-count/#hud-unit`，地图画布不包含；顶栏 bottom 151 < 地图 top 162；无 `.leaflet-control-attribution`/`.leaflet-control`；自定义缩放 2 键；HUD 文本含“郑州 · 全部来源 · 全部类型 · 市域 · 区县均价 / 368,427 / 套房源 · 区县均价 / 贷款计算器”；图例 5 段；区县图注 10 个、背景透明；开关 `appearance:none`、32×18、圆角 999px；页脚含 OpenStreetMap 归属。
   - 交互：缩放按钮 10.25→11.25→10.25；z=12 街道标注 55 个（含 `.sl-dot`）、街道气泡 389；关闭 `#l-streets` 后标注 0、重新勾选恢复 55；搜索“花园路”得到 11 条（3 小区/1 街道/1 商圈/6 关键词）、11 个图标与高亮；点击街道“花园路”打开弹窗（10,568 元/㎡、5,739 条记录，zoom 13）；“正弘数码公寓”点击小区打开 30 行/90 缩略图弹窗（zoom 15.25）；点击商圈“花园路”后 region=`b:花园路`、HUD 计数 5,739；“地铁”两字搜索 6 条关键词，点击第一条后自动清空原商圈筛选、打开 10 行位置弹窗（zoom 15.25）；“金水区”区县结果套用 `d:金水区`、计数 70,513；键盘 ↓+Enter 选中“华润悦府”并打开“华润悦府 · 1号楼”弹窗；清空按钮复位。贷款弹窗从顶栏按钮打开，默认 200 万组合贷月供 6,890.83 元、总利息 78.07 万，Esc 关闭。
   - 弹窗/灯箱：`fang:1006966530` 位置弹窗 30 行/90 缩略图/2 张真实来源 WebP，弹窗宽 419px、圆角 14px；点击真实缩略图灯箱显示 412px 图与“来源页截图”，Esc 关闭。
   - 响应式：1680（地图 1282×875，顶栏 75）、1024（662×537，135）、768（750×330，120）、390（376×347，110）均无横向溢出、顶栏在地图上方、HUD/图例/贷款/搜索可见；390 搜索下拉向上展开（top 194，bottom 574，输入框 top 590），在视口内。
   - 全流程无 JS 报错、无外部请求（194 次请求均为本地）；预览 9 张（新增 `map_search.png`，并重拍 `map.png/map_street/map_osm_names_center/map_osm_filter/map_locations_popup/map_xinfang_popup/loan_calculator`），README 图片引用 11 处全部存在；贷款预览更新为 88 万元沙口路小区示例（月供 3,003.90 元、总利息 33.34 万）。

## 19. 2027-01-01 第二轮：区县分层、楼型/POI 图标、全局避让与右侧房源列表

**需求**：“左上角郑州房产地理信息系统 / ZHENGZHOU REAL ESTATE GIS，右下角加入 Made by Open GIS Contributors；区县均价面要根据价格分层有颜色差异，放大到街道级别默认关闭均价面；删除不避让；每个房源的图注根据楼房类型设计不同的小图标（高层、底层、洋楼、别墅这种），颜色区分价格；筛选默认都要避让；地铁站、学校、医院、公园等核心 POI 也加上可以筛选关闭的小图标；右边可以显示一个列表，点击街道/区域/小区的房源可以按列表显示，并且列表可以进一步筛选。”

1. **署名与版式**：
   - 页脚 `.made-by` 固定在页面最底部，右对齐“Made by Open GIS Contributors”；`map-layout` 高度改为 `calc(100vh - 64px - 26px)`，≤900 宽为 `calc(100dvh - 56px - 24px)`，≤520 再减 2px。左上角品牌与导航保持不变。
   - 右侧列表未打开时地图仍占满右列；1440 打开后地图 634×799、列表面板 396px，两者并排且页脚仍在视口底部；1024 为地图右侧浮层（宽 380）；≤900 为固定覆盖面板（top 64 / bottom 30），可滚动并带关闭按钮。页脚始终位于视口右下。
2. **区县均价面 6 档配色与街道级默认关闭**：
   - `choroplethColor` 由旧浅色渐变改为 6 档：`<5000 #0f6f8a`、`5000–7500 #2f9e8f`、`7500–9000 #8fbf73`、`9000–10500 #d9a441`、`10500–14000 #e08a4c`、`≥14000 #c8435a`；市域 fillOpacity 0.72，街道手动开启时 0.34，街区 0.12。
   - 顶栏 `.map-legend` 拆为 `#legend-district`（6 档，标题“区县均价”，副标题随 `m-metric` 显示“行情参考均价/挂牌样本均价 · 元/㎡”）与 `#legend-price`（5 档“房源 / 街道单价”）；市域且均价面开启时显示区县图例，否则显示房源/街道图例。图层面板内保留 6 档 `.district-scale`，与均价面开关同步显示/隐藏。切换 `m-metric=listing` 时 7 个有面区县的填充色与图例副标题同步变化。
   - 自动关闭逻辑用 `liveState.layerMode`（而非已被 `refreshPriceView` 提前改写的 `liveState.mode`）检测层级切换：市域→任何非市域时，若 `#l-districts` 勾选则自动取消、移出地图并记住 `districtAutoOff=true`；非市域→市域时若 `districtAutoOff=true` 则自动恢复。用户在非市域手动改开关会清掉 `districtAutoOff`，尊重手动选择；之后从市域再次放大仍按默认关闭。区县图注仅在市域绘制，点击图注/面均进入该区县列表；郑东新区、高新区、经开区无闭合边界，只以功能区图注显示价格，不伪造面。
3. **删除“不避让”与统一避让**：
   - 删除 `map.html` 的 `#l-osm-names-all` 与 `map.js` 的 `allOn`/`setCollision` 调用；`osm_labels.js` 删除 `setCollision` API，避让始终开启。`stats().collision` 恒为 `true`。
   - OSM 名称画布新增 `getPlacedBoxes()` 暴露已经绘制的标签框（CSS 像素）；`map.js` 的 `renderPointOverlay()` 先调用 `OSM_LABELS.drawNow()` 读取当前占用框，再放置核心 POI 图标与楼型/价格标签：POI 图标先避开 OSM 名称并彼此避让；楼型标签再避开 OSM 名称、POI 图标与前序楼型标签。POI 名称绘制时上移 24px（`dy:-24`）给图标让位，避免自身名称与图标相撞。
   - 街道标签在原有彼此避让基础上增加地图边界检查（距边缘 4px），避免被画布裁切；区县图注/楼型标签已有边界与碰撞检查。楼型标签按缩放设显示上限：`z<15.6: 32`、`z<16.6: 48`、`z<17.5: 80`、更高 130；优先房源数更多的位置，未显示标签的位置保留价格色圆点。
4. **楼型分类与图标**：
   - 后端 `/api/map/locations` 每个位置新增 `building_kind / building_kind_label / avg_total_floors / building_type`。逐条规则：别墅/联排/独栋/双拼/叠拼→villa（最高优先）；`total_floors>=12`→high；`>=8` 时有洋房/洋楼→garden 否则 mid；`>=4` 时有洋房/洋楼→garden 否则 multi；`>=1` 时有洋房/洋楼→garden 否则 low；无有效楼层时：洋房/洋楼→garden、小高层→mid、高层→high、多层→multi、平房→low、塔楼/板塔结合→high，否则 residential。按位置内票数取众数，平票顺序 villa>garden>high>mid>multi>low>residential；`building_type` 取非空原始楼型的众数（平票取字典序较大者），`avg_total_floors` 仅统计 >0 楼层并保留 1 位小数。
- 全库 53,773 个位置（数据质量修复后；原 53,789）：高层 25,591、多层 20,945、小高层 3,932、住宅 2,311、低层 778、别墅 197、洋楼 19；中心区 851 位置：多层 642、高层 133、小高层 40、住宅 29、低层 7。后端逐位置与原始行重算核对（全量 0 差异，平票与边界用例抽检通过）。
   - 前端楼型图标：高层、小高层、多层、低层（即用户所说“底层”，1–3 层）、洋楼、别墅、住宅 7 类，全部为 `map.html` 内联 SVG symbol；位置圆点按 `priceColor` 着色，半径缩小为 `2.2+sqrt(n)*0.92`（上限 11）；标签为白底圆角胶囊，内含彩色圆形楼型图标 + 单价简写（如“1.67万”，完整 `元/㎡` 在题注与弹窗），颜色与圆点均取同一价格色。完整楼型名称、均价、套数在 `title` 悬停提示、位置弹窗楼型徽标与右侧列表楼型徽标中给出。
   - 列表行与弹窗还使用与后端一致的 `buildingKindOfListing()`（前端按同一规则对单条 `building_type/total_floors` 分类），所以同一房源在列表/弹窗中显示其自身楼型，地图位置标签显示该位置众数楼型。数据库未新增字段，楼型由现有字段派生。
5. **核心 POI 小图标**：
   - 5 类：地铁 210（`#2563eb`）、学校 478（`#d97706`）、医院 70（`#e11d48`）、公园 140（`#15803d`）、商场 36（`#7c3aed`），合计 934；每类为白底圆角方形徽标 + 类别色 SVG 图标，替代旧圆点。左侧“核心 POI 图标”提供 5 个带数量的胶囊开关（`data-poi-cat`），`#l-poi` 总开关整体开关图标与名称；关闭某类时图标与对应 OSM POI 名称同时隐藏并禁用该类胶囊，总开关关闭后 5 个胶囊全部禁用。
   - 图标只在街区级（z≥15）显示；POI 名称在 OSM 名称画布中按类别筛选并上移 24px。POI 图标与 OSM 名称、楼型标签之间均有避让；被避让隐藏的图标其 OSM 名称仍可能保留（若未与其他名称冲突），可通过放大或关闭其他类别查看。
6. **右侧房源列表**：
   - 前端 `resultState`、`scopeFromSidebar/scopeFromDistrict/scopeFromStreet/scopeFromCommunity/scopeFromLocation/scopeFromSearchItem`、`openResults/closeResults/toggleResults`、`effectiveResultParams`、`loadResults`、`resultRowHTML`、`bindResults` 等实现。顶栏 `#result-toggle` 按钮；`#result-panel` 含范围标题、总套数、关键词/户型/总价/单价/排序、叠加侧栏提示与清空、列表、加载更多、空/错误状态；列表行含来源首图（真实截图可开灯箱）、来源页截图标记、价格、标题、户型/面积/楼层/房龄、楼型徽标、来源链接、地图定位与贷款计算。
   - 自动打开触发：街道气泡/街道标签点击、区县面或区县图注点击、小区质心点击、搜索结果（街道/商圈/区县/小区/关键词）、位置弹窗“在右侧列表查看该位置全部房源”。`scope_type` 支持 `city/district/business/street/community/location/subway`；`scope_key`：街道 `s:<district>|<business_area>`，小区 `community_key`（`<district>|<小区名>`，用 `p.community_key`），位置 `location_key`，地铁站名。无范围参数时 `/api/listings` 行为不变。
   - 列表范围 + 列表内二次筛选：关键词（`q`）、户型（覆盖左侧 `rooms`）、总价/单价区间（覆盖左侧同名价格参数）、排序（默认 `recent` 最新入库，另有 unit/total/area 升降序、house_age_asc）；左侧其余筛选（来源、类型、状态、建筑年代、房龄、朝向、装修、建筑类型、楼层、总楼高、面积等）继续叠加。`baseFilterCount()` 排除区域键和已被列表控件覆盖的字段；面板底部显示“已叠加左侧筛选 N 项”，可一键清除。`m-source`/`m-rooms` 也补上 change 监听，侧栏改后立即联动。
   - 实测：城市 368,427；街道花园路 5,739 → 二室 1,940 → 总价 100–150 万 279 → 单价 1–1.4 万 93 → 关键词“地铁”31；加载更多 20→40 条且 page=2；左侧来源=房天下时 0 条并出现“清除左侧筛选”，清除后恢复 5,739。金水区 70,513；郑东新区 31,509；正弘数码公寓小区 1,056；单位置 212；位置弹窗“查看列表”后由小区 1,056 切到位置 212；关键词“地铁”位置 10 条；点击地图定位打开具体楼栋弹窗；列表贷款按钮带入总价（示例 150 万）并打开贷款弹窗；真实截图行打开灯箱。首次加载 20 条，追加按页。
- 性能/体验：城市列表默认 `recent` 排序约 0.2–0.3 秒（`unit_desc` 约 3.3 秒，故默认用最新入库）；街道约 0.1 秒、小区约 0.04 秒、区县约 1.0–1.6 秒。右侧列表与地图刷新并行发起（`applyFilters` 中先启动列表 Promise 再刷新地图），侧栏改筛选后列表立即进入骨架屏；列表加载失败/空结果有对应提示与重试/清空入口。
7. **修改文件与数据**：`data/web/map.html`、`assets/map.js`、`assets/osm_labels.js`、`assets/atlas.css`（本轮资源版本 `?v=20270101g`；数据质量轮已升至 `?v=20270101i`，见 §20）；`scripts/serve.py`（`/api/listings` scope 与 `/api/map/locations` 楼型字段）；新增 `scripts/verify_map_round2.py`、`work/ui_check/backend_scope_check.json`、`work/ui_check/map_round2_check.json`；预览新增 `map_buildings.png`、`map_list.png` 并重拍 8 张地图预览；README、DATA_DICTIONARY、SOURCES_AND_ACCESS 与本文件更新。本轮数据库未改（368,427 条 / 30 索引 / `quick_check=ok`），既有 API 无 scope 参数行为不变；数据质量轮新增 `listings.price_quality` 并重建聚合，见 §20。
8. **验证**：`work/ui_check/map_round2_check.json`（全部断言通过）。
   - 静态与 API：6 档配色/6 段图例、`#l-districts` 默认勾选、无 `#l-osm-names-all`/“不避让”按钮、`setCollision` 已移除、`getPlacedBoxes` 存在；`/api/listings` 城市 368,427、金水区 70,513、花园路商圈/街道 5,739、正弘数码公寓 1,056、单位置 212、东风路地铁口 7,673；组合筛选街道+二室 1,940、街道+来源房天下 0、街道+来源贝壳+二室 637；街道 `unit_asc` 第 1/2 页无重复；非法 scope 均 400；中心区 `/api/map/locations` 851 位置/5,868 条，楼型分布多层 642、高层 138、小高层 40、住宅 24、低层 7，字段标签与规则全部一致；`/api/search` 保持。
   - 浏览器静态/市域：1440 下页脚 `Made by Open GIS Contributors` 精确位于右下（right=1440、bottom=1000）；顶栏位于地图上方；市域区县图例 6 段可见、价格图例隐藏，6 档颜色与设计一致；7 个区县面均 fillOpacity=0.72，参考均价下实际出现 4 档颜色（上街深青、航空港青绿、二七/中原/管城草绿、惠济/金水赭黄），切换到挂牌样本均价后金水变为橙色、图例文字变为“挂牌样本均价”；放大到 z=12.5 时均价面自动取消、移出地图、图例切到 5 段价格、分级条隐藏，回市域自动恢复；POI 5 个胶囊与 10 个 OSM 图层默认全选，`collision:true`。
   - 浏览器街区级（z=16.5 医院片区）：48 个楼型价格标签（高层/多层/小高层），标签之间、标签与 29 个 OSM 标签框、POI 图标与 OSM 标签框的重叠数均为 0；9 个可见 POI 图标（医院 2、地铁 1、学校 6），934 个图标 DOM；医院胶囊关闭后医院图标 0；总开关关闭后图标/POI 名称均 0 且胶囊全部 disabled；OSM 全部地名关闭后 POI 图标与楼型标签仍在；别墅片区 z=17 显示 1个别墅标签与 46 个高层标签。点击楼型标签弹出位置弹窗（含楼型徽标/建筑类型/层数与列表入口），点击 POI 图标弹出 OSM 名称与编号。
   - 浏览器列表：街道“花园路”5,739 → 二室 1,940 → 总价 100–150 万 279 → 单价 1–1.4 万 93 → 关键词“地铁”31；“加载更多”20→31（`page=2`）；列表筛选请求含 `scope_type=street/rooms/total_price_min/unit_price_min/q/sort`；来源=房天下后 0 条、“已叠加左侧筛选 1 项”、空态含“清除左侧筛选”，清除后恢复 5,739。金水区搜索 70,513、郑东新区图注点击 31,509、正弘数码公寓小区 1,056、位置弹窗列表按钮切到 212、关键词“地铁”位置 10 条、商圈“花园路”5,739；街道标签点击“五龙口”6,606、小区质心点击 1,056。城市顶栏列表 368,427，加载更多 20→40；列表贷款弹窗带入总价；瀚海思念城位置列表 138（1 张真实截图），点图开灯箱（412px/来源页截图），点地图定位进入 z=15.25 并打开“瀚海思念城”弹窗。
   - 响应式（列表打开）：1680 并排（地图 874×849、面板 396×851、列表视口 580）；1024 地图右侧浮层（地图 662×511、面板 380、列表视口 242）；768/390 为固定全屏面板（列表视口 540/488，top=64、bottom=870/814），页脚署名始终在右下；无横向溢出、无 JS 报错、无外部请求（228 次请求均为本地）。数据库 368,427 条 / 30 索引 / `quick_check=ok` 未变。
   - 预览与清单：现共 11 张预览（新增 `map_buildings.png`、`map_list.png`，重拍其余 8 张地图预览），README 图片引用 13 处全部存在；`make_manifest.py` 重建后清单 23,189 行（最终一致性核对通过）。

## 20. 2027-01-01 数据质量核查与修复（当前快照）

**目标**：处理完界面后，对地图数据、房价/房产信息及派生导出再做一轮全量核查，修复有明确证据的问题，并明确哪些“最新”受采集边界限制。原始采集数据不变，最新房源抓取仍为 **2026-12-31T15:12:57+08:00**（安居客二手房）；最新行情抓取为 **2026-12-30T12:10:16+08:00**，序列至 **2026-12**。2027-01-01 是构建/修复日期，不是新的采集日。登录态 `state_*.json` 已清理，未重新登录、未绕过验证码，也未启动新的全量抓取。

### 20.1 明确修复：价格字段

- **安居客 12 条价格量级错误**：源卡片和 JSON-LD 本身就把总价/单价放大；按同小区有效挂牌中位价逐个寻找最接近的 10 的幂次，而非统一除以 100：

| 小区 | 条数 | 原始总价/单价 | 修正后总价/单价 | 除数 | 依据 |
|---|---:|---|---|---:|---|
| 东方明珠(上街) | 3 | 50,000 万 / 19,952,115 | 5 万 / 1,995 | 10,000 | 标题“个人直售5万可议”；25.06㎡；同小区中位 2,352 |
| 一马路86号小区 | 1 | 20,000 万 / 10,995,053 | 20 万 / 10,995 | 1,000 | 同小区唯一有效挂牌 10,996 |
| 美景天城 | 2 | 16,800 万 / 7,148,937 | 16.8 万 / 7,149 | 1,000 | 同小区中位 8,235 |
| 机械化家属院(北院) | 1 | 39,800 万 / 5,400,272 | 39.8 万 / 5,400 | 1,000 | 同小区有效挂牌 6,884 |
| 宏光合园 | 2 | 68,000 万 / 5,049,755 | 68 万 / 5,050 | 1,000 | 同小区中位 7,604 |
| 裕鸿花园 | 1 | 10,895 万 / 838,723 | 108.95 万 / 8,387 | 100 | 同小区中位 8,698 |
| 瑞景花园 | 2 | 8,675 万 / 791,732 | 86.75 万 / 7,917 | 100 | 同小区中位 7,375 |

  原值保存在 `extra_json.price_raw_total_wan / price_raw_unit_price_yuan_sqm`，除数、方法、同小区中位与样本数保留；标题/价格原文改为修正后的展示文本，`price_quality='corrected'`。

- **新房 6 条**：`ke:hxylfbkpax`、`ke:bldar`、`fang:2510162673`、`fang:2510148789`、`fang:2510157385` 的 `price_text` 只有 `万元/套` 总价（分别 42.5-93.5、62-67.5、67 起、180 起、420 起），原先把起点写入了 `unit_price_yuan_sqm`。现在总价起点移入 `total_price_wan`、单价置空、补 `total_price_range`。`ke:hytywabnzl` 总价从被推荐区块污染的 460 万（460-560）改回列表/主详情/链家同房源的 450 万（450-560 起），单价 15,000 保持不变。修改后新房计数：总价 401、单价 722、两者都有 396、仅总价 5、仅单价 326、均无 136。
- **解析与重建修复**：`crawl_xinfang.py` 列表解析改为按价格单位判断，总价/单价都从窄价格块读取；删除会把“好房为你推荐”混入的整页详情总价正则；`common.parse_xinfang_price_text()` 为共享解析；构建时 `data_quality.normalize_xinfang_prices()` 再做一次幂等归一，重建不复发。安居客 12 条由 `repair_anjuke_scale()` 在构建时按同小区中位价自动处理，未命中可解释 10 的幂次的行会进入 unresolved（本次 0）。

### 20.2 标记而不臆改：suspect / low

- 13 条高价/面积户型冲突记录保留原值，`price_quality='suspect'`，在 `price_quality_note` 写明同小区中位价/面积/户型冲突及“不纳入均价统计”：关虎屯小区 R4438341053783051（5,200 万、267,959 元/㎡，约 43×中位）、中力龙湾公馆 R4623835979176960（445 万、33.83㎡ 标 5室2厅3卫）、防疫路商务厅家属院 S4568915172285445 / R4438473454365703（1,143 万、约 6.9×）、天誉龙邸北区 R4851650522652675（705 万、68.56㎡ 标 20室）、华晨小区 R4858499062734863（105 万、17.41㎡ 标 3室）、永恒亲亲家园 R4572807910710273（127 万、20.71㎡ 标 3室）、鑫苑名家 R4848996132642827（90 万、15.26㎡ 标 2室）、方圆经纬 S4861584074140675 / R4856183069125632（585 万、约 6.5×）、锦艺国际华都欧尚 ke/lianjia:104121724153（560 万、1室、约 9×）、祝福红城(二期) R4786852213351424（650 万、10室 138.85㎡、约 6.6×）。
- 158 条单价低于 1,000 元/㎡ 的二手房标记 `low`，原因多为 200-900 元/㎡ 的异常卡片/噱头价；原值保留。`suspect/low` 合计 171 条（0.046%），不删除、不影响房源计数与地图位置计数，只从均价、中位数、最低/最高价统计中排除；地点/价格区间弹窗会显示有效样本数。
- 阈值：有效价格区间 **1,000–300,000 元/㎡**（与 `/api/stats/price_distribution` 同口径；不再使用旧 500–300,000 范围）。社区/区县/街道/位置/API 全部共用 `data_quality.price_valid_sql()`；`/api/filters` 的单价范围也按这个有效子集计算。

### 20.3 建筑年代与房龄

- 房天下小区档案中 **50 个有效键**存在 1905 占位年份；旧构建曾把它们填给 **2,256 条**二手房，导致 `house_age=120`。新构建不再接受 `<1950` 的年份，且不允许它们作为同小区有效证据；这 2,256 条由有效同小区记录重推 **2,239 条**（`build_year_source` 为“同小区其他来源推断（N 条）”），**17 条**保持未知。17 条来自：管城回族区未来城 5、福泽门 4、文博公寓 3、70年代 2、茜城花园社区 2、厚河园2号院 1（按规范化小区名归属；实际可能含同名分期，未知保留）。
- 1 条安居客 `R4122349481040911`（锦绣山河玉畅园，27 层）源卡片写 1915 年，经同小区 165 条有效记录（2016 年为主）重推为 **2016 年**，原值记录在 `build_year_raw=1915`、`build_year_raw_source`、`build_year_removed_reason`，`build_year_quality=invalid_source_year_replaced_by_inference`。没有把它静默写成 2015/2016 之外的年份。
- 房龄参考年 **2027**：二手房 `2027 − build_year`，本快照有效 0–77 年；`house_age` 为空 2,956 条（原 2,939 + 17）。二手房有 `build_year` **364,608/367,564 = 99.195%**；来源推断构成：房天下小区有效档案 36,713 + 同小区其他来源 100,602（合计 137,315 条有推断来源；其余为来源原生）。新房 `build_year` 392 条，房龄恒 0。
- 2027–2029 的 185 条（二手房 177、新房 8）是交付/开盘年份，保留且按 0 年计（`>2027` 的 65 条同样保留）。低于 1950 的 1905/1915 原件只保留在审计说明和个别 `build_year_raw`，当前没有 `build_year IN (1905,1915)`。

### 20.4 派生层重建与对账

- 重建范围：`listing_points`、`community_summary`、`district_summary`、`zz_map_locations.geojson`、`zz_street_aggregates.geojson`、`zz_street_centroids.json`、`zz_property_points.geojson`、`zz_community_points.geojson`、`zz_listings.csv.gz`、`zz_communities.csv.gz`、`zz_price_history.csv.gz`、`zz_price_trends.csv.gz`、`bootstrap.js`、JSON 导出、GeoServer shapefile。数据库新增 `listings.price_quality`；记录计数仍为 368,427，街道 389，小区 10,883，索引 30，`quick_check=ok`。位置数为 **53,773**（原 53,789）：建筑年代修正后，按标题栋号/总层数/建成年份匹配楼栋归属的结果重排，楼栋位置键由 52,458 变为 52,442（-16）；各层级房源总数不变（楼栋 292,782、小区 8,349、商圈 48,665、区县 17,935、新房楼盘 696）；`listing_subway` 关系数 374,382（原 374,442），覆盖房源仍 225,738 条。中心区 bbox 仍为 851 位置 / 5,868 条。
- 对照修复前（已备份于 `work/backup/20270101_data_quality/`）：关虎屯小区均价 11,740→6,289（有效 47/48 条）；东方明珠(上街) 3 条从 19,952,115/㎡ 回到 2,329 附近的社区水平；上街区均价 3,534.7→3,565.5；上街济源路街道 40,025.6→3,097.6；金水经三路 9,604.6→9,364.7。旧均价被 12 条异常值和原始 AVG 共同拉高，新口径同时修记录与修聚合。
- 审计脚本 `scripts/audit_data_quality.py`（只读）重算全部区县/小区/街道/位置统计并逐项比对导出文件：`work/ui_check/data_quality_audit.json`。它还会验证 18 条修正、13 条 suspect、158 条 low、2,256 条旧 1905 的 2,239/17 结果、2016 年重推、CSV 行/字段、bootstrap 无极端样本、原始行情页与 DB 685/685 一致、最新采集时间与登录态缺失。GeoJSON 的每个街道/位置特征都与 SQL 重算值逐项比较。
- 行情复核：11 个口径 × 36 个月 = 396 个参考价点与原始页面逐项一致；10 个中心城区带符号环比与序列重算一致；成交量 289 行，2026-12 全缺、郑东/航空港全缺，是 `y2>0` 过滤而非解析错误；2026-12 是 2026-12-30 的月内读数。
- 界面：新增 `价格已修正 / 价格存疑 / 低价异常` 标签、`title` 悬停说明、位置/街道弹窗有效样本提示；新房仅总价时主价格显示“总价 X 万起”（不再“价格待定”）；离线模式房龄筛选修正为“未知房龄不匹配任何房龄区间”，离线价格分布与均值也按统一有效口径；资源版本升级为 `?v=20270101i`。
- 复验：`scripts/audit_data_quality.py` **40 项检查全部通过**；`scripts/verify_map_round2.py`、`verify_map_redesign.py`、`verify_listing_screenshots.py` 重跑通过；`scripts/verify_data_quality_ui.py` 的 14 项浏览器检查通过（价格修正/存疑/低价标签、原始值展开、有效样本提示、仅总价新房展示），记录在 `work/ui_check/data_quality_ui_check.json`；`loan_calculator_check.json` 的房龄限制用例由 26 年/24 年更新为 27 年/23 年（40 万组合贷月供 1,642.06 元、总利息 11.32 万元）；贷款预览的 88 万示例仍为 30 年、月供 3,003.90 元、总利息 33.34 万（该房源 build_year 为空，不触发房龄限制）。预览图按当前数据重拍；最终清单 **23,192 行**（新增 `data_quality.py`、`audit_data_quality.py`、`verify_data_quality_ui.py`），389 张 WebP 与关键文件哈希核对通过（`work/ui_check/final_manifest_check.json`）。

### 20.5 仍未更新到的部分

- 房源数据截至 2026-12-31 15:12:57；没有 2027-01-01 当天的新挂牌。四站登录态已清理，无法在不重新登录/不绕过验证码的前提下增量刷新；房天下二手房为默认排序快照，房天下新房仅前 2 页，链家新房仅 30 个（登录过期），安居客 6 个叶子查询触及 3,000 条上限。
- 房天下 104/144 个新房列表原始页未归档（数据库保留其 `price_text`），本轮未重抓；行情 2026-12 的抓取时点在月末前。
- 13 条 suspect 无法可靠判断是总价、单价还是面积/户型录错，保留原值；158 条低价异常也保留原值。未做无证据的价格改写；未使用外部未经核实的“最新房价”覆盖源站数据。
- GeoServer 8600 本轮未启动；`data/geoserver/shapefiles` 与本地 `data/geoserver_data` 副本由修复后的库重新生成，未做 REST 重新发布/WFS 在线验证。其余在线接口与页面在本地 8788 复验。

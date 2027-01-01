# 郑州房产地图 · Zhengzhou Housing GIS

> 郑州二手房 / 新房挂牌数据的采集、清洗、地理编码与地图可视化。一个本地 SQLite + FastAPI 后端，配一套零依赖的静态前端，可完全离线运行。

[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](#license)

## 亮点

- **完整数据流水线**：四来源采集脚本（贝壳 / 链家 / 安居客 / 房天下）→ 字段归一、去重、价格质控、楼栋/小区/商圈多级地理编码 → SQLite 快照 + GeoJSON 聚合
- **地图工作区**：Leaflet + 本地 OSM 矢量底图（不需要瓦片服务器）。缩放分级聚合：市域看区县均价面 → 街道/板块看街道均价标签 → 街区级看小区/楼栋点位（形状表示楼型、颜色表示单价）+ 核心 POI
- **实用功能**：价格 6 档分级着色、十几种条件组合筛选、搜索、右侧房源列表（可二次筛选/分页）、贷款计算器、收藏夹（localStorage）、行情页图表
- **响应式**：桌面三栏工作区；手机端地图在上、列表/详情在下
- **离线友好**：接口结果按 TTL 存 IndexedDB，首屏后静默预热常用数据，底图 GeoJSON 长缓存，二次打开很快
- **全部数据本地**：后端只有 SQLite，没有外部服务依赖，随时可跑

## 数据快照时间

| 项目 | 时间（UTC+8） |
| --- | --- |
| 快照生成（清洗 + 重建） | 2027-01-01 14:07 |
| 房源抓取窗口 | 2026-12-30 12:07 ～ 2026-12-31 15:12 |
| 价格月度参考价序列 | 2024-01 ～ 2026-12（36 个月） |

数据量：房源 368,427 条（二手房 367,564 + 新房 863）、小区 10,883 个、地铁关联 374,382 条、区县 17 个；来源为安居客 / 贝壳 / 链家 / 房天下，各来源采集时段与各表行数见 [`docs/DATA_SNAPSHOT.md`](docs/DATA_SNAPSHOT.md)。
页面和接口上的「2027-01-01 快照」即快照生成时间；每条房源自带 `captured_at`（采集时刻）。

## 快速开始

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python -m playwright install chromium        # 只跑采集脚本时需要

# 1) 采集原始页面（可选，需要用自己的站点登录态，见 docs/SOURCES_AND_ACCESS.md）
#    python scripts/crawl_anjuke_auth.py  等

# 2) 生成 SQLite 快照、地理聚合与前端数据
python scripts/build_dataset.py

# 3) 启动本地站点（FastAPI + 静态前端）
python scripts/serve.py --port 8765
# 打开 http://127.0.0.1:8765/map.html
```

## 目录结构

```
data/web/          前端静态站点
├─ map.html          地图工作区（首页）
├─ trends.html       价格行情页
├─ assets/           样式与脚本（map.js / app.js / loan.js / trends.js / …）
└─ vendor/           Leaflet、Chart.js（本地副本）

scripts/           数据与后端脚本
├─ crawl_*.py        四个来源的采集脚本（原始页面按 gzip 归档）
├─ build_dataset.py  清洗、地理编码、生成 SQLite 与 GeoJSON 聚合
├─ build_*.py        地铁映射、缩放聚合、截图清单等派生产物
├─ data_quality.py   价格/建成年份质控规则
├─ serve.py          FastAPI 后端 + 静态站点（全部 /api/* 接口）
└─ make_manifest.py  数据清单

docs/
├─ DATA_DICTIONARY.md     表结构与字段字典
├─ METHODOLOGY.md         采集、清洗、地理编码与前端实现口径
└─ SOURCES_AND_ACCESS.md  数据来源、访问限制与合规说明
```

## 后端接口（serve.py）

| 接口 | 说明 |
| --- | --- |
| `/api/summary` `/api/districts` `/api/filters` | 快照概览、区县指标、筛选选项 |
| `/api/map/streets` | 街道/板块聚合（缩放分级着色用） |
| `/api/map/locations` | 视野范围内的小区/楼栋点位聚合 |
| `/api/map/location-of` `/api/map/location-listings` | 房源 → 所属位置点、位置点名下房源 |
| `/api/listings` | 房源列表（筛选、排序、分页、范围） |
| `/api/search` | 区县 / 商圈 / 街道 / 小区 / 地铁站搜索 |
| `/api/trends` `/api/stats/price_distribution` | 月度参考均价序列与单价分布 |
| `/api/geo/{name}.geojson` | 行政区边界、街道聚合、OSM 底图图层 |

## 数据说明与合规

- 仓库**只包含代码与文档**；`raw/`（原始页面归档）、`work/`、`data/` 下的数据库与底图数据均由脚本自行生成，不随仓库分发。
- 各平台页面与房源信息的权利属于原权利人。本项目仅供学习研究：低频访问、不绕过验证码、不公开分发原始页面，商业使用前请自行评估条款与授权（详见 `docs/SOURCES_AND_ACCESS.md`）。
- 挂牌价来自第三方网站，不是成交价或官方评估价。

## License

代码以 MIT 许可发布；数据不属于本仓库，不在授权范围内。

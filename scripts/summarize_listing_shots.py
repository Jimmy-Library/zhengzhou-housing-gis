"""Write data/web/listing_screenshots_coverage.json from the capture manifest and blocked log."""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

from common import DATA, ROOT, WORK, now_iso

MANIFEST = DATA / "web" / "listing_screenshots.json"
OUT = DATA / "web" / "listing_screenshots_coverage.json"
BLOCKED = WORK / "logs" / "listing_screenshots_blocked.json"
DB = DATA / "zz_property.sqlite3"


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    items = json.loads(MANIFEST.read_text(encoding="utf-8")).get("items", [])
    by_source: dict[str, dict[str, int]] = {}
    by_origin: Counter = Counter()
    for item in items:
        src = item.get("source", "")
        ptype = item.get("property_type", "")
        by_source.setdefault(src, {})
        by_source[src][ptype] = by_source[src].get(ptype, 0) + 1
        by_origin[item.get("origin", "")] += 1
    blocked = []
    if BLOCKED.exists():
        try:
            blocked = json.loads(BLOCKED.read_text(encoding="utf-8"))
        except Exception:
            blocked = []
    blocked_by: dict[str, dict[str, int]] = {}
    for b in blocked:
        src = b.get("source", "")
        blocked_by.setdefault(src, {})
        blocked_by[src][b.get("reason", "")] = blocked_by[src].get(b.get("reason", ""), 0) + 1
    import sqlite3
    con = sqlite3.connect(DB)
    total_listings = con.execute("SELECT COUNT(*) FROM listings").fetchone()[0]
    con.close()
    total_bytes = sum(int(x.get("bytes") or 0) for x in items)
    payload = {
        "updated_at": now_iso(),
        "total_listings": total_listings,
        "real_screenshot_listings": len(items),
        "coverage_pct": round(len(items) / total_listings * 100, 4) if total_listings else 0,
        "new_live_captures": by_origin.get("live_capture", 0),
        "compressed_legacy_png": by_origin.get("archive_png_compressed", 0),
        "by_source": by_source,
        "blocked_attempts": len(blocked),
        "blocked_by_source": blocked_by,
        "webp_bytes": total_bytes,
        "webp_mib": round(total_bytes / 1048576, 2),
        "image_format": "WebP quality 76, 412x900 mobile first screen, Pillow method 4",
        "source_access": {
            "fang": "可公开访问移动端二手房/新房页；本次成功 387 张（二手房 324、新房 63）后触发访问验证，已停止继续抓取",
            "anjuke": "新房移动页成功 2 张后触发 xinfang 验证；二手房移动页在首批 4 次尝试即触发安全验证；未绕过验证",
            "ke": "详情页（桌面/移动）均 302 到 hip.ke.com 人机验证，未取得截图",
            "lianjia": "详情页（桌面/移动）均 302 到 hip.lianjia.com 人机验证，未取得截图",
        },
        "notes": [
            "真实截图按 source:source_id 映射；listing_shots.js 生成自 data/web/listing_screenshots.json，旧 detail_*.png 仅作后备。",
            "每条被采集房源第一张显示来源页首屏实拍（标注“来源页截图”），其余两张仍为本地生成的档案图（标注“档案图 2/3、3/3”）；未采集房源仍为 3 张档案图。",
            "原始 PNG 档案（raw/screenshots/，127 张、约 28.1MB）保留；120 张 detail_fang_*.png 另压缩为 WebP（约 4.2MB）。",
            "抓取脚本：scripts/capture_listing_shots.py；映射脚本：scripts/build_listing_shots.py；拦截记录：work/logs/listing_screenshots_blocked.json。",
        ],
    }
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print("coverage", json.dumps({k: payload[k] for k in ("real_screenshot_listings", "coverage_pct", "new_live_captures", "compressed_legacy_png", "by_source", "blocked_attempts", "blocked_by_source", "webp_mib")}, ensure_ascii=False))


if __name__ == "__main__":
    main()

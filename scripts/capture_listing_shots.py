"""Capture real source-page screenshots for listings and store compressed WebP files.

Policy / access notes (probed 2027-01-01):
- Fang (房天下): mobile second-hand pages (m.fang.com/esf/zz/...) and mobile new-home
  pages (m.fang.com/xf/zz/<id>.htm) are publicly reachable.
- Anjuke (安居客): mobile pages (m.anjuke.com/zz/sale/<id>/ and /zz/loupan/<id>/) are
  publicly reachable; the desktop detail pages redirect to an anti-bot verification page.
- Ke (贝壳) and Lianjia (链家): detail pages (desktop and mobile) redirect to
  hip.ke.com / hip.lianjia.com "人机验证" CAPTCHA pages without a logged-in session.
  This script never attempts to bypass CAPTCHA; those sources are recorded as blocked
  and skipped.

Screenshots are taken at 412x900 (mobile first screen), converted to WebP (default
quality 76), and saved under raw/screenshots/compressed/.  A manifest is written to
data/web/listing_screenshots.json; build_dataset.py merges it into
data/web/assets/listing_shots.js so the map row shows the real source screenshot as
the first of its three images (the remaining two stay local archive cards).

Usage:
    python scripts/capture_listing_shots.py --compress-existing
    python scripts/capture_listing_shots.py --sources fang,anjuke --esf-limit 200 --xf-limit 9999 --workers 2
    python scripts/capture_listing_shots.py --sources ke,lianjia --esf-limit 2 --xf-limit 2 --workers 1
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import io
import json
import random
import re
import sqlite3
import sys
import time
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from PIL import Image, features
from common import DATA, RAW, ROOT, UA_MOBILE, WORK, now_iso

DB = DATA / "zz_property.sqlite3"
SHOT_DIR = RAW / "screenshots"
OUT_DIR = SHOT_DIR / "compressed"
MANIFEST = DATA / "web" / "listing_screenshots.json"
BLOCKED_LOG = WORK / "logs" / "listing_screenshots_blocked.json"
SUMMARY_LOG = WORK / "logs" / "listing_screenshots_capture_summary.json"
DEBUG_DIR = WORK / "shot_debug"
CHROME = Path(r"/usr/bin/chromium")
UA_M = UA_MOBILE
VIEWPORT = {"width": 412, "height": 900}
DISTRICT_ORDER = [
    "金水区", "二七区", "中原区", "管城回族区", "惠济区", "郑东新区", "高新区", "经开区",
    "航空港区", "上街区", "新郑市", "荥阳市", "中牟县", "新密市", "巩义市", "登封市",
]
SOURCE_LABEL = {"ke": "贝壳", "lianjia": "链家", "fang": "房天下", "anjuke": "安居客"}


def norm_text(value) -> str:
    return re.sub(r"\s+", "", str(value or ""))


def trim_num(value) -> str:
    if value is None:
        return ""
    num = float(value)
    if abs(num - round(num)) < 1e-9:
        return str(int(round(num)))
    return ("%.2f" % num).rstrip("0").rstrip(".")


def atomic_write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def load_manifest() -> dict[str, dict]:
    if not MANIFEST.exists():
        return {}
    try:
        data = json.loads(MANIFEST.read_text(encoding="utf-8"))
    except Exception:
        return {}
    items = data.get("items", data) if isinstance(data, dict) else data
    out: dict[str, dict] = {}
    if isinstance(items, list):
        for item in items:
            if isinstance(item, dict) and item.get("key"):
                out[item["key"]] = item
    elif isinstance(items, dict):
        for key, item in items.items():
            if isinstance(item, dict):
                item.setdefault("key", key)
                out[key] = item
    return out


def save_manifest(entries: dict[str, dict]) -> None:
    items = [entries[k] for k in sorted(entries)]
    atomic_write_json(MANIFEST, {
        "updated_at": now_iso(),
        "count": len(items),
        "policy": "来源页首屏实拍截图（412x900 移动端）压缩为 WebP；其余图片仍为本地档案图",
        "quality": 76,
        "items": items,
    })


def load_blocked() -> list[dict]:
    if not BLOCKED_LOG.exists():
        return []
    try:
        return json.loads(BLOCKED_LOG.read_text(encoding="utf-8"))
    except Exception:
        return []


def db_rows() -> dict[str, dict]:
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    rows = {}
    for r in con.execute(
        "SELECT source,source_id,title,url,district_name,community_name,total_price_wan,"
        "unit_price_yuan_sqm,property_type,house_age FROM listings WHERE url IS NOT NULL"
    ):
        if r["source_id"] is None:
            continue
        rows[f"{r['source']}:{r['source_id']}"] = dict(r)
    con.close()
    return rows


def compress_image(img: Image.Image, quality: int) -> bytes:
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "WEBP", quality=quality, method=4)
    return buf.getvalue()


def import_existing_pngs(manifest: dict[str, dict], quality: int, force: bool = False) -> int:
    """Compress the 120 archived Fang detail PNGs into WebP and register them."""
    rows = db_rows()
    shot_manifest = {}
    sm_path = WORK / "logs" / "screenshot_manifest.json"
    if sm_path.exists():
        try:
            for item in json.loads(sm_path.read_text(encoding="utf-8")):
                shot_manifest[item.get("file", "")] = item
        except Exception:
            pass
    added = 0
    for png in sorted(SHOT_DIR.glob("detail_fang_*.png")):
        sid = png.stem.replace("detail_fang_", "")
        key = f"fang:{sid}"
        row = rows.get(key)
        if not row:
            print("SKIP existing PNG not in DB:", png.name, flush=True)
            continue
        if key in manifest and manifest[key].get("status") == "ok" and not force:
            continue
        out_file = f"fang_{sid}.webp"
        out_path = OUT_DIR / out_file
        with Image.open(png) as im:
            width, height = im.size
            data = compress_image(im, quality)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(data)
        sm = shot_manifest.get(png.name, {})
        manifest[key] = {
            "key": key, "source": "fang", "source_id": sid, "property_type": row["property_type"],
            "kind": "detail", "title": row["title"], "community": row["community_name"],
            "district": row["district_name"], "total_price_wan": row["total_price_wan"],
            "page_url": sm.get("url_original") or row["url"],
            "final_url": sm.get("url_original") or row["url"],
            "page_title": sm.get("title", ""), "file": out_file,
            "url": f"/screenshots/compressed/{out_file}", "width": width, "height": height,
            "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(),
            "captured_at": sm.get("captured_at") or datetime.fromtimestamp(png.stat().st_mtime).astimezone().isoformat(timespec="seconds"),
            "origin": "archive_png_compressed", "source_png": f"raw/screenshots/{png.name}",
            "status": "ok", "quality": quality,
        }
        added += 1
        if added % 20 == 0:
            print(f"COMPRESSED existing PNG {added}", flush=True)
    if added:
        save_manifest(manifest)
    return added


def page_url_for(row: dict) -> str:
    source, sid, ptype = row["source"], row["source_id"], row["property_type"]
    if source == "anjuke" and ptype == "ershoufang":
        return f"https://m.anjuke.com/zz/sale/{sid}/"
    if source == "anjuke" and ptype == "xinfang":
        return f"https://m.anjuke.com/zz/loupan/{sid}/"
    if source == "fang" and ptype == "ershoufang":
        return row["url"]
    if source == "fang" and ptype == "xinfang":
        return f"https://m.fang.com/xf/zz/{sid}.htm"
    if source == "ke" and ptype == "ershoufang":
        return f"https://m.ke.com/zz/ershoufang/{sid}.html"
    if source == "lianjia" and ptype == "ershoufang":
        return f"https://m.lianjia.com/zz/ershoufang/{sid}.html"
    return row["url"]


def select_esf(source: str, limit: int, manifest: dict[str, dict], force: bool) -> list[dict]:
    if limit <= 0:
        return []
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    data = [dict(r) for r in con.execute(
        """WITH lc AS (SELECT location_key, COUNT(*) c FROM listing_points GROUP BY location_key)
           SELECT l.source,l.source_id,l.title,l.url,l.district_name,l.community_name,
                  l.total_price_wan,l.unit_price_yuan_sqm,l.house_age,l.property_type,
                  p.location_key, COALESCE(lc.c,0) loc_count
           FROM listings l JOIN listing_points p ON p.source=l.source AND p.source_id=l.source_id
           LEFT JOIN lc ON lc.location_key=p.location_key
           WHERE l.source=? AND l.property_type='ershoufang'
             AND l.url IS NOT NULL AND l.total_price_wan IS NOT NULL AND p.location_key IS NOT NULL""",
        (source,)
    )]
    con.close()
    groups: dict[str, dict[str, list[dict]]] = defaultdict(lambda: defaultdict(list))
    for r in data:
        key = f"{r['source']}:{r['source_id']}"
        if not force and key in manifest and manifest[key].get("status") == "ok":
            continue
        groups[r["district_name"] or "未标注"][r["location_key"]].append(r)
    districts = [d for d in DISTRICT_ORDER if d in groups] + [d for d in groups if d not in DISTRICT_ORDER]
    for d in districts:
        for loc in groups[d]:
            groups[d][loc].sort(key=lambda r: (-(r["unit_price_yuan_sqm"] or 0), str(r["source_id"])))
    locs = {d: sorted(groups[d].items(), key=lambda kv: (-kv[1][0]["loc_count"], -(kv[1][0]["unit_price_yuan_sqm"] or 0), kv[0])) for d in districts}
    out: list[dict] = []
    max_depth = max((len(v) for d in districts for _, v in locs[d]), default=0)
    for depth in range(max_depth):
        for d in districts:
            for loc, items in locs[d]:
                if depth < len(items):
                    r = items[depth]
                    r["key"] = f"{r['source']}:{r['source_id']}"
                    r["page_url"] = page_url_for(r)
                    out.append(r)
                    if len(out) >= limit:
                        return out
    return out


def select_xf(source: str, limit: int, manifest: dict[str, dict], force: bool) -> list[dict]:
    if limit <= 0:
        return []
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    data = [dict(r) for r in con.execute(
        """SELECT source,source_id,title,url,district_name,community_name,total_price_wan,
                  unit_price_yuan_sqm,house_age,property_type
           FROM listings WHERE source=? AND property_type='xinfang' AND url IS NOT NULL""",
        (source,)
    )]
    con.close()
    groups: dict[str, list[dict]] = defaultdict(list)
    for r in data:
        key = f"{r['source']}:{r['source_id']}"
        if not force and key in manifest and manifest[key].get("status") == "ok":
            continue
        groups[r["district_name"] or "未标注"].append(r)
    districts = [d for d in DISTRICT_ORDER if d in groups] + [d for d in groups if d not in DISTRICT_ORDER]
    for d in districts:
        groups[d].sort(key=lambda r: (-(r["unit_price_yuan_sqm"] or 0), str(r["source_id"])))
    out: list[dict] = []
    depth = 0
    while len(out) < limit:
        added = False
        for d in districts:
            if depth < len(groups[d]):
                r = groups[d][depth]
                r["key"] = f"{r['source']}:{r['source_id']}"
                r["page_url"] = page_url_for(r)
                r["loc_count"] = 1
                out.append(r)
                added = True
                if len(out) >= limit:
                    break
        if not added:
            break
        depth += 1
    return out


def detect_block(final_url: str, title: str, text: str) -> str:
    low = final_url.lower()
    if any(x in low for x in ("captcha", "antibot", "verifycode", "callback.58.com")):
        return "captcha_or_antibot_redirect"
    head = (title or "") + " " + (text or "")[:500]
    if "CAPTCHA" in (title or "") or "人机验证" in head or "请输入验证码" in head or "访问过于频繁" in head or "请完成验证" in head:
        return "verification_page"
    return ""


def verify_page(row: dict, final_url: str, text: str) -> dict:
    body = norm_text(text)
    url_ok = str(row["source_id"]) in final_url
    candidates = []
    for value, size in ((row.get("title"), 10), (row.get("title"), 6), (row.get("community_name"), 6), (row.get("community_name"), 4)):
        s = norm_text(value)
        if s and len(s) >= 3:
            candidates.append(s[:size] if size < len(s) else s)
    title_hit = any(c and c in body for c in candidates)
    price_hit = True
    if row["property_type"] == "ershoufang" and row.get("total_price_wan") is not None:
        price = trim_num(row["total_price_wan"])
        price_hit = (price + "万") in body or (price + "万元") in body
    return {"url_ok": url_ok, "title_hit": title_hit, "price_hit": price_hit, "ok": url_ok and title_hit}


async def wait_for_main_image(page) -> bool:
    try:
        await page.wait_for_function(
            """() => [...document.images].some(i => i.complete && i.naturalWidth >= 250 &&
                   i.getBoundingClientRect().top >= 50 && i.getBoundingClientRect().top < 720)""",
            timeout=7000,
        )
        return True
    except Exception:
        return False


async def capture_one(browser, row: dict, quality: int, debug: bool = False) -> dict:
    key = row["key"]
    started = time.time()
    context = await browser.new_context(
        viewport=VIEWPORT, locale="zh-CN", timezone_id="Asia/Shanghai", user_agent=UA_M,
        is_mobile=True, has_touch=True, device_scale_factor=1,
        extra_http_headers={"Accept-Language": "zh-CN,zh;q=0.9"},
    )
    page = await context.new_page()
    result: dict = {"key": key, "source": row["source"], "source_id": row["source_id"],
                    "property_type": row["property_type"], "page_url": row["page_url"], "status": "error"}
    try:
        resp = await page.goto(row["page_url"], wait_until="domcontentloaded", timeout=45000)
        await page.wait_for_timeout(1500)
        final_url = page.url
        title = await page.title()
        text = await page.locator("body").inner_text()
        block = detect_block(final_url, title, text)
        if block:
            result.update({"status": "blocked", "reason": block, "final_url": final_url,
                           "page_title": title[:120], "ms": round((time.time() - started) * 1000)})
            return result
        if row["property_type"] == "ershoufang":
            await wait_for_main_image(page)
        await page.wait_for_timeout(650)
        text = await page.locator("body").inner_text()
        verify = verify_page(row, final_url, text)
        if not verify["ok"]:
            result.update({"status": "verify_failed", "final_url": final_url, "page_title": title[:120],
                           "verify": verify, "ms": round((time.time() - started) * 1000)})
            if debug:
                DEBUG_DIR.mkdir(parents=True, exist_ok=True)
                await page.screenshot(path=str(DEBUG_DIR / f"failed_{row['source']}_{row['source_id']}.png"))
            return result
        png = await page.screenshot(type="png", full_page=False)
        with Image.open(io.BytesIO(png)) as im:
            width, height = im.size
            data = compress_image(im, quality)
        out_file = f"{row['source']}_{row['source_id']}.webp"
        out_path = OUT_DIR / out_file
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(data)
        http_status = resp.status if resp else None
        result = {
            "key": key, "source": row["source"], "source_id": row["source_id"],
            "property_type": row["property_type"], "kind": "detail",
            "title": row["title"], "community": row["community_name"], "district": row["district_name"],
            "total_price_wan": row.get("total_price_wan"), "unit_price_yuan_sqm": row.get("unit_price_yuan_sqm"),
            "page_url": row["page_url"], "final_url": final_url, "page_title": title[:200],
            "http_status": http_status, "file": out_file,
            "url": f"/screenshots/compressed/{out_file}", "width": width, "height": height,
            "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(),
            "captured_at": now_iso(), "origin": "live_capture", "status": "ok",
            "quality": quality, "verify": verify, "ms": round((time.time() - started) * 1000),
        }
        return result
    except Exception as exc:
        result.update({"status": "error", "error": str(exc)[:240], "ms": round((time.time() - started) * 1000)})
        return result
    finally:
        await context.close()


async def run_capture(args, manifest: dict[str, dict]) -> dict:
    from playwright.async_api import async_playwright

    plan_by_source: dict[str, list[dict]] = {}
    for source in args.sources:
        esf = select_esf(source, args.esf_limit, manifest, args.force)
        if args.sources_only == "xinfang":
            esf = []
        xf = select_xf(source, args.xf_limit, manifest, args.force)
        if args.sources_only == "ershoufang":
            xf = []
        plan_by_source[source] = esf + xf
        print(f"PLAN {source}: ershoufang={len(esf)} xinfang={len(xf)}", flush=True)
    if args.dry_run:
        return {"dry_run": True, "plan": {k: [{"key": r["key"], "page_url": r["page_url"]} for r in v] for k, v in plan_by_source.items()}}
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    blocked_log = load_blocked()
    summary = {"started_at": now_iso(), "sources": {}, "args": {k: getattr(args, k) for k in ("sources", "esf_limit", "xf_limit", "workers", "quality", "max_blocked", "max_failed")}}
    chrome = str(CHROME) if CHROME.exists() else None
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True, executable_path=chrome, args=["--disable-blink-features=AutomationControlled"])
        try:
            for source in args.sources:
                plan = plan_by_source.get(source, [])
                if not plan:
                    continue
                stats = {"planned": len(plan), "ok": 0, "blocked": 0, "verify_failed": 0, "error": 0, "aborted": ""}
                consecutive_blocked = 0
                consecutive_failed = 0
                for start in range(0, len(plan), max(1, args.workers)):
                    chunk = plan[start:start + max(1, args.workers)]
                    results = await asyncio.gather(*[capture_one(browser, r, args.quality, args.debug) for r in chunk])
                    for res in results:
                        st = res.get("status")
                        if st == "ok":
                            manifest[res["key"]] = res
                            stats["ok"] += 1
                            consecutive_blocked = 0
                            consecutive_failed = 0
                            print(f"OK {res['key']} {res['bytes']}B {res.get('ms')}ms {res['file']}", flush=True)
                        elif st == "blocked":
                            stats["blocked"] += 1
                            consecutive_blocked += 1
                            consecutive_failed = 0
                            blocked_log.append({"key": res["key"], "source": res["source"], "page_url": res["page_url"],
                                                "final_url": res.get("final_url"), "page_title": res.get("page_title"),
                                                "reason": res.get("reason"), "attempted_at": now_iso()})
                            print(f"BLOCKED {res['key']} {res.get('reason')} -> {str(res.get('final_url'))[:90]}", flush=True)
                        elif st == "verify_failed":
                            stats["verify_failed"] += 1
                            consecutive_failed += 1
                            consecutive_blocked = 0
                            print(f"VERIFY_FAILED {res['key']} {res.get('verify')} title={str(res.get('page_title'))[:50]}", flush=True)
                        else:
                            stats["error"] += 1
                            consecutive_failed += 1
                            consecutive_blocked = 0
                            print(f"ERROR {res['key']} {res.get('error')}", flush=True)
                    save_manifest(manifest)
                    atomic_write_json(BLOCKED_LOG, blocked_log)
                    if consecutive_blocked >= args.max_blocked:
                        stats["aborted"] = f"blocked x{consecutive_blocked}"
                        break
                    if consecutive_failed >= args.max_failed:
                        stats["aborted"] = f"failed x{consecutive_failed}"
                        break
                    await asyncio.sleep(random.uniform(0.35, 0.8))
                summary["sources"][source] = stats
                print(f"SOURCE {source}: {stats}", flush=True)
        finally:
            await browser.close()
    summary["finished_at"] = now_iso()
    summary["manifest_count"] = len(manifest)
    atomic_write_json(SUMMARY_LOG, summary)
    atomic_write_json(BLOCKED_LOG, blocked_log)
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Capture and compress real source-page screenshots for listings.")
    parser.add_argument("--sources", default="fang,anjuke", help="comma separated: fang,anjuke,ke,lianjia")
    parser.add_argument("--esf-limit", type=int, default=0, help="max new ershoufang captures per source")
    parser.add_argument("--xf-limit", type=int, default=0, help="max new xinfang captures per source")
    parser.add_argument("--sources-only", choices=["ershoufang", "xinfang"], default="", help="restrict property type")
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--quality", type=int, default=76, help="WebP quality (default 76)")
    parser.add_argument("--max-blocked", type=int, default=3, help="abort a source after N consecutive blocked pages")
    parser.add_argument("--max-failed", type=int, default=5, help="abort a source after N consecutive failed pages")
    parser.add_argument("--compress-existing", action="store_true", help="compress the 120 archived Fang detail PNGs and register them")
    parser.add_argument("--force", action="store_true", help="recapture keys already present in the manifest")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--debug", action="store_true")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    if not features.check("webp"):
        raise SystemExit("Pillow WebP support is required")
    args.sources = [s.strip() for s in args.sources.split(",") if s.strip() in SOURCE_LABEL]
    manifest = load_manifest()
    print(f"manifest before: {len(manifest)}", flush=True)
    if args.compress_existing:
        added = import_existing_pngs(manifest, args.quality, force=args.force)
        print(f"compressed existing PNGs added: {added}", flush=True)
    if args.esf_limit or args.xf_limit or args.dry_run:
        summary = asyncio.run(run_capture(args, manifest))
        if args.dry_run:
            print(json.dumps(summary, ensure_ascii=False)[:4000])
        else:
            save_manifest(manifest)
            print("SUMMARY", json.dumps(summary, ensure_ascii=False), flush=True)
    print(f"manifest after: {len(manifest)}", flush=True)


if __name__ == "__main__":
    main()

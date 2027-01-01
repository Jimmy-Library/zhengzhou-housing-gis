# -*- coding: utf-8 -*-
"""Crawl Beike / Lianjia community (xiaoqu) pages for community coordinates.

List cards have no coordinates; each has a community_id.  The community page
https://zz.ke.com/xiaoqu/<id>/ (or zz.lianjia.com) embeds
`resblockPosition:'lng,lat'` (BD-09) plus 楼栋总数/房屋总数/建筑年代/建筑类型/地址.
We convert to WGS84 and store one community_geo row per community (no building coords —
those only exist on Fang xiaoqu pages, see crawl_fang_xiaoqu.py).

Priority: communities with more listings first (--min-listings, default 5 covers ~95%).
Login state: work/login/state_ke.json / state_lianjia.json (same as the listing crawlers).
Run sequentially after the listing crawl to avoid concurrent risk control:
  python -X utf8 scripts/crawl_community_xiaoqu.py --source ke --min-listings 5
  python -X utf8 scripts/crawl_community_xiaoqu.py --source lianjia --min-listings 5
"""
from __future__ import annotations

import argparse
import gzip
import json
import random
import re
import sqlite3
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any

import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "work" / "db" / "geo_communities.sqlite3"
LOGS = ROOT / "work" / "logs"
TZ = timezone(timedelta(hours=8))
SITES = {
    "ke": {"domain": "https://zz.ke.com", "state": ROOT / "work" / "login" / "state_ke.json", "raw": ROOT / "work" / "geodata" / "raw" / "ke" / "xiaoqu"},
    "lianjia": {"domain": "https://zz.lianjia.com", "state": ROOT / "work" / "login" / "state_lianjia.json", "raw": ROOT / "work" / "geodata" / "raw" / "lianjia" / "xiaoqu"},
}
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept-Language": "zh-CN,zh;q=0.9",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}

from crawl_fang_details import bd09_to_wgs84  # noqa: E402


def now_iso() -> str:
    return datetime.now(TZ).isoformat(timespec="seconds")


def init_db() -> sqlite3.Connection:
    DB.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB, timeout=30)
    con.executescript(
        """
        CREATE TABLE IF NOT EXISTS community_geo (
            key TEXT PRIMARY KEY, source TEXT NOT NULL, community_id TEXT, name TEXT, district TEXT,
            business_area TEXT, address TEXT, bd09_lng REAL, bd09_lat REAL, wgs84_lng REAL, wgs84_lat REAL,
            building_count INTEGER, map_building_count INTEGER, house_amount INTEGER, build_year INTEGER,
            building_type TEXT, avg_price INTEGER, url TEXT, raw_path TEXT, fetched_at TEXT
        );
        CREATE TABLE IF NOT EXISTS building_geo (
            community_key TEXT NOT NULL, seq INTEGER NOT NULL, name TEXT, dong_id TEXT, floors INTEGER,
            build_year INTEGER, building_type TEXT, bd09_lng REAL, bd09_lat REAL, wgs84_lng REAL, wgs84_lat REAL,
            source TEXT, PRIMARY KEY (community_key, seq)
        );
        """
    )
    con.commit()
    return con


def load_session(state: Path) -> requests.Session:
    st = json.loads(state.read_text(encoding="utf-8"))
    s = requests.Session()
    for c in st.get("cookies", []):
        s.cookies.set(c["name"], c["value"], domain=c["domain"], path=c.get("path", "/"))
    return s


def site_communities(source: str, min_listings: int) -> list[dict[str, Any]]:
    con = sqlite3.connect(ROOT / "work" / "db" / f"{source}.sqlite3")
    rows = con.execute(
        "SELECT community_id, community_name, district_name, business_area, COUNT(*) n FROM listings WHERE community_id IS NOT NULL AND community_id!='' GROUP BY community_id, community_name, district_name, business_area"
    ).fetchall()
    con.close()
    groups: dict[str, dict[str, Any]] = {}
    names: dict[str, Counter] = defaultdict(Counter)
    areas: dict[str, Counter] = defaultdict(Counter)
    districts: dict[str, Counter] = defaultdict(Counter)
    counts: dict[str, int] = Counter()
    for cid, cname, district, area, n in rows:
        cid = str(cid)
        counts[cid] += n
        if cname:
            names[cid][cname] += n
        if district:
            districts[cid][district] += n
        if area:
            areas[cid][area] += n
    for cid, n in counts.items():
        if n < min_listings:
            continue
        groups[cid] = {
            "community_id": cid,
            "listing_count": n,
            "name": names[cid].most_common(1)[0][0] if names[cid] else "",
            "district": districts[cid].most_common(1)[0][0] if districts[cid] else "",
            "business_area": areas[cid].most_common(1)[0][0] if areas[cid] else "",
        }
    return sorted(groups.values(), key=lambda x: -x["listing_count"])


def parse_page(html: str, cid: str, item: dict[str, Any], source: str, domain: str) -> dict[str, Any] | None:
    soup = BeautifulSoup(html, "lxml")
    txt = re.sub(r"\s+", " ", soup.get_text(" ", strip=True))
    m = re.search(r"resblockPosition['\"]?\s*:\s*['\"]([\d.]+)\s*,\s*([\d.]+)['\"]", html)
    if not m:
        m = re.search(r"resblockPosition\s*:\s*'([\d.]+)\s*,\s*([\d.]+)'", html)
    if not m:
        return None
    bd_lng, bd_lat = float(m.group(1)), float(m.group(2))
    if not bd_lng or not bd_lat:
        return None
    wlng, wlat = bd09_to_wgs84(bd_lng, bd_lat)
    h1 = soup.select_one("h1")
    name = (h1.get_text(" ", strip=True) if h1 else "").strip() or item.get("name") or ""
    if not name:
        return None

    def grab(pat: str, text: str = txt) -> str | None:
        mm = re.search(pat, text)
        return mm.group(1).strip() if mm else None

    building_count = grab(r"buildingCount['\"]?\s*:\s*['\"]?(\d+)", html) or grab(r"楼栋总数\s*(\d+)\s*栋")
    house_amount = grab(r"houseAmount['\"]?\s*:\s*['\"]?(\d+)", html) or grab(r"房屋总数\s*(\d+)\s*户")
    build_year = grab(r"建筑年代[^\d]{0,8}(\d{4})")
    building_type = grab(r"建筑类型\s*([^\s<，,]+)")
    address = grab(r"\"address\"\s*:\s*\"([^\"]+)\"", html) or grab(r"(?:小区地址|地址)[：:]\s*([^\s<]+)")
    if address and "\\u" in address:
        try:
            address = json.loads('"' + address.replace('"', '\\"') + '"')
        except Exception:
            pass
    district = item.get("district") or ""
    business_area = item.get("business_area") or ""
    return {
        "key": f"{source}:{cid}", "source": source, "community_id": cid, "name": name,
        "district": district, "business_area": business_area, "address": address,
        "bd09_lng": bd_lng, "bd09_lat": bd_lat, "wgs84_lng": wlng, "wgs84_lat": wlat,
        "building_count": int(building_count) if building_count and building_count.isdigit() else None,
        "map_building_count": 0,
        "house_amount": int(house_amount) if house_amount and house_amount.isdigit() else None,
        "build_year": int(build_year) if build_year and build_year.isdigit() else None,
        "building_type": building_type,
        "avg_price": None,
        "url": f"{domain}/xiaoqu/{cid}/",
    }


def save(con: sqlite3.Connection, rec: dict[str, Any], raw_path: str) -> None:
    con.execute(
        """INSERT OR REPLACE INTO community_geo
        (key,source,community_id,name,district,business_area,address,bd09_lng,bd09_lat,wgs84_lng,wgs84_lat,
         building_count,map_building_count,house_amount,build_year,building_type,avg_price,url,raw_path,fetched_at)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            rec["key"], rec["source"], rec["community_id"], rec["name"], rec["district"], rec["business_area"], rec["address"],
            rec["bd09_lng"], rec["bd09_lat"], rec["wgs84_lng"], rec["wgs84_lat"], rec["building_count"], 0,
            rec["house_amount"], rec["build_year"], rec["building_type"], None, rec["url"], raw_path, now_iso(),
        ),
    )
    con.commit()


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default="ke", choices=["ke", "lianjia", "both"])
    ap.add_argument("--min-listings", type=int, default=5)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--delay", type=float, default=1.4)
    ap.add_argument("--pause-every", type=int, default=300)
    ap.add_argument("--pause-seconds", type=float, default=30)
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()

    con = init_db()
    sources = ["ke", "lianjia"] if args.source == "both" else [args.source]
    for source in sources:
        cfg = SITES[source]
        if not cfg["state"].exists():
            print(f"[{source}] missing login state {cfg['state']}; skipping", flush=True)
            continue
        s = load_session(cfg["state"])
        domain = cfg["domain"]
        try:
            r = s.get(f"{domain}/ershoufang/", headers=HEADERS, timeout=30, allow_redirects=True)
            if "clogin" in r.url or "/login" in r.url:
                print(f"[{source}] login expired; run work/login/login_helper.py --site {source} first", flush=True)
                continue
            print(f"[{source}] login OK | page={len(r.text)}", flush=True)
        except Exception as e:
            print(f"[{source}] login check failed: {str(e)[:120]}", flush=True)
            continue

        items = site_communities(source, args.min_listings)
        if args.limit:
            items = items[: args.limit]
        manifest_path = LOGS / f"manifest_community_xiaoqu_{source}.json"
        manifest: dict[str, Any] = {"source": source, "min_listings": args.min_listings, "started_at": now_iso(), "total": len(items), "ok": 0, "failed": 0, "skipped": 0, "failed_ids": []}
        raw_dir: Path = cfg["raw"]
        raw_dir.mkdir(parents=True, exist_ok=True)
        print(f"[{source}] communities to fetch: {len(items)} (>= {args.min_listings} listings)", flush=True)
        t0 = time.time()
        req = 0
        block_retries = 0
        for i, item in enumerate(items, 1):
            cid = item["community_id"]
            key = f"{source}:{cid}"
            rawp = raw_dir / f"{cid}.html.gz"
            if not args.force:
                exists = con.execute("SELECT 1 FROM community_geo WHERE key=? AND wgs84_lng IS NOT NULL", (key,)).fetchone()
                if exists:
                    manifest["skipped"] += 1
                    continue
            html = ""
            if rawp.exists() and not args.force:
                try:
                    with gzip.open(rawp, "rt", encoding="utf-8", errors="ignore") as fh:
                        html = fh.read()
                except Exception:
                    html = ""
            if not html:
                while True:
                    try:
                        resp = s.get(f"{domain}/xiaoqu/{cid}/", headers={**HEADERS, "Referer": f"{domain}/ershoufang/"}, timeout=30, allow_redirects=True)
                        body = resp.text
                        title = ""
                        try:
                            title = (BeautifulSoup(body[:40000], "lxml").title.get_text(" ", strip=True) if BeautifulSoup(body[:40000], "lxml").title else "")
                        except Exception:
                            pass
                        if "clogin" in resp.url or resp.url.endswith("/login") or title.strip() == "登录":
                            print(f"[{source}] LOGIN_EXPIRED at {cid}; stopping", flush=True)
                            manifest["stopped_reason"] = "LOGIN_EXPIRED"
                            break
                        if ("hip.ke.com" in resp.url or "hip.lianjia.com" in resp.url) or title.strip() in ("验证码", "Forbidden"):
                            raise RuntimeError(f"risk control: {title!r}")
                        if resp.status_code != 200 or len(body) < 5000:
                            raise RuntimeError(f"HTTP {resp.status_code} len {len(body)}")
                        html = body
                        with gzip.open(rawp, "wt", encoding="utf-8") as fh:
                            fh.write(html)
                        break
                    except RuntimeError as e:
                        if "risk control" in str(e) and block_retries < 3:
                            block_retries += 1
                            print(f"[{source}] risk control at {cid}; cooldown 900s ({block_retries}/3)", flush=True)
                            time.sleep(900)
                            continue
                        manifest["failed"] += 1
                        manifest["failed_ids"].append({"id": cid, "error": str(e)[:120]})
                        print(f"  [{i}/{len(items)}] {cid} FAILED {str(e)[:80]}", flush=True)
                        html = ""
                        break
                    except Exception as e:
                        manifest["failed"] += 1
                        manifest["failed_ids"].append({"id": cid, "error": str(e)[:120]})
                        print(f"  [{i}/{len(items)}] {cid} FAILED {type(e).__name__}: {str(e)[:80]}", flush=True)
                        html = ""
                        break
                req += 1
                time.sleep(max(0.0, args.delay + random.uniform(0, 0.25)))
                if args.pause_every and req % args.pause_every == 0:
                    time.sleep(args.pause_seconds)
            if not html:
                if manifest.get("stopped_reason"):
                    break
                continue
            try:
                rec = parse_page(html, cid, item, source, domain)
            except Exception as e:
                rec = None
                manifest["failed"] += 1
                manifest["failed_ids"].append({"id": cid, "error": f"parse: {str(e)[:100]}"})
            if not rec:
                manifest["failed"] += 1
                if not any(x["id"] == cid for x in manifest["failed_ids"]):
                    manifest["failed_ids"].append({"id": cid, "error": "no resblockPosition/name"})
                continue
            save(con, rec, str(rawp.relative_to(ROOT)).replace("\\", "/"))
            manifest["ok"] += 1
            if i % 25 == 0 or i == len(items):
                manifest["elapsed_s"] = round(time.time() - t0, 1)
                manifest["updated_at"] = now_iso()
                manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
                print(f"  [{source} {i}/{len(items)}] {rec['name']} | {rec['district']} | ok={manifest['ok']} fail={manifest['failed']} skip={manifest['skipped']} | {manifest['elapsed_s']/60:.1f}m", flush=True)
        manifest["elapsed_s"] = round(time.time() - t0, 1)
        manifest["finished_at"] = now_iso()
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"[{source}] DONE ok={manifest['ok']} failed={manifest['failed']} skipped={manifest['skipped']} elapsed={manifest['elapsed_s']/60:.1f}m", flush=True)


if __name__ == "__main__":
    main()

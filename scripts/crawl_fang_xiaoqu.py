# -*- coding: utf-8 -*-
"""Crawl Fang mobile community (xiaoqu) pages + building points API.

Two endpoints per community:
  1) https://m.fang.com/xiaoqu/zz/<xqid>.html
     name / district / business_area / address / building_count / house_amount / build_year /
     building_type / avg_price, plus a Baidu static map with up to 15 labeled building markers.
  2) https://m.fang.com/ditu/getloudongpoints/zz/<xqid>
     JSON with ALL buildings: dongname, dongid, buildage, BuildCategory, floor,
     baidu_coord_x / baidu_coord_y (BD-09; 0 = missing), community center + border.
     This is the authoritative source for building-level coordinates.

Building coordinates are BD-09 -> WGS84 and stored in work/db/geo_communities.sqlite3
(community_geo + building_geo).  Listings keep no building number in their list cards,
so build_dataset.py assigns each listing to a building using 总层数/建成年份/建筑类型
(+ explicit "N号楼" in title when present) and marks it as inferred.

Output:
  work/db/geo_communities.sqlite3             community_geo / building_geo
  work/geodata/raw/fang/xiaoqu/<id>.html.gz   raw community page (resume cache)
  work/geodata/raw/fang/xiaoqu/<id>.loudong.json  raw building API response
  work/logs/manifest_fang_xiaoqu.json         progress
Run: python -X utf8 scripts/crawl_fang_xiaoqu.py [--limit N] [--delay 0.9] [--ids 1,2]
"""
from __future__ import annotations

import argparse
import glob
import gzip
import json
import random
import re
import sqlite3
import sys
import time
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[1]
RAW_DETAILS = ROOT / "raw" / "fang" / "details"
OUT_DIR = ROOT / "work" / "geodata" / "raw" / "fang" / "xiaoqu"
DB = ROOT / "work" / "db" / "geo_communities.sqlite3"
MANIFEST = ROOT / "work" / "logs" / "manifest_fang_xiaoqu.json"
TZ = timezone(timedelta(hours=8))
PAGE_URL = "https://m.fang.com/xiaoqu/zz/{}.html"
LOUDONG_URL = "https://m.fang.com/ditu/getloudongpoints/zz/{}"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 16_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/16.0 Mobile/15E148 Safari/604.1",
    "Accept-Language": "zh-CN,zh;q=0.9",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}
DISTRICT_MAP = {
    "二七": "二七区", "金水": "金水区", "中原": "中原区", "管城": "管城回族区", "管城回族": "管城回族区",
    "惠济": "惠济区", "上街": "上街区", "郑东新区": "郑东新区", "郑东": "郑东新区", "高新": "高新区",
    "经开": "经开区", "航空港": "航空港区", "航空港区": "航空港区", "中牟": "中牟县", "新郑": "新郑市",
    "荥阳": "荥阳市", "新密": "新密市", "登封": "登封市", "巩义": "巩义市",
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
            key TEXT PRIMARY KEY,
            source TEXT NOT NULL,
            community_id TEXT,
            name TEXT,
            district TEXT,
            business_area TEXT,
            address TEXT,
            bd09_lng REAL, bd09_lat REAL,
            wgs84_lng REAL, wgs84_lat REAL,
            building_count INTEGER,
            map_building_count INTEGER,
            house_amount INTEGER,
            build_year INTEGER,
            building_type TEXT,
            avg_price INTEGER,
            url TEXT,
            raw_path TEXT,
            fetched_at TEXT
        );
        CREATE TABLE IF NOT EXISTS building_geo (
            community_key TEXT NOT NULL,
            seq INTEGER NOT NULL,
            name TEXT,
            dong_id TEXT,
            floors INTEGER,
            build_year INTEGER,
            building_type TEXT,
            bd09_lng REAL, bd09_lat REAL,
            wgs84_lng REAL, wgs84_lat REAL,
            source TEXT,
            PRIMARY KEY (community_key, seq)
        );
        CREATE INDEX IF NOT EXISTS idx_building_community ON building_geo(community_key);
        CREATE INDEX IF NOT EXISTS idx_community_name ON community_geo(name);
        """
    )
    con.commit()
    return con


def discover_ids() -> list[str]:
    ids: set[str] = set()
    for f in glob.glob(str(RAW_DETAILS / "*.html.gz")):
        try:
            with gzip.open(f, "rt", encoding="utf-8", errors="ignore") as fh:
                h = fh.read()
        except Exception:
            continue
        ids.update(re.findall(r"xiaoqu/zz/(\d+)\.html", h))
    return sorted(ids, key=lambda x: int(x) if x.isdigit() else 0)


def parse_page(html: str, xqid: str) -> dict[str, Any] | None:
    soup = BeautifulSoup(html, "lxml")
    h1 = soup.select_one("h1")
    name = (h1.get_text(" ", strip=True) if h1 else "").strip()
    txt = re.sub(r"\s+", " ", soup.get_text(" ", strip=True))

    def grab(pat: str) -> str | None:
        m = re.search(pat, txt)
        return m.group(1).strip() if m else None

    build_year = grab(r"建筑年代\s*(\d{4})")
    house_amount = grab(r"房屋总数\s*(\d+)\s*户")
    building_count = grab(r"楼栋总数\s*(\d+)\s*栋")
    building_type = grab(r"建筑类型\s*([^\s]+)")
    avg_price = grab(r"本月挂牌均价\s*(\d+)")
    district_short = None
    business_area = None
    m = re.search(r"区域\s*(\S+)\s+(\S+)\s+物业公司", txt)
    if m:
        district_short, business_area = m.group(1), m.group(2)
    address = grab(r"地址：\s*(.+?)\s*(?:交通综合评分|查看全部|周边配套|$)")
    if not address:
        address = grab(r"小区地址\s*([^\s]+)")

    center = None
    static_buildings: list[dict[str, Any]] = []
    for mm in re.finditer(r"(?:https?:)?//api\.map\.baidu\.com/staticimage/v2\?[^\"']+", html):
        u = mm.group(0).replace("&amp;", "&")
        if u.startswith("//"):
            u = "https:" + u
        q = parse_qs(urlparse(u).query)
        if "labels" not in q or "labelStyles" not in q:
            continue
        labels = [x for x in q["labels"][0].split("|") if x.strip()]
        styles = [x for x in q["labelStyles"][0].split("|") if x.strip()]
        for i, lab in enumerate(labels):
            parts = lab.split(",")
            if len(parts) < 2:
                continue
            try:
                lng, lat = float(parts[0]), float(parts[1])
            except ValueError:
                continue
            bname = styles[i].split(",")[0].strip() if i < len(styles) else f"{i + 1}号楼"
            if not bname:
                bname = f"{i + 1}号楼"
            wlng, wlat = bd09_to_wgs84(lng, lat)
            static_buildings.append({"name": bname, "bd09_lng": lng, "bd09_lat": lat, "wgs84_lng": wlng, "wgs84_lat": wlat, "source": "fang_xiaoqu_staticmap"})
        if "center" in q:
            try:
                c = q["center"][0].split(",")
                center = (float(c[0]), float(c[1]))
            except Exception:
                center = None
        break
    if center is None:
        mm = re.search(r"/staticimage/v2\?[^\"']*?markers=([\d.]+),([\d.]+)", html)
        if mm:
            center = (float(mm.group(1)), float(mm.group(2)))
    if center is None and static_buildings:
        center = (sum(b["bd09_lng"] for b in static_buildings) / len(static_buildings), sum(b["bd09_lat"] for b in static_buildings) / len(static_buildings))
    if center is None:
        return None
    wlng, wlat = bd09_to_wgs84(center[0], center[1])
    district = DISTRICT_MAP.get(district_short or "", district_short or "")
    return {
        "key": f"fang:{xqid}",
        "source": "fang",
        "community_id": xqid,
        "name": name,
        "district": district,
        "business_area": business_area,
        "address": address,
        "bd09_lng": center[0], "bd09_lat": center[1],
        "wgs84_lng": wlng, "wgs84_lat": wlat,
        "building_count": int(building_count) if building_count and building_count.isdigit() else None,
        "map_building_count": len(static_buildings),
        "house_amount": int(house_amount) if house_amount and house_amount.isdigit() else None,
        "build_year": int(build_year) if build_year and build_year.isdigit() else None,
        "building_type": building_type,
        "avg_price": int(avg_price) if avg_price and avg_price.isdigit() else None,
        "url": PAGE_URL.format(xqid),
        "static_buildings": static_buildings,
    }


def parse_loudong(js: dict[str, Any]) -> tuple[tuple[float, float] | None, list[dict[str, Any]]]:
    """Return (BD-09 center, buildings with valid coords) from getloudongpoints JSON."""
    center = None
    try:
        cx, cy = float(js.get("center_x") or 0), float(js.get("center_y") or 0)
        if cx and cy:
            center = (cx, cy)
    except Exception:
        center = None
    out: list[dict[str, Any]] = []
    for i, d in enumerate(js.get("data") or [], 1):
        try:
            x, y = float(d.get("baidu_coord_x") or 0), float(d.get("baidu_coord_y") or 0)
        except Exception:
            continue
        if not x or not y:
            continue

        def to_int(v: Any) -> int | None:
            try:
                s = str(v).strip()
                if not s or s in ("9999", "0"):
                    return None
                return int(float(s))
            except Exception:
                return None

        wlng, wlat = bd09_to_wgs84(x, y)
        out.append({
            "seq": len(out) + 1,
            "name": d.get("dongname") or d.get("simpledongname") or f"{i}号楼",
            "dong_id": str(d.get("dongid") or ""),
            "floors": to_int(d.get("floor")),
            "build_year": to_int(d.get("buildage")),
            "building_type": d.get("BuildCategory") or "",
            "bd09_lng": x, "bd09_lat": y, "wgs84_lng": wlng, "wgs84_lat": wlat,
            "source": "fang_loudong_api",
        })
    return center, out


def save(con: sqlite3.Connection, rec: dict[str, Any], raw_path: str) -> None:
    con.execute(
        """INSERT OR REPLACE INTO community_geo
        (key,source,community_id,name,district,business_area,address,bd09_lng,bd09_lat,wgs84_lng,wgs84_lat,
         building_count,map_building_count,house_amount,build_year,building_type,avg_price,url,raw_path,fetched_at)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            rec["key"], rec["source"], rec["community_id"], rec["name"], rec["district"], rec["business_area"], rec["address"],
            rec["bd09_lng"], rec["bd09_lat"], rec["wgs84_lng"], rec["wgs84_lat"], rec["building_count"], rec["map_building_count"],
            rec["house_amount"], rec["build_year"], rec["building_type"], rec["avg_price"], rec["url"], raw_path, now_iso(),
        ),
    )
    con.execute("DELETE FROM building_geo WHERE community_key=?", (rec["key"],))
    for b in rec["buildings"]:
        con.execute(
            """INSERT OR REPLACE INTO building_geo
            (community_key,seq,name,dong_id,floors,build_year,building_type,bd09_lng,bd09_lat,wgs84_lng,wgs84_lat,source)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
            (rec["key"], b["seq"], b["name"], b.get("dong_id"), b.get("floors"), b.get("build_year"), b.get("building_type"),
             b["bd09_lng"], b["bd09_lat"], b["wgs84_lng"], b["wgs84_lat"], b.get("source")),
        )
    con.commit()


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--ids", default="", help="comma separated xiaoqu ids")
    ap.add_argument("--delay", type=float, default=0.9)
    ap.add_argument("--pause-every", type=int, default=250)
    ap.add_argument("--pause-seconds", type=float, default=15)
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--no-loudong", action="store_true", help="skip the getloudongpoints API (debug only)")
    ap.add_argument("--part", default="", help="parallel shard, e.g. 1/2 = odd-indexed ids (index 1,3,5..) to halve wall time")
    ap.add_argument("--chunk", default="", help="contiguous shard k/n (0-based), e.g. 1/3 = middle third of ids")
    args = ap.parse_args()

    con = init_db()
    t0 = time.time()
    ids = [x.strip() for x in args.ids.split(",") if x.strip()] if args.ids else discover_ids()
    if args.part and "/" in args.part and not args.ids:
        k_s, n_s = args.part.split("/", 1)
        k, n = int(k_s), int(n_s)
        ids = ids[k::n]
    if args.chunk and "/" in args.chunk and not args.ids:
        k_s, n_s = args.chunk.split("/", 1)
        k, n = int(k_s), int(n_s)
        L = len(ids)
        ids = ids[k * L // n:(k + 1) * L // n]
    if args.limit:
        ids = ids[: args.limit]
    manifest: dict[str, Any] = {"started_at": now_iso(), "total": len(ids), "ok": 0, "failed": 0, "buildings": 0, "api_buildings": 0, "failed_ids": []}
    print(f"fang xiaoqu ids: {len(ids)} | delay={args.delay}s | db={DB.relative_to(ROOT)}", flush=True)

    s = requests.Session()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    req = 0
    for i, xqid in enumerate(ids, 1):
        rawp = OUT_DIR / f"{xqid}.html.gz"
        html = ""
        if rawp.exists() and not args.force:
            try:
                with gzip.open(rawp, "rt", encoding="utf-8", errors="ignore") as fh:
                    html = fh.read()
            except Exception:
                html = ""
        if not html:
            ok = False
            for attempt in range(1, 4):
                try:
                    r = s.get(PAGE_URL.format(xqid), headers=HEADERS, timeout=30, allow_redirects=True)
                    if r.status_code != 200 or len(r.text) < 3000:
                        raise RuntimeError(f"HTTP {r.status_code} len {len(r.text)}")
                    html = r.text
                    with gzip.open(rawp, "wt", encoding="utf-8") as fh:
                        fh.write(html)
                    ok = True
                    break
                except Exception as e:
                    if attempt == 3:
                        manifest["failed"] += 1
                        manifest["failed_ids"].append({"id": xqid, "error": str(e)[:120]})
                        print(f"  [{i}/{len(ids)}] {xqid} PAGE FAILED {type(e).__name__}: {str(e)[:90]}", flush=True)
                    time.sleep(2 * attempt)
            req += 1
            time.sleep(max(0.0, args.delay + random.uniform(0, 0.2)))
            if args.pause_every and req % args.pause_every == 0:
                time.sleep(args.pause_seconds)
            if not ok:
                continue
        try:
            rec = parse_page(html, xqid)
        except Exception as e:
            rec = None
            manifest["failed"] += 1
            manifest["failed_ids"].append({"id": xqid, "error": f"parse: {str(e)[:100]}"})
        if not rec or not rec.get("name"):
            manifest["failed"] += 1
            if not any(x["id"] == xqid for x in manifest["failed_ids"]):
                manifest["failed_ids"].append({"id": xqid, "error": "no name/center"})
            print(f"  [{i}/{len(ids)}] {xqid} parse-failed", flush=True)
            continue

        # building points API (all buildings)
        buildings: list[dict[str, Any]] = []
        api_raw = OUT_DIR / f"{xqid}.loudong.json"
        if not args.no_loudong:
            js = None
            if api_raw.exists() and not args.force:
                try:
                    js = json.loads(api_raw.read_text(encoding="utf-8"))
                except Exception:
                    js = None
            if js is None:
                for attempt in range(1, 3):
                    try:
                        r = s.get(LOUDONG_URL.format(xqid), headers={**HEADERS, "Referer": PAGE_URL.format(xqid)}, timeout=30)
                        if r.status_code == 200 and r.text.lstrip().startswith("{"):
                            js = r.json()
                            api_raw.write_text(json.dumps(js, ensure_ascii=False), encoding="utf-8")
                            break
                    except Exception:
                        pass
                    time.sleep(1.5 * attempt)
                req += 1
                time.sleep(max(0.0, args.delay * 0.8))
            if js:
                acenter, abuildings = parse_loudong(js)
                if acenter:
                    wlng, wlat = bd09_to_wgs84(*acenter)
                    rec["bd09_lng"], rec["bd09_lat"], rec["wgs84_lng"], rec["wgs84_lat"] = acenter[0], acenter[1], wlng, wlat
                buildings = abuildings
                manifest["api_buildings"] += len(abuildings)
        if not buildings:
            # fallback: static map labels (up to 15)
            buildings = [
                {"seq": j + 1, "name": b["name"], "bd09_lng": b["bd09_lng"], "bd09_lat": b["bd09_lat"], "wgs84_lng": b["wgs84_lng"], "wgs84_lat": b["wgs84_lat"], "source": b["source"]}
                for j, b in enumerate(rec.get("static_buildings") or [])
            ]
        rec["buildings"] = buildings
        rec["map_building_count"] = len(buildings)
        save(con, rec, str(rawp.relative_to(ROOT)).replace("\\", "/"))
        manifest["ok"] += 1
        manifest["buildings"] += len(buildings)
        if i % 25 == 0 or i == len(ids):
            manifest["elapsed_s"] = round(time.time() - t0, 1)
            manifest["last_id"] = xqid
            manifest["updated_at"] = now_iso()
            MANIFEST.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"  [{i}/{len(ids)}] {rec['name']} | {rec['district']} | bldgs {len(buildings)}/{rec['building_count']} | ok={manifest['ok']} fail={manifest['failed']} | {manifest['elapsed_s']/60:.1f}m", flush=True)
    manifest["elapsed_s"] = round(time.time() - t0, 1)
    manifest["finished_at"] = now_iso()
    MANIFEST.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"DONE ok={manifest['ok']} failed={manifest['failed']} buildings={manifest['buildings']} (api {manifest['api_buildings']}) elapsed={manifest['elapsed_s']/60:.1f}m", flush=True)


if __name__ == "__main__":
    main()

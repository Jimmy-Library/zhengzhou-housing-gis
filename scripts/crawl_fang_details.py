"""Fetch rich Fang mobile detail pages (price, attributes, coordinates, community).

Fang embeds a Baidu static-map marker in BD-09 coordinates.  We archive the raw
page and convert BD-09 -> GCJ-02 -> WGS-84 for GIS use.  The marker is the
source's community/building location, not a surveyed apartment boundary.
"""
from __future__ import annotations

import argparse
import json
import math
import random
import re
import sys
import time
from pathlib import Path
from typing import Any

import requests
from bs4 import BeautifulSoup

from common import (
    RAW, ROOT, UA_MOBILE, clean, district_from_text, init_db, log_fetch, now_iso,
    polite_sleep, read_gz, to_float, to_int, write_gz,
)

X_PI = math.pi * 3000.0 / 180.0
PI = math.pi
A = 6378245.0
EE = 0.00669342162296594323


def _transform_lat(x: float, y: float) -> float:
    ret = -100.0 + 2.0 * x + 3.0 * y + 0.2 * y * y + 0.1 * x * y + 0.2 * math.sqrt(abs(x))
    ret += (20.0 * math.sin(6.0 * x * PI) + 20.0 * math.sin(2.0 * x * PI)) * 2.0 / 3.0
    ret += (20.0 * math.sin(y * PI) + 40.0 * math.sin(y / 3.0 * PI)) * 2.0 / 3.0
    ret += (160.0 * math.sin(y / 12.0 * PI) + 320 * math.sin(y * PI / 30.0)) * 2.0 / 3.0
    return ret


def _transform_lng(x: float, y: float) -> float:
    ret = 300.0 + x + 2.0 * y + 0.1 * x * x + 0.1 * x * y + 0.1 * math.sqrt(abs(x))
    ret += (20.0 * math.sin(6.0 * x * PI) + 20.0 * math.sin(2.0 * x * PI)) * 2.0 / 3.0
    ret += (20.0 * math.sin(x * PI) + 40.0 * math.sin(x / 3.0 * PI)) * 2.0 / 3.0
    ret += (150.0 * math.sin(x / 12.0 * PI) + 300.0 * math.sin(x / 30.0 * PI)) * 2.0 / 3.0
    return ret


def bd09_to_gcj02(lng: float, lat: float) -> tuple[float, float]:
    x = lng - 0.0065
    y = lat - 0.006
    z = math.sqrt(x * x + y * y) - 0.00002 * math.sin(y * X_PI)
    theta = math.atan2(y, x) - 0.000003 * math.cos(x * X_PI)
    return z * math.cos(theta), z * math.sin(theta)


def gcj02_to_wgs84(lng: float, lat: float) -> tuple[float, float]:
    dlat = _transform_lat(lng - 105.0, lat - 35.0)
    dlng = _transform_lng(lng - 105.0, lat - 35.0)
    radlat = lat / 180.0 * PI
    magic = math.sin(radlat)
    magic = 1 - EE * magic * magic
    sqrtmagic = math.sqrt(magic)
    dlat = (dlat * 180.0) / ((A * (1 - EE)) / (magic * sqrtmagic) * PI)
    dlng = (dlng * 180.0) / (A / sqrtmagic * math.cos(radlat) * PI)
    mglat = lat + dlat
    mglng = lng + dlng
    return lng * 2 - mglng, lat * 2 - mglat


def bd09_to_wgs84(lng: float, lat: float) -> tuple[float, float]:
    glng, glat = bd09_to_gcj02(lng, lat)
    return gcj02_to_wgs84(glng, glat)


def parse_detail(html: str, source_id: str, url: str, raw_rel: str) -> dict[str, Any] | None:
    soup = BeautifulSoup(html, "lxml")
    text = clean(soup.get_text(" ", strip=True))
    if not text or "请输入验证码" in text:
        return None

    def grab(pattern: str, default: str | None = None) -> str | None:
        m = re.search(pattern, text)
        return clean(m.group(1)) if m else default

    title = clean(soup.title.get_text(" ", strip=True)) if soup.title else ""
    # Example structured fragments: "899万元 总价 5室3厅5卫 户型 500㎡ 建筑面积".
    m = re.search(r"([\d,]+(?:\.\d+)?)\s*万元?\s*总价\s*(\d+室\d+厅(?:\d+卫)?)\s*户型\s*([\d.]+)\s*(?:㎡|m²|平米)\s*建筑面积", text)
    total = layout = area = None
    if m:
        total, layout, area = to_float(m.group(1)), m.group(2), to_float(m.group(3))
    if total is None:
        total = to_float(grab(r"总价\s*([\d,]+(?:\.\d+)?)\s*万元?") or "")
    if layout is None:
        layout = grab(r"(\d+室\d+厅(?:\d+卫)?)\s*户型")
    if area is None:
        area = to_float(grab(r"([\d.]+)\s*(?:㎡|m²|平米)\s*建筑面积") or "")
    unit_price = to_float(grab(r"单价\s*([\d,]+)\s*元/(?:平米|㎡)") or "")
    floor_desc = grab(r"楼层\s+(.+?)\s+咨询楼层")
    orientation = grab(r"朝向\s+(.+?)\s+装修")
    decoration = grab(r"装修\s+(.+?)\s+发布")
    publish = grab(r"发布\s+((?:19|20)\d{2}-\d{2}-\d{2})")
    subway = grab(r"地铁\s+(.+?)\s+咨询")
    community_raw = grab(r"小区\s+(.+?)\s+更多")
    community_name = re.sub(r"[（(].*$", "", community_raw or "").strip() or None
    district = None
    business_area = None
    if community_raw:
        mm = re.search(r"[（(]([^（）()\-]+)[-－—]([^（）()]+)[）)]", community_raw)
        if mm:
            district = district_from_text(mm.group(1))
            business_area = clean(mm.group(2))
        else:
            inner = re.search(r"[（(]([^（）()]+)[）)]", community_raw)
            if inner:
                district = district_from_text(inner.group(1))
    if not district:
        district = district_from_text(community_raw) or district_from_text(title)
    # Prefer the dedicated map/address element; fall back to the text pattern.
    address = None
    el = soup.select_one(".lp-map-btxt")
    if el:
        address = clean(re.sub(r"^地址：", "", el.get_text(" ", strip=True)))
    if not address:
        address = grab(r"地址：\s*([^：]{2,90}?)(?:\s+公交|\s+附近有|\s+小区位置|\s+交通配套)")
    # Baidu marker is embedded in a static-map URL.
    cm = re.search(r"markers=([\d.]+),([\d.]+)", html)
    bd_lng = bd_lat = w_lng = w_lat = None
    precision = None
    if cm:
        try:
            bd_lng, bd_lat = float(cm.group(1)), float(cm.group(2))
            if 112 < bd_lng < 115 and 33.5 < bd_lat < 36:
                w_lng, w_lat = bd09_to_wgs84(bd_lng, bd_lat)
                precision = "source_map_marker_bd09_converted_to_wgs84"
        except ValueError:
            pass
    business_avg = to_float(grab(r"([\d,]+)\s*元/㎡\s*本月挂牌均价") or "")
    business_mom = to_float(grab(r"本月挂牌均价\s*(-?[\d.]+)\s*%\s*环比上月") or "")
    parents = [clean(x.get_text(" ", strip=True)) for x in soup.select(".stags span, .stags-box span")]
    extra = {
        "tags": sorted(set(x for x in parents if x)),
        "footer_note": "Price and attributes are as displayed at capture time; verify with the source and official records.",
    }
    if not title or total is None:
        return None
    return {
        "source_id": source_id, "url": url, "captured_at": now_iso(), "raw_path": raw_rel,
        "title": title, "community_name": community_name,
        "district_name": district, "business_area": business_area, "address": address,
        "total_price_wan": total, "unit_price_yuan_sqm": unit_price,
        "layout": layout, "area_sqm": area, "floor_desc": floor_desc,
        "orientation": orientation, "decoration": decoration,
        "publish_date": publish, "subway_text": subway,
        "bd09_lng": bd_lng, "bd09_lat": bd_lat, "wgs84_lng": w_lng, "wgs84_lat": w_lat,
        "coord_precision": precision,
        "business_avg_price": business_avg, "business_mom_pct": business_mom,
        "extra_json": json.dumps(extra, ensure_ascii=False),
    }


def choose_ids(con: Any, limit: int, per_district: int, seed: int) -> list[dict[str, Any]]:
    rows = [dict(r) for r in con.execute(
        "SELECT source_id,url,district_name,community_name,list_page,rowid FROM listings ORDER BY rowid"
    ).fetchall()]
    if not rows:
        return []
    # Prefer featured/top pages and evenly spread the rest across the ordered
    # index.  This gives a repeatable sample rather than cherry-picking cheap homes.
    rng = random.Random(seed)
    rng.shuffle(rows)
    if limit >= len(rows):
        return rows[:limit]
    return rows[:limit]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=600)
    parser.add_argument("--delay", type=float, default=1.05)
    parser.add_argument("--seed", type=int, default=20261230)
    parser.add_argument("--ids", default="")
    parser.add_argument("--no-resume-skip", action="store_true")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    con = init_db("fang")
    con.row_factory = __import__("sqlite3").Row
    if args.ids:
        ids = args.ids.split(",")
        rows = []
        for sid in ids:
            r = con.execute("SELECT source_id,url,district_name,community_name,list_page,rowid FROM listings WHERE source_id=?", (sid.strip(),)).fetchone()
            if r:
                rows.append(dict(r))
    else:
        rows = choose_ids(con, args.limit, 0, args.seed)
    out_dir = RAW / "fang" / "details"
    out_dir.mkdir(parents=True, exist_ok=True)
    s = requests.Session()
    headers = {"User-Agent": UA_MOBILE, "Accept-Language": "zh-CN,zh;q=0.9"}
    manifest = {"started_at": now_iso(), "requested": len(rows), "fetched": 0, "parsed": 0, "failed": 0, "ids": []}
    manifest_path = ROOT / "work" / "logs" / "manifest_fang_details.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    start = time.time()
    for idx, row in enumerate(rows, 1):
        sid = row["source_id"]
        url = row["url"]
        path = out_dir / f"{sid}.html.gz"
        status = 0
        note = ""
        try:
            if path.exists() and not args.no_resume_skip:
                raw = read_gz(path)
                status = 200
                note = "resumed raw detail"
            else:
                rr = s.get(url, headers=headers, timeout=30)
                status = rr.status_code
                raw = rr.content.decode("utf-8", errors="replace")
                if status == 200 and "请输入验证码" not in raw and len(raw) > 5000:
                    write_gz(path, rr.content)
                else:
                    log_fetch(con, "fang_detail", url, "", status, False, "challenge or short page")
                    manifest["failed"] += 1
                    continue
                polite_sleep(args.delay + random.uniform(0, 0.12))
            rel = str(path.relative_to(ROOT)).replace("\\", "/")
            rec = parse_detail(raw, sid, url, rel)
            if not rec:
                manifest["failed"] += 1
                log_fetch(con, "fang_detail", url, rel, status, False, "detail parse failed")
                continue
            cols = list(rec.keys())
            qs = ",".join("?" for _ in cols)
            updates = ",".join(f"{c}=excluded.{c}" for c in cols if c != "source_id")
            con.execute(
                f"INSERT INTO fang_details ({','.join(cols)}) VALUES ({qs}) ON CONFLICT(source_id) DO UPDATE SET {updates}",
                [rec[c] for c in cols],
            )
            # Fill missing district/community metadata and append a dated price
            # observation (asking price, not a transaction).
            if rec.get("district_name"):
                con.execute(
                    "UPDATE listings SET district_name=COALESCE(NULLIF(?,''),district_name), business_area=COALESCE(NULLIF(?,''),business_area), community_name=COALESCE(NULLIF(?,''),community_name) WHERE source='fang' AND source_id=?",
                    (rec["district_name"], rec.get("business_area"), rec.get("community_name"), sid),
                )
            elif rec.get("community_name"):
                con.execute("UPDATE listings SET community_name=COALESCE(NULLIF(?,''),community_name) WHERE source='fang' AND source_id=?",
                            (rec["community_name"], sid))
            con.execute(
                """INSERT OR REPLACE INTO price_history
                (source,source_id,observed_at,total_price_wan,unit_price_yuan_sqm,kind,evidence_url,raw_path)
                VALUES ('fang',?,?,?,?, 'asking',?,?)""",
                (sid, now_iso(), rec["total_price_wan"], rec["unit_price_yuan_sqm"], url, rel),
            )
            # If the list card omitted the community name, backfill it.
            con.execute("UPDATE price_history SET total_price_wan=?, unit_price_yuan_sqm=? WHERE source='fang' AND source_id=? AND kind='asking'",
                        (rec["total_price_wan"], rec["unit_price_yuan_sqm"], sid))
            con.commit()
            manifest["fetched"] += 1
            manifest["parsed"] += 1
            manifest["ids"].append(sid)
            if idx % 20 == 0 or idx == len(rows):
                manifest["elapsed_s"] = round(time.time() - start, 1)
                manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
                print(f"PROGRESS details {idx}/{len(rows)} parsed={manifest['parsed']} failed={manifest['failed']} elapsed={manifest['elapsed_s']/60:.1f}m", flush=True)
        except Exception as exc:
            manifest["failed"] += 1
            log_fetch(con, "fang_detail", url, "", status, False, f"error: {exc}")
            print(f"ERROR detail {sid}: {exc}", flush=True)
    manifest["finished_at"] = now_iso()
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print("DONE details", manifest["parsed"], "failed", manifest["failed"], flush=True)
    con.close()


if __name__ == "__main__":
    main()

"""Archive and parse the publicly reachable Anjuke Zhengzhou homepage snapshot.

Anjuke's sale/community/market search pages returned a text-order CAPTCHA during
this crawl.  We do not automate around it.  The homepage, however, was publicly
served and contains eight featured second-hand listings plus featured community
price cards, which are recorded here as a clearly labelled small sample.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from bs4 import BeautifulSoup

from common import (
    RAW, ROOT, clean, district_from_text, init_db, log_fetch, now_iso, now_slug,
    to_float, upsert_listing, write_gz,
)


def parse_home(html: str, raw_rel: str) -> tuple[list[dict], list[dict]]:
    soup = BeautifulSoup(html, "lxml")
    listings: list[dict] = []
    for a in soup.select('a.RECOMMEND[href*="/prop/view/"]'):
        href = a.get("href", "")
        m = re.search(r"/prop/view/(S?\d+)", href)
        if not m:
            continue
        source_id = m.group(1)
        name = clean(a.select_one(".item-info-title").get_text(" ", strip=True)) if a.select_one(".item-info-title") else ""
        meta = [clean(x.get_text(" ", strip=True)) for x in a.select(".item-info-meta span")]
        price_el = a.select_one(".item-info-price-one")
        price_txt = clean(price_el.get_text(" ", strip=True)) if price_el else ""
        avg_el = a.select_one(".item-info-price-one-avg")
        price_num_el = a.select_one(".item-info-price-one-num")
        if not name:
            continue
        district = business = ""
        if meta:
            parts = meta[0].split()
            if parts:
                district = district_from_text(parts[0]) or parts[0]
                business = " ".join(parts[1:])
        layout = area_sqm = ""
        if len(meta) > 1:
            lm = re.search(r"\d+室\d+厅", meta[1])
            am = re.search(r"([\d.]+)\s*(?:㎡|平米|m²)", meta[1])
            layout = lm.group(0) if lm else ""
            area_sqm = am.group(1) if am else ""
        meta_raw = " ".join(meta)
        tags = []
        if "必看好房" in html:
            pass
        lmatch = re.search(r"(\d+)室(\d+)厅", layout)
        listings.append({
            "source": "anjuke", "source_id": source_id, "captured_at": now_iso(),
            "url": href, "title": name, "community_name": name, "community_id": source_id,
            "city": "郑州市", "district_name": district or "未标注", "business_area": business or None,
            "total_price_wan": to_float(price_num_el.get_text(" ", strip=True)) if price_num_el else to_float(price_txt),
            "unit_price_yuan_sqm": to_float(avg_el.get_text(" ", strip=True)) if avg_el else None,
            "layout": layout, "bedrooms": int(lmatch.group(1)) if lmatch else None,
            "living_rooms": int(lmatch.group(2)) if lmatch else None,
            "area_sqm": float(area_sqm) if area_sqm else None,
            "floor_desc": None, "total_floors": None, "orientation": None,
            "decoration": None, "building_type": None, "build_year": None,
            "follow_count": None, "publish_age_text": None,
            "tags_json": json.dumps(tags, ensure_ascii=False), "image_url": None,
            "raw_path": raw_rel, "list_page": 1,
            "list_sort": "homepage_featured",
            "extra_json": json.dumps({"meta": meta, "price_text": price_txt}, ensure_ascii=False),
        })
    communities: list[dict] = []
    seen: set[str] = set()
    for a in soup.select('a[href*="/community/view/"]'):
        href = a.get("href", "")
        mm = re.search(r"/community/view/(\d+)", href)
        if not mm:
            continue
        sid = mm.group(1)
        if sid in seen:
            continue
        txt = clean(a.get_text(" ", strip=True))
        if "元/㎡" not in txt:
            continue
        # Expected: name + district + business + construction years + price.
        title_el = a.select_one(".item-info-title, .title, h3")
        name = clean(title_el.get_text(" ", strip=True)) if title_el else txt.split(" ")[0]
        after = txt[len(name):].strip()
        ym = re.search(r"((?:19|20)\d{2}年.*?竣工)", after)
        years = ym.group(1) if ym else ""
        before = after[: ym.start()].strip() if ym else after
        # Drop trailing price segment before splitting location tokens.
        pm = re.search(r"(\d[\d,]*)\s*元/㎡", after)
        price = to_float(pm.group(1)) if pm else None
        tail = before
        if pm:
            # Try to remove the price and trailing unit count from location text.
            tail = re.sub(r"[\d,\.]+\s*(?:元/㎡|套)\s*$", "", before).strip()
        parts = tail.split()
        district = business = ""
        if parts:
            district = district_from_text(parts[0]) or ""
            business = " ".join(parts[1:])
        if not district:
            # Search whole before text for a known alias.
            district = district_from_text(before) or ""
        if not name or not price:
            continue
        seen.add(sid)
        communities.append({
            "source": "anjuke", "source_id": sid, "captured_at": now_iso(),
            "raw_path": raw_rel, "name": name, "district_name": district or "未标注",
            "business_area": business or None, "address": None, "avg_price": price,
            "property_fee": None, "build_year": years or None, "building_count": None,
            "household_count": None, "property_company": None, "developer": None,
            "green_ratio": None, "plot_ratio": None,
            "extra_json": json.dumps({"homepage_text": txt}, ensure_ascii=False),
        })
    return listings, communities


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", default=str(ROOT / "raw" / "bootstrap" / "anjuke_home.html"))
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    src = Path(args.input)
    raw = src.read_bytes()
    raw_dir = RAW / "anjuke"
    raw_dir.mkdir(parents=True, exist_ok=True)
    raw_path = raw_dir / f"home_{now_slug()}.html.gz"
    write_gz(raw_path, raw)
    html = raw.decode("utf-8", errors="replace")
    rel = str(raw_path.relative_to(ROOT)).replace("\\", "/")
    listings, communities = parse_home(html, rel)
    con = init_db("anjuke")
    for rec in listings:
        upsert_listing(con, rec)
    for c in communities:
        con.execute(
            """INSERT OR REPLACE INTO community_profiles
            (source,source_id,captured_at,raw_path,name,district_name,business_area,address,
             avg_price,property_fee,build_year,building_count,household_count,property_company,
             developer,green_ratio,plot_ratio,extra_json)
            VALUES (:source,:source_id,:captured_at,:raw_path,:name,:district_name,:business_area,:address,
             :avg_price,:property_fee,:build_year,:building_count,:household_count,:property_company,
             :developer,:green_ratio,:plot_ratio,:extra_json)""", c,
        )
    log_fetch(con, "anjuke", "https://zhengzhou.anjuke.com/", rel, 200, bool(listings),
              "public homepage saved from requests session before search pages were challenged")
    con.commit()
    meta = {
        "source": "anjuke", "captured_at": now_iso(), "raw_path": rel,
        "featured_listings": len(listings), "featured_communities": len(communities),
        "limitations": [
            "Search, community and market pages triggered a 58.com anti-bot text-order CAPTCHA.",
            "Only publicly served homepage recommendation cards are included; no CAPTCHA bypass was attempted.",
        ],
        "listing_ids": [x["source_id"] for x in listings],
        "community_ids": [x["source_id"] for x in communities],
    }
    (ROOT / "work" / "logs" / "manifest_anjuke.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(meta, ensure_ascii=False, indent=2))
    for x in communities:
        print("COM", x["source_id"], x["name"], x["district_name"], x["business_area"], x["build_year"], x["avg_price"])
    con.close()


if __name__ == "__main__":
    main()

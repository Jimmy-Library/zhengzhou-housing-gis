"""Collect the public Fang.com mobile second-hand listing index.

The mobile first page exposes 30 cards; its public "load more" XHR endpoint
accepts a larger ``pagesize``.  We archive every response verbatim (gzip) and
keep the endpoint parameters in a JSON manifest so the crawl is reproducible.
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
from urllib.parse import quote

import requests
from bs4 import BeautifulSoup

from common import (
    RAW, ROOT, UA_MOBILE, clean, district_from_text, init_db, log_fetch, now_iso,
    polite_sleep, read_gz, to_float, upsert_listing, write_gz,
)
from crawl_lj import parse_card as _unused  # keeps shared imports explicit


HEADERS = {
    "User-Agent": UA_MOBILE,
    "Accept-Language": "zh-CN,zh;q=0.9",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}


def api_url(page: int, page_size: int) -> str:
    # The endpoint expects GBK percent-encoding for Chinese keyword values.
    params = [
        ("purpose", quote("住宅", encoding="gbk")),
        ("notGetPurpose", "1"), ("utm_term", ""),
        ("city", quote("郑州", encoding="gbk")),
        ("orderby", "0"), ("keywordtype", "qz"), ("gettype", "android"),
        ("correct", "true"), ("bigHomePage", "1"), ("isgp", "1"),
        ("defaulttopcpcnum", "-1"), ("eligibletopcpcnum", "-1"),
        ("defaulttopcpdnum", "-1"), ("eligibletopcpdnum", "-1"),
        ("isNewModeCity", "1"), ("showTopCPC", "1"), ("inc_cfagt", "1"),
        ("addDuplicateCFAGTFilter", "0"), ("inc_cfeagt", "1"),
        ("datasource", "3"), ("topclaimedviphouse", "1"), ("inc_paimai", "1"),
        ("c", "esf"), ("a", "ajaxGetList"), ("city", "zz"),
        ("lsclass", "defaultlist"), ("firstPageSize", "30"),
        ("pagesize", str(page_size)), ("page", str(page)),
        ("r", f"{random.random():.9f}"),
    ]
    return "https://m.fang.com/esf/?" + "&".join(f"{k}={v}" for k, v in params)


def parse_fang_card(li: Any, page: int, raw_path: str) -> dict[str, Any] | None:
    aa = li.select_one("a.listtype")
    if not aa:
        return None
    href = aa.get("href") or ""
    if href.startswith("//"):
        href = "https:" + href
    bg_raw = li.get("data-bg") or "{}"
    try:
        bg = json.loads(bg_raw)
    except Exception:
        bg = {}
    source_id = str(bg.get("houseid") or "")
    if not source_id or source_id == "0":
        mm = re.search(r"/(?:\d+)_(\d+)\.html", href)
        source_id = mm.group(1) if mm else ""
    if not source_id:
        return None
    h3 = li.select_one("h3")
    title = clean(h3.get_text(" ", strip=True)) if h3 else ""
    holder = li.select_one(".txt > p")
    p_spans = [clean(x.get_text(" ", strip=True)) for x in holder.select(":scope > span")] if holder else []
    p_spans = [x for x in p_spans if x]
    area_sqm = layout = orientation = community_name = ""
    for value in p_spans:
        if not area_sqm and re.search(r"㎡|m²|平米", value):
            area_sqm = value
        elif not layout and re.search(r"\d+室\d+厅", value):
            layout = value
        elif not orientation and re.fullmatch(r"[东南西北/]+", value.replace(" ", "")):
            orientation = value.replace(" ", "")
        else:
            # Community is normally the last descriptive token.  Some cards
            # append business/feature tokens; joining keeps the full label.
            community_name = value if not community_name else f"{community_name} {value}"
    if not community_name:
        # Fallback: title minus leading district, trailing layout/area/price.
        community_name = re.sub(r"\d+室\d+厅.*$", "", re.sub(r"^(金水|二七|中原|管城|惠济|上街|高新|经开|航空港|郑东新区)\s*", "", title)).strip()
    district_name = None
    for token in [p for p in re.split(r"[\s\-—]+", title) if p][:3]:
        district_name = district_from_text(token)
        if district_name:
            break
    if not district_name:
        district_name = district_from_text(title) or "未标注"
    lm = re.search(r"(\d+)室(\d+)厅", layout)
    am = re.search(r"([\d.]+)", area_sqm)
    price_el = li.select_one(".price > span")
    unit_el = li.select_one(".del-price")
    img = li.select_one("img")
    image_url = (img.get("data-original") or img.get("src") or "") if img else ""
    if image_url.startswith("//"):
        image_url = "https:" + image_url
    tags = [clean(t.get_text(" ", strip=True)) for t in li.select(".stag span")]
    tags = [t for t in tags if t]
    return {
        "source": "fang",
        "source_id": source_id,
        "captured_at": now_iso(),
        "url": href,
        "title": title,
        "community_name": community_name,
        "community_id": None,
        "city": "郑州市",
        "district_name": district_name,
        "business_area": None,
        "total_price_wan": to_float(price_el.get_text(" ", strip=True)) if price_el else None,
        "unit_price_yuan_sqm": to_float(unit_el.get_text(" ", strip=True)) if unit_el else None,
        "layout": lm.group(0) if lm else layout,
        "bedrooms": int(lm.group(1)) if lm else None,
        "living_rooms": int(lm.group(2)) if lm else None,
        "area_sqm": float(am.group(1)) if am else None,
        "floor_desc": None,
        "total_floors": None,
        "orientation": orientation or None,
        "decoration": None,
        "building_type": None,
        "build_year": None,
        "follow_count": None,
        "publish_age_text": None,
        "tags_json": json.dumps(tags, ensure_ascii=False),
        "image_url": image_url or None,
        "raw_path": raw_path,
        "list_page": page,
        "list_sort": "default",
        "extra_json": json.dumps({"data_bg": bg, "p_spans": p_spans}, ensure_ascii=False),
    }


def parse_cards(html_fragment: str, page: int, raw_path: str) -> list[dict[str, Any]]:
    soup = BeautifulSoup(html_fragment, "lxml")
    records: list[dict[str, Any]] = []
    for li in soup.select("li.listhouse"):
        rec = parse_fang_card(li, page, raw_path)
        if rec:
            records.append(rec)
    return records


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--first-page", action="store_true", help="Only fetch and archive first page")
    parser.add_argument("--max-api-pages", type=int, default=130,
                        help="Last API page number to request (inclusive upper bound); deep paging starts returning duplicates around 120")
    parser.add_argument("--page-size", type=int, default=100)
    parser.add_argument("--delay", type=float, default=0.9)
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    out_dir = RAW / "fang" / "listings"
    api_dir = RAW / "fang" / "api"
    out_dir.mkdir(parents=True, exist_ok=True)
    api_dir.mkdir(parents=True, exist_ok=True)
    con = init_db("fang")
    s = requests.Session()
    seed_url = "https://m.fang.com/esf/zz/"
    r = s.get(seed_url, headers=HEADERS, timeout=30)
    # This page is GBK encoded.
    html = r.content.decode("gb18030", errors="replace")
    seed_path = out_dir / "page_0001.html.gz"
    write_gz(seed_path, r.content)
    soup = BeautifulSoup(html, "lxml")
    total_el = soup.select_one("input[data-id=total]")
    total = int(total_el.get("value")) if total_el and total_el.get("value", "").isdigit() else None
    desc_el = soup.select_one("meta[name=description]")
    desc = desc_el.get("content", "") if desc_el else ""
    title = clean(soup.title.get_text(" ", strip=True)) if soup.title else ""
    records = []
    li_nodes = soup.select("li.listhouse")
    for li in li_nodes:
        rec = parse_fang_card(li, 1, str(seed_path.relative_to(ROOT)).replace("\\", "/"))
        if rec:
            records.append(rec)
    for rec in records:
        upsert_listing(con, rec)
    log_fetch(con, "fang", seed_url, str(seed_path.relative_to(ROOT)), r.status_code, bool(records), "mobile first page")
    con.commit()
    manifest: dict[str, Any] = {
        "source": "fang", "mode": "mobile", "started_at": now_iso(),
        "seed_url": seed_url, "seed_status": r.status_code, "title": title,
        "meta_description": desc, "reported_total": total, "first_page_cards": len(records),
        "page_size": args.page_size, "max_api_pages": args.max_api_pages, "delay": args.delay,
        "api_endpoint": "https://m.fang.com/esf/", "api_params": {
            "c": "esf", "a": "ajaxGetList", "city": "zz", "lsclass": "defaultlist",
            "firstPageSize": "30", "pagesize": args.page_size, "orderby": "0",
            "purpose": "住宅 (GBK urlencoded)",
        },
    }
    print(json.dumps({k: manifest[k] for k in ("seed_status", "title", "reported_total", "first_page_cards")}, ensure_ascii=False), flush=True)
    manifest_path = ROOT / "work" / "logs" / "manifest_fang.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.first_page or not total:
        con.close()
        manifest["finished_at"] = now_iso()
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        return
    calculated_last = math.ceil((total - 30) / args.page_size) + 2
    last_page = min(args.max_api_pages, calculated_last)
    manifest["calculated_last_page"] = calculated_last
    manifest["planned_last_page"] = last_page
    con.execute("DELETE FROM crawl_log WHERE source='fang' AND url LIKE 'https://m.fang.com/esf/?%'")
    con.commit()
    api_headers = dict(HEADERS)
    api_headers.update({
        "Referer": seed_url,
        "X-Requested-With": "XMLHttpRequest",
        "Accept": "application/json, text/javascript, */*; q=0.01",
    })
    start = time.time()
    for page in range(2, last_page + 1):
        url = api_url(page, args.page_size)
        path = api_dir / f"page_{page:05d}.json.gz"
        if path.exists():
            txt = read_gz(path)
            status = 200
            note = "resumed raw api page"
        else:
            try:
                rr = s.get(url, headers=api_headers, timeout=35)
                status = rr.status_code
                txt = rr.text
                note = ""
                if status == 200 and len(txt) > 200:
                    try:
                        json.loads(txt)
                    except Exception:
                        json.loads(json.dumps(txt))  # no-op guard
                    write_gz(path, txt)
                else:
                    log_fetch(con, "fang", url, "", status, False, f"unexpected response len={len(txt)}")
                    print(f"STOP fang page {page}: status={status} len={len(txt)}", flush=True)
                    break
            except Exception as exc:
                log_fetch(con, "fang", url, "", 0, False, f"fetch error: {exc}")
                print(f"ERROR fang page {page}: {exc}", flush=True)
                polite_sleep(3)
                continue
            polite_sleep(args.delay + random.uniform(0, 0.15))
        rel = str(path.relative_to(ROOT)).replace("\\", "/")
        try:
            fragment = json.loads(txt)
            if isinstance(fragment, str):
                pass
            else:
                fragment = html
        except Exception:
            # Keep the raw evidence but skip this page.
            log_fetch(con, "fang", url, rel, status, False, "json decode failed")
            continue
        recs = parse_cards(fragment, page, rel)
        for rec in recs:
            upsert_listing(con, rec)
        con.commit()
        if note != "resumed raw api page":
            log_fetch(con, "fang", url, rel, status, bool(recs), f"cards={len(recs)}")
        if page % 25 == 0 or page == last_page:
            unique = con.execute("SELECT COUNT(*) FROM listings WHERE source='fang'").fetchone()[0]
            elapsed = time.time() - start
            manifest["api_progress"] = {"page": page, "last_page": last_page, "unique": unique, "elapsed_s": round(elapsed, 1)}
            print(f"PROGRESS fang page {page}/{last_page} cards={len(recs)} unique={unique} elapsed={elapsed/60:.1f}m", flush=True)
            manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    manifest["finished_at"] = now_iso()
    manifest["unique_listings"] = con.execute("SELECT COUNT(*) FROM listings WHERE source='fang'").fetchone()[0]
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print("DONE fang", manifest["unique_listings"], flush=True)
    con.close()


if __name__ == "__main__":
    main()

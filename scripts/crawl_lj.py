"""Collect public KE / Lianjia second-hand listing cards, one district at a time.

Details and community pages on these sites require login or trigger CAPTCHA, so
this collector deliberately stops at the public list pages.  Requests are
serial, spaced by ``--delay`` and resume from compressed raw snapshots.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path
from typing import Any

import requests
from bs4 import BeautifulSoup

from common import (
    RAW, ROOT, URBAN_DISTRICTS, DISTRICT_BY_NAME, clean, district_from_text,
    init_db, log_fetch, now_iso, polite_sleep, read_gz, to_float, to_int,
    upsert_listing, write_gz,
)


HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept-Language": "zh-CN,zh;q=0.9",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}

DOMAINS = {"ke": "https://zz.ke.com", "lianjia": "https://zz.lianjia.com"}


def page_url(source: str, slug: str, page: int) -> str:
    base = f"{DOMAINS[source]}/ershoufang/{slug}/"
    return base if page == 1 else f"{base}pg{page}/"


def parse_total_pages(html: str) -> tuple[int, int]:
    m = re.search(r'"totalPage"\s*:\s*(\d+)', html)
    total = int(m.group(1)) if m else 0
    m2 = re.search(r'"curPage"\s*:\s*(\d+)', html)
    cur = int(m2.group(1)) if m2 else 0
    return total, cur


def parse_card(item: Any, source: str, district_name: str, page: int, url: str) -> dict[str, Any] | None:
    a = item.select_one(".title a")
    if not a:
        return None
    href = a.get("href") or ""
    m = re.search(r"/ershoufang/(\d+)\.html", href)
    if not m:
        return None
    source_id = m.group(1)
    title = clean(a.get_text(" ", strip=True) or a.get("title"))
    position = item.select_one(".positionInfo")
    pos_links = position.select("a") if position else []
    community_name = clean(pos_links[0].get_text(" ", strip=True)) if pos_links else ""
    community_id = None
    if pos_links:
        mm = re.search(r"/xiaoqu/(\d+)", pos_links[0].get("href", ""))
        if mm:
            community_id = mm.group(1)
    position_text = clean(position.get_text(" ", strip=True)) if position else community_name
    business_area = None
    if len(pos_links) > 1:
        business_area = clean(pos_links[1].get_text(" ", strip=True))
    elif position_text and community_name:
        rest = position_text.replace(community_name, "", 1).strip(" -—/")
        business_area = rest or None
    # The image alt reliably carries the district/business area on unfiltered
    # cards.  For filtered collection the filter itself is the stronger label.
    img = item.select_one("img")
    image_url = (img.get("data-original") or img.get("src") or "") if img else ""
    if image_url.startswith("//"):
        image_url = "https:" + image_url
    alt = img.get("alt", "") if img else ""
    if not business_area and alt:
        mm = re.search(r"-郑州(?:.{0,8}?(?:区|市|县))(.*?)二手房$", alt)
        if mm:
            business_area = mm.group(1).strip() or None

    info_el = item.select_one(".houseInfo")
    info = clean(info_el.get_text(" ", strip=True)) if info_el else ""
    segments = [clean(x) for x in info.split("|") if clean(x)]
    joined = " | ".join(segments)
    layout_match = re.search(r"(\d+)室(\d+)厅", info)
    area_match = re.search(r"([\d.]+)\s*(?:平米|㎡|m²)", info)
    year_match = re.search(r"((?:19|20)\d{2})年", info)
    floors_match = re.search(r"共\s*(\d+)\s*层", info)
    orientation = ""
    decoration = ""
    building_type = ""
    for seg in segments:
        compact = seg.replace(" ", "")
        if not layout_match and re.search(r"\d+室\d+厅", seg):
            pass
        if re.fullmatch(r"[东南西北/]+", compact) and not orientation:
            orientation = compact.replace("/", "")
        if not decoration and any(k in compact for k in ("精装", "简装", "毛坯", "豪装")):
            decoration = compact
        if not building_type and any(k in compact for k in ("塔楼", "板楼", "板塔结合", "平房", "别墅")):
            building_type = compact
    # KE appends decoration ("其他") after orientation.  Keep it if clear.
    if not decoration and "其他" in joined:
        decoration = "其他"
    floor_match = re.search(r"(低楼层|中楼层|高楼层|底层|顶层|地下[^（(|\s]*)", info)
    floor_desc = floor_match.group(1) if floor_match else ""
    if not floor_desc:
        for seg in segments:
            if "层" in seg and not re.search(r"(?:19|20)\d{2}年", seg) and "共" not in seg:
                floor_desc = clean(re.sub(r"[（(].*?[）)]", "", seg))
                break
    total_price = item.select_one(".totalPrice span")
    unit_price = item.select_one(".unitPrice span")
    follow_el = item.select_one(".followInfo")
    follow_text = clean(follow_el.get_text(" ", strip=True)) if follow_el else ""
    fm = re.search(r"(\d+)\s*人关注", follow_text)
    age = ""
    if "/" in follow_text:
        age = clean(follow_text.split("/", 1)[1])
    elif "发布" in follow_text:
        age = follow_text
    tags = [clean(t.get_text(" ", strip=True)) for t in item.select(".tag span")]
    tags = [t for t in tags if t]
    if not source_id or (not total_price and not unit_price):
        return None
    return {
        "source": source,
        "source_id": source_id,
        "captured_at": now_iso(),
        "url": href if href.startswith("http") else DOMAINS[source] + href,
        "title": title,
        "community_name": community_name,
        "community_id": community_id,
        "city": "郑州市",
        "district_name": district_name,
        "business_area": business_area,
        "total_price_wan": to_float(total_price.get_text(" ", strip=True)) if total_price else None,
        "unit_price_yuan_sqm": to_float(unit_price.get_text(" ", strip=True)) if unit_price else None,
        "layout": layout_match.group(0) if layout_match else "",
        "bedrooms": int(layout_match.group(1)) if layout_match else None,
        "living_rooms": int(layout_match.group(2)) if layout_match else None,
        "area_sqm": float(area_match.group(1)) if area_match else None,
        "floor_desc": floor_desc or None,
        "total_floors": int(floors_match.group(1)) if floors_match else None,
        "orientation": orientation or None,
        "decoration": decoration or None,
        "building_type": building_type or None,
        "build_year": int(year_match.group(1)) if year_match else None,
        "follow_count": int(fm.group(1)) if fm else None,
        "publish_age_text": age or None,
        "tags_json": json.dumps(tags, ensure_ascii=False),
        "image_url": image_url or None,
        "raw_path": str(ROOT.joinpath("raw", source, "listings", f"pg{page:04d}.html.gz").relative_to(ROOT)).replace("\\", "/"),
        "list_page": page,
        "list_sort": "default",
        "extra_json": json.dumps({"house_info_raw": info, "alt": alt, "position_raw": position_text}, ensure_ascii=False),
    }


def parse_listing_page(html: str, source: str, district_name: str, page: int, url: str) -> list[dict[str, Any]]:
    soup = BeautifulSoup(html, "lxml")
    records: list[dict[str, Any]] = []
    for item in soup.select(".sellListContent li"):
        rec = parse_card(item, source, district_name, page, url)
        if rec:
            records.append(rec)
    return records


def fetch(session: requests.Session, url: str, retries: int = 2) -> requests.Response:
    last: Exception | None = None
    for attempt in range(retries + 1):
        try:
            resp = session.get(url, headers=HEADERS, timeout=28)
            if resp.status_code in (429, 500, 502, 503, 504) and attempt < retries:
                time.sleep(4 + attempt * 5)
                continue
            return resp
        except requests.RequestException as exc:
            last = exc
            if attempt < retries:
                time.sleep(3 + attempt * 4)
    raise RuntimeError(str(last))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", choices=["ke", "lianjia"], required=True)
    parser.add_argument("--max-pages", type=int, default=100)
    parser.add_argument("--delay", type=float, default=1.25)
    parser.add_argument("--probe", action="store_true")
    parser.add_argument("--city-only", action="store_true",
                        help="Fetch only the anonymously accessible citywide list page 1")
    parser.add_argument("--districts", default="")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    source = args.source
    selected = [d for d in URBAN_DISTRICTS if not args.districts or d["short"] in args.districts.split(",")]
    out_dir = RAW / source / "listings"
    out_dir.mkdir(parents=True, exist_ok=True)
    session = requests.Session()
    con = init_db(source) if not args.probe else None
    manifest: dict[str, Any] = {"source": source, "started_at": now_iso(), "districts": {}}
    try:
        if args.city_only:
            url = f"{DOMAINS[source]}/ershoufang/"
            out_dir.mkdir(parents=True, exist_ok=True)
            path = out_dir / "city_pg0001.html.gz"
            resp = fetch(session, url)
            resp.encoding = "utf-8"
            html = resp.text
            soup = BeautifulSoup(html, "lxml")
            title = clean(soup.title.get_text(" ", strip=True)) if soup.title else ""
            cards = len(soup.select(".sellListContent li"))
            ok = resp.status_code == 200 and cards > 0 and title != "登录"
            if ok:
                write_gz(path, html)
            records: list[dict[str, Any]] = []
            if ok:
                for item in soup.select(".sellListContent li"):
                    rec = parse_card(item, source, "", 1, url)
                    if rec:
                        if not rec["district_name"]:
                            rec["district_name"] = district_from_text(rec.get("extra_json", "")) or "未标注"
                        rec["raw_path"] = str(path.relative_to(ROOT)).replace("\\", "/")
                        records.append(rec)
                assert con is not None
                for rec in records:
                    upsert_listing(con, rec)
                con.commit()
            if con is not None:
                log_fetch(con, source, url, str(path.relative_to(ROOT)), resp.status_code, ok,
                          "citywide public list page 1")
            manifest["city_page"] = {
                "url": url, "status": resp.status_code, "title": title,
                "cards": cards, "parsed": len(records), "ok": ok,
            }
            print(json.dumps(manifest["city_page"], ensure_ascii=False), flush=True)
            return
        for d in selected:
            slug = d[source]
            seed_url = page_url(source, slug, 1)
            seed_path = out_dir / f"seed_{slug}.html.gz"
            html = ""
            status = 0
            ok = False
            note = ""
            if seed_path.exists() and not args.probe:
                html = read_gz(seed_path)
                status = 200
                ok = True
                note = "resumed raw seed"
            else:
                try:
                    resp = fetch(session, seed_url)
                    status = resp.status_code
                    resp.encoding = "utf-8"
                    html = resp.text
                    ok = status == 200
                    if seed_path.exists():
                        # Existing compressed seed may be older; avoid overwriting
                        # a good capture with an anti-bot interstitial.
                        pass
                    if ok:
                        write_gz(seed_path, html)
                except Exception as exc:
                    note = f"seed error: {exc}"
                    html = ""
                if con is not None:
                    log_fetch(con, source, seed_url, str(seed_path.relative_to(ROOT)), status, ok and bool(html), note)
                polite_sleep(args.delay)
            title = ""
            if html:
                soup = BeautifulSoup(html, "lxml")
                title = clean(soup.title.get_text(" ", strip=True)) if soup.title else ""
            total_pages, cur_page = parse_total_pages(html) if html else (0, 0)
            seed_cards = len(parse_listing_page(html, source, d["name"], 1, seed_url)) if html else 0
            info = {
                "url": seed_url, "status": status, "title": title, "total_pages": total_pages,
                "cur_page": cur_page, "cards": seed_cards, "bytes": len(html),
            }
            manifest["districts"][d["name"]] = info
            print(json.dumps({"district": d["name"], **info}, ensure_ascii=False), flush=True)
            if args.probe:
                continue
            if not html or total_pages == 0 or not seed_cards:
                print(f"SKIP {d['name']}: not a usable public list (title={title!r})", flush=True)
                continue
            hard_cap = min(total_pages, args.max_pages)
            # Reuse the already-fetched seed as page 1; fetch pages 2..cap.
            for page in range(1, hard_cap + 1):
                url = page_url(source, slug, page)
                path = out_dir / slug / f"pg{page:04d}.html.gz"
                status = 0
                note = ""
                page_html = ""
                if page == 1:
                    page_html = html
                elif path.exists():
                    page_html = read_gz(path)
                    status = 200
                    note = "resumed raw page"
                else:
                    try:
                        resp = fetch(session, url)
                        status = resp.status_code
                        resp.encoding = "utf-8"
                        page_html = resp.text
                        ptitle = ""
                        try:
                            psoup = BeautifulSoup(page_html, "lxml")
                            ptitle = clean(psoup.title.get_text(" ", strip=True)) if psoup.title else ""
                            page_cards = len(psoup.select(".sellListContent li"))
                        except Exception:
                            page_cards = 0
                        if status == 200 and page_cards > 0 and ptitle != "登录":
                            write_gz(path, page_html)
                        else:
                            note = f"non-list response: title={ptitle}"
                            if con is not None:
                                log_fetch(con, source, url, "", status, False, note)
                            print(f"STOP {d['name']} page {page}: {note}", flush=True)
                            break
                    except Exception as exc:
                        note = f"fetch error: {exc}"
                        if con is not None:
                            log_fetch(con, source, url, "", status, False, note)
                        print(f"ERROR {d['name']} page {page}: {exc}", flush=True)
                        break
                    polite_sleep(args.delay)
                if not page_html:
                    break
                if page == 1 and not path.exists():
                    write_gz(path, page_html)
                records = parse_listing_page(page_html, source, d["name"], page, url)
                assert con is not None
                for rec in records:
                    rec["raw_path"] = str(path.relative_to(ROOT)).replace("\\", "/")
                    upsert_listing(con, rec)
                con.commit()
                if note != "resumed raw page":
                    log_fetch(con, source, url, str(path.relative_to(ROOT)), status or 200, True, note)
                if page == 1 or page % 10 == 0 or page == hard_cap:
                    count = con.execute("SELECT COUNT(*) FROM listings WHERE source=? AND district_name=?", (source, d["name"])).fetchone()[0]
                    print(f"PROGRESS {source} {d['name']} page {page}/{hard_cap} cards={len(records)} district_unique={count}", flush=True)
    finally:
        if con is not None:
            con.close()
        manifest["finished_at"] = now_iso()
        (ROOT / "work" / "logs").mkdir(parents=True, exist_ok=True)
        (ROOT / "work" / "logs" / f"manifest_{source}.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
        )


if __name__ == "__main__":
    main()

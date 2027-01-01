# -*- coding: utf-8 -*-
"""
New-house (新房 / 楼盘) crawler for four Zhengzhou portals: ke, lianjia, fang, anjuke.

Every project becomes one row in work/db/xinfang.sqlite3:listings with
property_type='xinfang'.  New houses are *projects*, not individual units:
prices are reference averages / "from" total prices, layouts/areas are
project ranges, and build_year is the delivery year (falling back to the
opening year) when the portal publishes it.  See extra_json for the full set.

Stages
------
  list   : paginate the four new-house list pages (fast), store project stubs
           in the manifest and listings rows, archive raw pages.
  detail : fetch each project detail page (and, for ke, the /xiangqing/ info
           page) to fill coordinates, opening/delivery dates, developer,
           property right, green/plot ratio, property fee, parking, etc.
           Lianjia's /xiangqing/ page requires an extra login and returned the
           login page, so lianjia rows are enriched from the ke project with the
           same Beike slug (both sites share the same project ids and data).

Politeness / evidence: --delay seconds between real network fetches (+jitter),
periodic pauses, gzip raw archive under raw/xinfang/<site>/{list,detail}/,
crawl_log rows in work/db/xinfang.sqlite3, resumable manifest in
work/logs/manifest_xinfang.json.  Any login redirect / captcha stops that site
immediately (no bypass); other sites continue.

Usage:
  python -X utf8 scripts/crawl_xinfang.py --stage list
  python -X utf8 scripts/crawl_xinfang.py --stage detail --workers 4 --delay 1.0
"""
from __future__ import annotations

import argparse
import json
import random
import re
import sqlite3
import sys
import threading
import time
import traceback
from datetime import datetime
from pathlib import Path
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

from common import (
    RAW, ROOT, clean, district_from_text, init_db, log_fetch, migrate_listings_schema,
    now_iso, parse_xinfang_price_text, read_gz, to_float, to_int, upsert_listing, write_gz,
)

MANIFEST = ROOT / "work" / "logs" / "manifest_xinfang.json"
RAW_DIR = RAW / "xinfang"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
HEADERS = {"User-Agent": UA, "Accept-Language": "zh-CN,zh;q=0.9"}
STATE = {
    "ke": ROOT / "work" / "login" / "state_ke.json",
    "lianjia": ROOT / "work" / "login" / "state_lianjia.json",
    "anjuke": ROOT / "work" / "login" / "state_anjuke.json",
}
SITE_NAMES = {"ke": "贝壳新房", "lianjia": "链家新房", "fang": "房天下新房", "anjuke": "安居客新房"}
LIST_URL = {
    "ke": lambda n: "https://zz.fang.ke.com/loupan/" + (f"pg{n}/" if n > 1 else ""),
    "lianjia": lambda n: "https://zz.fang.lianjia.com/loupan/" + (f"pg{n}/" if n > 1 else ""),
    # Fang page 2 is /house/s/b92/ (not b2); page n (n>=2) is b(90+n).
    "fang": lambda n: "https://zz.newhouse.fang.com/house/s/" + (f"b{90 + n}/" if n > 1 else ""),
    "anjuke": lambda n: "https://m.anjuke.com/zz/loupan/" + (f"all/p{n}/" if n > 1 else ""),
}
DETAIL_BASE = {
    "ke": "https://zz.fang.ke.com",
    "lianjia": "https://zz.fang.lianjia.com",
}


class Blocked(Exception):
    pass


def load_session(site: str) -> requests.Session:
    s = requests.Session()
    s.headers.update(HEADERS)
    p = STATE.get(site)
    if p and p.exists():
        try:
            st = json.loads(p.read_text(encoding="utf-8"))
            for c in st.get("cookies", []):
                try:
                    s.cookies.set(c["name"], c["value"], domain=c.get("domain"), path=c.get("path", "/"))
                except Exception:
                    pass
        except Exception:
            pass
    return s


def check_block(site: str, resp: requests.Response, html: str) -> None:
    url = (resp.url or "").lower()
    if resp.status_code in (403, 429):
        raise Blocked(f"HTTP {resp.status_code}")
    if site in ("ke", "lianjia"):
        if "clogin" in url or "/login" in url:
            raise Blocked(f"login redirect: {url[:120]}")
        if len(html) < 9000 and ("CAPTCHA" in html[:6000] or "请输入验证码" in html[:6000]):
            raise Blocked("captcha page (CAPTCHA)")
        if len(html) < 3000:
            raise Blocked(f"short page ({len(html)} bytes)")
    elif site == "fang":
        if "check.3g.fang.com" in url or "callback.58" in url:
            raise Blocked(f"captcha redirect: {url[:120]}")
        if len(html) < 3000 and ("验证码" in html or "访问过于频繁" in html or "滑块" in html):
            raise Blocked("fang captcha page")
    elif site == "anjuke":
        if "callback.58.com" in url or "antibot" in url or "verifycode" in url:
            raise Blocked(f"captcha redirect: {url[:120]}")
        if len(html) < 3000 and ("访问过于频繁" in html or "验证码" in html):
            raise Blocked("anjuke captcha page")


def load_manifest() -> dict:
    if MANIFEST.exists():
        try:
            m = json.loads(MANIFEST.read_text(encoding="utf-8"))
            if m.get("version") == 1:
                return m
        except Exception:
            pass
    return {"version": 1, "sites": {}, "started_at": now_iso()}


def save_manifest(m: dict) -> None:
    tmp = MANIFEST.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(m, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(MANIFEST)


def fetch(site: str, session: requests.Session, url: str, raw_rel: str, kind: str, page: int = 0,
          retries: int = 2) -> str:
    """Fetch (or read archived) page -> html. Network only when archive missing."""
    raw_path = RAW / raw_rel
    if raw_path.exists():
        try:
            return read_gz(raw_path)
        except Exception:
            pass
    last = None
    for attempt in range(retries + 1):
        try:
            r = session.get(url, timeout=40, allow_redirects=True)
            html = r.text
            check_block(site, r, html)
            write_gz(raw_path, html)
            return html
        except Blocked:
            raise
        except Exception as e:  # network / SSL hiccup
            last = e
            if attempt < retries:
                time.sleep(2.0 + attempt * 2)
    raise RuntimeError(f"fetch failed: {str(last)[:120]}")


# ---------------------------------------------------------------------------
# List page parsers
# ---------------------------------------------------------------------------

def project_stub(source: str, pid: str, name: str, url: str, **kw) -> dict:
    rec = {
        "source": source, "source_id": pid, "captured_at": now_iso(), "url": url,
        "title": name, "community_name": name, "community_id": pid, "city": "郑州",
        "property_type": "xinfang", "house_age": 0,
    }
    extra = dict(kw.pop("extra", {}) or {})
    for k, v in kw.items():
        if k in ("status", "property_kind", "address", "area_range", "total_price_range", "rooms_text", "tags", "image"):
            extra[k] = v
        else:
            rec[k] = v
    rec["extra_json"] = json.dumps({k: v for k, v in extra.items() if v not in (None, "", [])}, ensure_ascii=False)
    return rec


def parse_rooms(text: str | None) -> tuple[int | None, list[int]]:
    nums = sorted({int(x) for x in re.findall(r"(\d+)\s*[室居]", text or "")})
    if not nums:
        cn = {"一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6}
        nums = sorted({cn[c] for c in re.findall(r"([一二两三四五六])居", text or "") if c in cn})
    return (min(nums) if nums else None), nums


def parse_price_range(text: str | None) -> tuple[float | None, float | None]:
    m = re.search(r"([\d.]+)\s*(?:[-~—至]\s*([\d.]+))?\s*[（(]?\s*万", text or "")
    if not m:
        return None, None
    a = to_float(m.group(1))
    b = to_float(m.group(2)) if m.group(2) else None
    return a, (b if b is not None else None)


def parse_area_range(text: str | None) -> tuple[float | None, float | None]:
    m = re.search(r"([\d.]+)\s*(?:[-~—至]\s*([\d.]+))?\s*(?:㎡|平米|m²|m2)", text or "")
    if not m:
        return None, None
    a = to_float(m.group(1))
    return a, (to_float(m.group(2)) if m.group(2) else None)


def list_ke_lianjia(site: str, html: str, page: int, list_rel: str) -> list[dict]:
    soup = BeautifulSoup(html, "lxml")
    out = []
    for li in soup.select("li.resblock-list"):
        a = li.select_one(".resblock-name a") or li.select_one("a[href*='/loupan/p_']")
        if not a:
            continue
        href = a.get("href") or ""
        m = re.search(r"/loupan/p_([^/]+)/", href)
        if not m:
            continue
        pid = m.group(1)
        name = clean((li.select_one(".resblock-name .name") or a).get_text(" ", strip=True))
        if not name:
            continue
        loc = clean((li.select_one(".resblock-location") or "").get_text(" ", strip=True) if li.select_one(".resblock-location") else "")
        # ke: "管城回族区/阳光城/地址" ; lianjia: "管城回族区 / 阳光城 / 地址"
        parts = [clean(x) for x in re.split(r"\s*/\s*", loc) if clean(x)]
        district = district_from_text(parts[0]) if parts else None
        business = parts[1] if len(parts) >= 3 else None
        address = parts[-1] if parts else None
        room_txt = clean((li.select_one(".resblock-room") or "").get_text(" ", strip=True) if li.select_one(".resblock-room") else "")
        if not room_txt:
            room_txt = clean(li.select_one(".resblock-room").get_text(" ", strip=True)) if li.select_one(".resblock-room") else ""
        area_txt = clean((li.select_one(".resblock-area") or "").get_text(" ", strip=True) if li.select_one(".resblock-area") else "")
        tags_txt = clean((li.select_one(".resblock-tag") or "").get_text(" ", strip=True) if li.select_one(".resblock-tag") else "")
        price_block = li.select_one(".resblock-price")
        price_txt = clean(price_block.get_text(" ", strip=True)) if price_block else ""
        status = clean(li.select_one(".resblock-name .sale-status").get_text(" ", strip=True)) if li.select_one(".resblock-name .sale-status") else None
        nm_txt = clean(li.select_one(".resblock-name").get_text(" ", strip=True)) if li.select_one(".resblock-name") else ""
        if not status:
            sm = re.search(r"(在售|待售|售罄|尾盘|新盘)", nm_txt)
            status = sm.group(1) if sm else None
        kind = None
        for k in ("住宅", "别墅", "商住", "写字楼", "商铺", "公寓", "洋房"):
            if k in nm_txt:
                kind = k
                break
        # The unit label decides the column.  Some Ke cards show only a
        # total-price range (e.g. "42.5-93.5 (万/套)(总价)") in .number; that
        # value must not become unit_price_yuan_sqm.
        avg, total_min, total_max = parse_xinfang_price_text(price_txt)
        amin, amax = parse_area_range(room_txt + " " + area_txt)
        bed_min, beds = parse_rooms(room_txt)
        layout = "/".join(f"{b}室" for b in beds) if beds else None
        tags = [t for t in re.split(r"\s+", tags_txt) if t]
        img = li.select_one("img")
        image = (img.get("data-src") or img.get("src")) if img else None
        if image and ("blank.gif" in image or image.startswith("data:")):
            image = None
        if image and image.startswith("//"):
            image = "https:" + image
        url = DETAIL_BASE[site] + f"/loupan/p_{pid}/"
        rec = project_stub(
            site, pid, name, url, district_name=district, business_area=business, total_price_wan=total_min,
            unit_price_yuan_sqm=avg, layout=layout, bedrooms=bed_min, area_sqm=amin, tags_json=json.dumps(tags, ensure_ascii=False) if tags else None,
            image_url=image, raw_path="raw/" + list_rel, list_page=page, list_sort="xinfang_list",
            status=status, property_kind=kind, address=address,
            area_range=(f"{amin:g}-{amax:g}㎡" if amin and amax else (f"{amin:g}㎡" if amin else None)),
            total_price_range=(f"{total_min:g}-{total_max:g}万/套" if total_min and total_max else (f"{total_min:g}万/套起" if total_min else None)),
            rooms_text=room_txt, tags=tags, image=image,
            extra={"list_raw_path": "raw/" + list_rel, "price_text": price_txt},
        )
        out.append(rec)
    return out


def list_fang(html: str, page: int, list_rel: str) -> list[dict]:
    soup = BeautifulSoup(html, "lxml")
    out = []
    for li in soup.select(".nl_con li"):
        lid = li.get("id") or ""
        m = re.search(r"lp_(\d+)", lid)
        name_a = li.select_one(".nlcd_name a")
        if not name_a:
            continue
        href = name_a.get("href") or ""
        if not m:
            m = re.search(r"/loupan/(\d+)\.htm", href)
        if not m:
            continue
        pid = m.group(1)
        name = clean(name_a.get_text(" ", strip=True))
        url = href if href.startswith("http") else urljoin("https://zz.newhouse.fang.com/", href)
        addr_txt = clean(li.select_one(".address").get_text(" ", strip=True)) if li.select_one(".address") else ""
        dm = re.search(r"\[([^\]]+)\]", addr_txt)
        district = district_from_text(dm.group(1)) if dm else None
        address = clean(re.sub(r"\[[^\]]+\]", "", addr_txt))
        room_txt = clean(li.select_one(".house_type").get_text(" ", strip=True)) if li.select_one(".house_type") else ""
        tags_txt = clean(li.select_one(".fangyuan").get_text(" ", strip=True)) if li.select_one(".fangyuan") else ""
        status = clean(li.select_one(".fangyuan .inSale").get_text(" ", strip=True)) if li.select_one(".fangyuan .inSale") else None
        if not status:
            sm = re.search(r"(在售|待售|售罄|尾盘|新盘)", tags_txt)
            status = sm.group(1) if sm else None
        kind = None
        for k in ("普通住宅", "住宅", "别墅", "商住", "写字楼", "商铺", "公寓", "洋房"):
            if k in tags_txt:
                kind = k
                break
        tags = [t for t in re.split(r"\s+", tags_txt) if t and t != status and not t.endswith("住宅")]
        price_block = li.select_one(".price_fix") or li.select_one(".nhouse_price") or li.select_one(".zj_price")
        price_txt = clean(price_block.get_text(" ", strip=True)) if price_block else ""
        avg, total_min, total_max = parse_xinfang_price_text(price_txt)
        amin, amax = parse_area_range(room_txt)
        bed_min, beds = parse_rooms(room_txt)
        layout = "/".join(f"{b}室" for b in beds) if beds else None
        img = li.select_one("img[src*='loupanw']") or li.select_one(".nlc_img img")
        image = img.get("src") if img else None
        if image and image.startswith("//"):
            image = "https:" + image
        rec = project_stub(
            "fang", pid, name, url, district_name=district, business_area=None, total_price_wan=total_min,
            unit_price_yuan_sqm=avg, layout=layout, bedrooms=bed_min, area_sqm=amin,
            tags_json=json.dumps(tags, ensure_ascii=False) if tags else None, image_url=image,
            raw_path="raw/" + list_rel, list_page=page, list_sort="xinfang_list",
            status=status, property_kind=kind, address=address,
            area_range=(f"{amin:g}-{amax:g}㎡" if amin and amax else (f"{amin:g}㎡" if amin else None)),
            total_price_range=(f"{total_min:g}-{total_max:g}万/套" if total_min and total_max else (f"{total_min:g}万/套起" if total_min else None)),
            rooms_text=room_txt, tags=tags, image=image,
            extra={"list_raw_path": "raw/" + list_rel, "price_text": price_txt[:160]},
        )
        out.append(rec)
    return out


def _ld_blocks(soup: BeautifulSoup) -> list[dict]:
    out = []
    for b in soup.find_all("script", type="application/ld+json"):
        try:
            d = json.loads(b.string or b.get_text() or "")
        except Exception:
            continue
        if isinstance(d, list):
            out.extend([x for x in d if isinstance(x, dict)])
        elif isinstance(d, dict):
            out.append(d)
    return out


def list_anjuke(html: str, page: int, list_rel: str) -> list[dict]:
    soup = BeautifulSoup(html, "lxml")
    out = []
    for d in _ld_blocks(soup):
        if d.get("@type") != "ItemList":
            continue
        for el in d.get("itemListElement", []):
            it = el.get("item") or {}
            url = it.get("url") or ""
            m = re.search(r"/zz/loupan/(\d+)/", url)
            if not m:
                continue
            pid = m.group(1)
            name = clean(it.get("name"))
            if not name:
                continue
            addr = it.get("address") or {}
            district = district_from_text(addr.get("addressLocality"))
            address = clean(addr.get("streetAddress"))
            brand = it.get("brand") or {}
            developer = clean(brand.get("name")) if isinstance(brand, dict) else None
            offers = it.get("offers") or {}
            avg = to_float(offers.get("price")) if offers.get("price") else None
            av = offers.get("availability") or ""
            status = "在售" if "InStock" in av else ("待售" if ("PreOrder" in av or "PreSale" in av) else None)
            props = {}
            layout_bits = []
            for p in it.get("additionalProperty", []) or []:
                nm = p.get("name")
                val = p.get("value")
                if nm == "户型":
                    layout_bits.append(str(val))
                else:
                    props[nm] = val
            beds = sorted({int(x) for b in layout_bits for x in re.findall(r"(\d+)室", str(b))})
            amin = to_float(props.get("最小建面"))
            amax = to_float(props.get("最大建面"))
            tags = [t.strip() for t in re.split(r"[,，]", str(props.get("楼盘标签") or "")) if t.strip()]
            kind = props.get("物业类型")
            imgs = it.get("image") or []
            image = imgs[0] if isinstance(imgs, list) and imgs else None
            layout = "/".join(f"{b}室" for b in beds) if beds else ("/".join(layout_bits) if layout_bits else None)
            rec = project_stub(
                "anjuke", pid, name, url, district_name=district, business_area=props.get("所属板块"),
                total_price_wan=None, unit_price_yuan_sqm=avg, layout=layout, bedrooms=(min(beds) if beds else None),
                area_sqm=amin, tags_json=json.dumps(tags, ensure_ascii=False) if tags else None, image_url=image,
                raw_path="raw/" + list_rel, list_page=page, list_sort="xinfang_list",
                status=status, property_kind=kind, address=address,
                area_range=(f"{amin:g}-{amax:g}㎡" if amin and amax else (f"{amin:g}㎡" if amin else None)),
                rooms_text="/".join(layout_bits) or None, tags=tags, image=image,
                extra={"list_raw_path": "raw/" + list_rel, "developer": developer},
            )
            out.append(rec)
    return out


LIST_PARSERS = {"ke": lambda h, p, r: list_ke_lianjia("ke", h, p, r),
                "lianjia": lambda h, p, r: list_ke_lianjia("lianjia", h, p, r),
                "fang": list_fang, "anjuke": list_anjuke}


def detect_list_pages(site: str, html: str) -> int:
    if site in ("ke", "lianjia"):
        nums = [int(x) for x in re.findall(r"/loupan/pg(\d+)/", html)]
        if nums:
            return max(nums)
        m = re.search(r"找到\s*([\d,]+)\s*个", norm_text(BeautifulSoup(html, "lxml")))
        if m:
            return min(120, max(1, -(-int(m.group(1).replace(",", "")) // 10)))
    if site == "fang":
        # page n (n>=2) == /house/s/b(90+n)/; 尾页 gives the last b-number.
        m = re.search(r"尾页[^>]*href=\"[^\"]*/house/s/b(\d+)/", html) or re.search(r"href=\"[^\"]*/house/s/b(\d+)/\"[^>]*>\s*尾页", html)
        if m:
            return max(1, int(m.group(1)) - 90)
        m = re.search(r"共\s*([\d,]+)\s*个", norm_text(BeautifulSoup(html, "lxml")))
        if m:
            return min(1000, max(1, -(-int(m.group(1).replace(",", "")) // 20)))
        return 1
    if site == "anjuke":
        m = re.search(r"quick_total_page:(\d+)", html)
        if m:
            return int(m.group(1))
        nums = [int(x) for x in re.findall(r"/zz/loupan/all/p(\d+)/", html)]
        if nums:
            return max(nums)
    return 1


def stage_list(args, manifest: dict) -> None:
    for site in args.sites:
        if manifest["sites"].get(site, {}).get("list_done"):
            print(f"[{site}] list already done; skip", flush=True)
            continue
        conn = init_db("xinfang")
        session = load_session(site)
        sconf = manifest["sites"].setdefault(site, {})
        projects: dict[str, dict] = {p["id"]: p for p in sconf.get("projects", [])}
        page = int(sconf.get("list_pages_done", 0)) + 1
        total_pages = None
        total_new = 0
        while True:
            rel = f"xinfang/{site}/list/p{page:03d}.html.gz"
            url = LIST_URL[site](page)
            try:
                html = fetch(site, session, url, rel, "list", page)
            except Blocked as e:
                print(f"[{site}] !!! BLOCKED at list p{page}: {e}", flush=True)
                sconf["blocked"] = {"stage": "list", "reason": str(e), "at": now_iso()}
                break
            except Exception as e:
                print(f"[{site}] list p{page} failed: {str(e)[:100]}", flush=True)
                sconf["list_error"] = str(e)[:160]
                break
            recs = LIST_PARSERS[site](html, page, rel)
            if total_pages is None:
                total_pages = detect_list_pages(site, html)
                print(f"[{site}] list pages={total_pages} p{page} cards={len(recs)}", flush=True)
            for rec in recs:
                upsert_listing(conn, rec)
                projects[rec["source_id"]] = {"id": rec["source_id"], "url": rec["url"], "name": rec["community_name"],
                                               "district": rec.get("district_name"), "list_page": page}
                total_new += 1
            conn.commit()
            sconf.update({"projects": list(projects.values()), "list_pages_done": page,
                          "list_page_total": total_pages, "list_records": len(projects), "updated_at": now_iso()})
            save_manifest(manifest)
            if page >= (total_pages or page):
                sconf["list_done"] = True
                sconf.pop("blocked", None)
                save_manifest(manifest)
                print(f"[{site}] list done: pages={page} projects={len(projects)} new=%d" % total_new, flush=True)
                break
            page += 1
            time.sleep(args.delay + random.uniform(0, args.jitter))
        conn.close()


# ---------------------------------------------------------------------------
# Detail parsers
# ---------------------------------------------------------------------------

KE_LABELS = [
    "物业类型", "参考价格", "项目特色", "区域位置", "楼盘地址", "售楼处地址", "开发商", "建筑类型",
    "绿化率", "占地面积", "容积率", "建筑面积", "规划户数", "产权年限", "楼盘户型", "最近交房",
    "物业公司", "车位配比", "物业费", "供暖方式", "供水方式", "供电方式", "车位",
    "最新开盘", "交房时间", "开盘时间", "楼盘纪事", "售卖资格", "周边规划", "地理位置",
]
KE_LABEL_RE = re.compile("(" + "|".join(map(re.escape, KE_LABELS)) + r")[：:]\s*")


def labeled_fields(text: str, max_len: int = 90) -> dict[str, str]:
    ms = list(KE_LABEL_RE.finditer(text))
    out: dict[str, str] = {}
    for i, m in enumerate(ms):
        end = ms[i + 1].start() if i + 1 < len(ms) else min(len(text), m.end() + max_len)
        val = text[m.end():min(end, m.end() + max_len)].strip(" ：:，,。;；")
        out.setdefault(m.group(1), val)
    return out


def norm_text(soup: BeautifulSoup) -> str:
    return re.sub(r"\s+", " ", soup.get_text(" ", strip=True))


def clean_ke_xiangqing(v: str | None) -> str | None:
    if not v:
        return None
    v = re.sub(r"\s*(楼盘纪事|知道了|售卖资格|周边规划|地理位置|楼盘相册|网站地图|查看更多|此处列示).*$", "", v).strip(" ：:，,。;；")
    return v[:80] or None


def detail_ke_lianjia(site: str, pid: str, html: str) -> dict:
    soup = BeautifulSoup(html, "lxml")
    txt = norm_text(soup)
    out: dict = {}
    extra: dict = {}
    m = re.search(r'data-coord="([\d.]+),([\d.]+)"', html)
    if m:
        lat, lon = float(m.group(1)), float(m.group(2))
        extra["_lat"], extra["_lon"] = lat, lon
        extra["coord_sys"] = "source_raw"
    pm = re.search(r"参考均价.{0,40}?([\d,]+)\s*元/平", txt) or re.search(r"参考价格[：:]\s*均价\s*([\d,]+)元/平", txt)
    if pm:
        out["unit_price_yuan_sqm"] = to_float(pm.group(1))
    # Do not extract the total from the whole detail page: its "好房为你推荐"
    # block contains other projects' price ranges and can overwrite this
    # project's list-card total (observed on ke:hytywabnzl).  The list card is
    # authoritative for total/unit prices.
    om = re.search(r"(?:最新开盘|开盘时间)\s*(\d{4}-\d{2}-\d{2})", txt)
    if om:
        extra["open_date"] = om.group(1)
    am = re.search(r"项目地址\s*([^\s]+?)\s*(?:地图|最新开盘)", txt)
    if am:
        extra["address"] = clean(am.group(1))
    sm = re.search(r"在售|待售|售罄|尾盘", txt[:1500])
    if sm:
        extra["status"] = sm.group(0)
    out["extra_json"] = extra
    return out


def detail_ke_xiangqing(html: str) -> dict:
    soup = BeautifulSoup(html, "lxml")
    txt = norm_text(soup)
    f = labeled_fields(txt)
    extra: dict = {}
    mapping = {
        "物业类型": "property_kind", "项目特色": "project_features", "区域位置": "region_text",
        "楼盘地址": "address", "售楼处地址": "sales_address", "开发商": "developer", "建筑类型": "building_type",
        "绿化率": "green_ratio", "占地面积": "land_area", "容积率": "plot_ratio", "建筑面积": "building_area",
        "规划户数": "planned_households", "产权年限": "property_right", "楼盘户型": "main_layout",
        "物业公司": "property_company", "车位配比": "parking_ratio", "物业费": "property_fee",
        "供暖方式": "heating", "供水方式": "water_supply", "供电方式": "power_supply", "车位": "parking",
    }
    for k, v in f.items():
        key = mapping.get(k)
        if not key:
            continue
        val = clean_ke_xiangqing(v)
        if val:
            extra[key] = val
    # 最近交房 / latest delivery
    d = re.search(r"最近交房[：:]\s*(\d{4}-\d{2}-\d{2})", txt)
    if d:
        extra["delivery_date"] = d.group(1)
    # 楼盘纪事: latest 开盘 / 交房 dates
    opens = re.findall(r"(\d{4}-\d{2}-\d{2})\s*开盘", txt)
    delivers = re.findall(r"(\d{4}-\d{2}-\d{2})\s*交房", txt)
    if opens:
        extra["open_dates"] = sorted(set(opens))
        extra.setdefault("open_date", max(opens))
    if delivers:
        extra["delivery_dates"] = sorted(set(delivers))
        extra.setdefault("delivery_date", max(delivers))
    return extra


def detail_fang(html: str) -> dict:
    soup = BeautifulSoup(html, "lxml")
    out: dict = {}
    extra: dict = {}
    lds = _ld_blocks(soup)
    place = next((d for d in lds if "RealEstateListing" in (d.get("@type") if isinstance(d.get("@type"), list) else [d.get("@type")])), None)
    product = next((d for d in lds if d.get("@type") == "Product"), None)
    if place:
        geo = place.get("geo") or {}
        if geo.get("latitude") is not None and geo.get("longitude") is not None:
            extra["_lat"] = float(geo["latitude"])
            extra["_lon"] = float(geo["longitude"])
            extra["coord_sys"] = "source_raw"
        addr = place.get("address") or {}
        if addr.get("streetAddress"):
            extra["address"] = clean(addr["streetAddress"])
        if addr.get("addressLocality"):
            out["district_name"] = district_from_text(addr["addressLocality"]) or out.get("district_name")
    if product:
        ap = {str(x.get("name")): x.get("value") for x in (product.get("additionalProperty") or []) if isinstance(x, dict)}
        mapping = {"销售状态": "status", "开盘时间": "open_date", "交房时间": "delivery_date", "物业类别": "property_kind",
                   "项目特色": "project_features", "装修状况": "decoration", "建筑类别": "building_type",
                   "产权年限": "property_right", "环线位置": "ring_road", "开发商": "developer",
                   "售楼地址": "sales_address", "所属区域": "region_text", "楼盘地址": "address", "主力户型": "main_layout"}
        for k, v in ap.items():
            key = mapping.get(k)
            if key and v not in (None, ""):
                val = clean(str(v))
                if key in ("open_date", "delivery_date"):
                    extra[key] = val
                elif key in ("decoration", "building_type", "property_kind", "status"):
                    out[key] = val
                else:
                    extra[key] = val
        offers = product.get("offers") or {}
        if offers.get("price") is not None:
            p = to_float(offers.get("price"))
            if p and p > 1000:
                out["unit_price_yuan_sqm"] = p
    out["extra_json"] = extra
    return out


def detail_anjuke(html: str) -> dict:
    soup = BeautifulSoup(html, "lxml")
    out: dict = {}
    extra: dict = {}
    lds = _ld_blocks(soup)
    place = next((d for d in lds if "RealEstateListing" in (d.get("@type") if isinstance(d.get("@type"), list) else [d.get("@type")])), None)
    product = next((d for d in lds if d.get("@type") == "Product"), None)
    if place:
        geo = place.get("geo") or {}
        if geo.get("latitude") is not None and geo.get("longitude") is not None:
            extra["_lat"] = float(geo["latitude"])
            extra["_lon"] = float(geo["longitude"])
            extra["coord_sys"] = "source_raw"
        addr = place.get("address") or {}
        if addr.get("addressLocality"):
            out["district_name"] = district_from_text(addr["addressLocality"]) or out.get("district_name")
        if addr.get("streetAddress"):
            extra["address"] = clean(addr["streetAddress"])
        offers = place.get("offers") or {}
        if offers.get("price") is not None:
            p = to_float(offers["price"])
            if p and p > 1000:
                out["unit_price_yuan_sqm"] = p
        av = str(offers.get("availability") or "")
        if av:
            extra["status"] = "在售" if "InStock" in av else ("待售" if ("PreOrder" in av or "PreSale" in av) else None)
    if product:
        ap = {str(x.get("name")): x.get("value") for x in (product.get("additionalProperty") or []) if isinstance(x, dict)}
        mapping = {"开盘时间": "open_date", "户型": "main_layout", "物业类型": "property_kind", "楼盘特点": "project_features",
                   "开发商": "developer", "预售证号": "presale", "发证时间": "presale_date", "交房时间": "delivery_date",
                   "装修状况": "decoration", "建筑类型": "building_type"}
        for k, v in ap.items():
            key = mapping.get(k)
            if key and v not in (None, ""):
                val = clean(str(v))
                if key in ("open_date", "delivery_date"):
                    extra[key] = val
                elif key in ("property_kind", "decoration", "building_type"):
                    out[key] = val
                else:
                    extra[key] = val
    # mobile page SSR text is sparse; supplement with a few regexes
    txt = norm_text(soup)
    if "delivery_date" not in extra:
        dm = re.search(r"交房时间[：:\s]*(\d{4}[-年./]\d{1,2}(?:[-月./]\d{1,2})?)", txt)
        if dm:
            extra["delivery_date"] = dm.group(1).replace("年", "-").replace("月", "-").replace("日", "").rstrip("-")
    for kw, key in [("绿化率", "green_ratio"), ("容积率", "plot_ratio"), ("物业费", "property_fee"), ("物业公司", "property_company"), ("车位", "parking")]:
        mm = re.search(kw + r"[：:\s]*([^\s，,。;；]{1,22})", txt)
        if mm and key not in extra:
            extra[key] = mm.group(1)
    out["extra_json"] = extra
    return out


def merge_extra(old_json: str | None, new_extra: dict) -> dict:
    try:
        old = json.loads(old_json or "{}")
    except Exception:
        old = {}
    if not isinstance(old, dict):
        old = {}
    for k, v in (new_extra or {}).items():
        if v not in (None, "", [], {}):
            old[k] = v
    return old


def year_of(date_text: str | None) -> int | None:
    if not date_text:
        return None
    m = re.search(r"(\d{4})", str(date_text))
    return int(m.group(1)) if m else None


def stage_detail(args, manifest: dict) -> None:
    _c = init_db("xinfang")
    _c.close()
    # Shared across worker threads; every read/write below is guarded by `lock`.
    conn = sqlite3.connect(ROOT / "work" / "db" / "xinfang.sqlite3", timeout=60, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    session_cache: dict[str, requests.Session] = {}
    lock = threading.Lock()
    blocked: dict[str, str] = {}
    counter = {"n": 0, "ok": 0, "fail": 0, "skip": 0}
    t0 = time.time()

    # Build task list from manifest projects.
    tasks: list[tuple[str, str, str]] = []
    for site in args.sites:
        sconf = manifest["sites"].get(site, {})
        if not sconf.get("list_done") and not sconf.get("projects"):
            print(f"[{site}] list not done; skip detail", flush=True)
            continue
        done = sconf.setdefault("detail_done", {})
        for p in sconf.get("projects", []):
            if p["id"] in done:
                continue
            tasks.append((site, p["id"], p["url"]))
    print(f"detail tasks: {len(tasks)}; workers={args.workers}", flush=True)
    if args.limit:
        tasks = tasks[:args.limit]

    # Lianjia's /xiangqing/ needs a separate login; enrich from ke xiangqing raw (same slug).
    def ke_xiangqing_for(slug: str) -> dict:
        p = RAW / "xinfang" / "ke" / "xiangqing" / f"{slug}.html.gz"
        if not p.exists():
            return {}
        try:
            ex = detail_ke_xiangqing(read_gz(p))
            ex["detail_source"] = "ke_xiangqing_same_slug"
            return ex
        except Exception:
            return {}

    def process(site: str, pid: str, url: str) -> None:
        if site in blocked:
            return
        s = session_cache.get(site)
        if s is None:
            s = load_session(site)
            session_cache[site] = s
        rel = f"xinfang/{site}/detail/{pid}.html.gz"
        try:
            html = fetch(site, s, url, rel, "detail")
            if site in ("ke", "lianjia"):
                parsed = detail_ke_lianjia(site, pid, html)
                xq = {}
                if site == "ke":
                    xq_rel = f"xinfang/ke/xiangqing/{pid}.html.gz"
                    xq_url = f"https://zz.fang.ke.com/loupan/p_{pid}/xiangqing/"
                    try:
                        xq_html = fetch("ke", s, xq_url, xq_rel, "xiangqing")
                        xq = detail_ke_xiangqing(xq_html)
                    except Blocked:
                        raise
                    except Exception:
                        xq = {}
                else:
                    xq = ke_xiangqing_for(pid)
            elif site == "fang":
                parsed = detail_fang(html)
            else:
                parsed = detail_anjuke(html)
        except Blocked as e:
            with lock:
                blocked[site] = str(e)
                manifest["sites"][site]["blocked"] = {"stage": "detail", "reason": str(e), "at": now_iso()}
                save_manifest(manifest)
            print(f"[{site}] !!! BLOCKED at {pid}: {e}", flush=True)
            return
        except Exception as e:
            with lock:
                counter["fail"] += 1
                manifest["sites"][site].setdefault("detail_failed", {})[pid] = str(e)[:120]
                save_manifest(manifest)
            print(f"[{site}] FAIL {pid}: {str(e)[:100]}", flush=True)
            return
        # Merge into existing row (list-stage fields preserved).
        with lock:
            row = conn.execute("SELECT * FROM listings WHERE source=? AND source_id=?", (site, pid)).fetchone()
            if row is None:
                return
            old = dict(row)
            new_extra = merge_extra(old.get("extra_json"), parsed.get("extra_json") or {})
            if site == "ke" and xq:
                new_extra = merge_extra(json.dumps(new_extra, ensure_ascii=False), xq)
            old["extra_json"] = json.dumps({k: v for k, v in new_extra.items() if v not in (None, "")}, ensure_ascii=False)
            for k, v in parsed.items():
                if k == "extra_json" or v in (None, "", []):
                    continue
                if k in ("district_name",) and old.get(k):
                    continue
                old[k] = v
            # Extra field -> canonical columns
            if new_extra.get("building_type") and not old.get("building_type"):
                old["building_type"] = new_extra["building_type"]
            if new_extra.get("decoration") and not old.get("decoration"):
                old["decoration"] = new_extra["decoration"]
            if new_extra.get("property_kind") and not old.get("building_type"):
                old["building_type"] = new_extra["property_kind"]
            if new_extra.get("delivery_date") and not old.get("build_year"):
                old["build_year"] = year_of(new_extra["delivery_date"])
                new_extra["build_year_basis"] = "交房年份"
            if not old.get("build_year") and new_extra.get("open_date"):
                old["build_year"] = year_of(new_extra["open_date"])
                new_extra["build_year_basis"] = "开盘年份（无交房年份）"
            old["extra_json"] = json.dumps({k: v for k, v in new_extra.items() if v not in (None, "")}, ensure_ascii=False)
            old["raw_path"] = "raw/" + rel
            old["captured_at"] = now_iso()
            old["house_age"] = 0
            upsert_listing(conn, old)
            conn.commit()
            manifest["sites"][site].setdefault("detail_done", {})[pid] = rel
            counter["ok"] += 1
            if counter["ok"] % 25 == 0:
                save_manifest(manifest)
                print(f"detail ok={counter['ok']} fail={counter['fail']} elapsed={int(time.time()-t0)}s", flush=True)
        if counter["ok"] % 10 == 0:
            time.sleep(args.pause_seconds)

    import queue

    q: "queue.Queue[tuple[str, str, str]]" = queue.Queue()
    for t in tasks:
        q.put(t)

    def worker() -> None:
        while True:
            if q.empty():
                return
            try:
                site, pid, url = q.get_nowait()
            except Exception:
                return
            try:
                process(site, pid, url)
            except Exception as e:
                print(f"worker error {site}:{pid} {type(e).__name__}: {str(e)[:100]}", flush=True)
                print(traceback.format_exc()[-500:], flush=True)
            finally:
                q.task_done()
                time.sleep(args.delay + random.uniform(0, args.jitter))

    threads = [threading.Thread(target=worker, daemon=True) for _ in range(max(1, args.workers))]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    # propagate ke info to lianjia for any row still missing details
    if "lianjia" in manifest["sites"]:
        lj = manifest["sites"]["lianjia"].setdefault("detail_done", {})
        ke_done = manifest["sites"].get("ke", {}).get("detail_done", {})
        for pid in list(ke_done.keys()):
            if pid in lj:
                continue
            try:
                row = conn.execute("SELECT * FROM listings WHERE source='lianjia' AND source_id=?", (pid,)).fetchone()
                if row is None:
                    continue
                old = dict(row)
                # Only enrich rows whose own Lianjia detail page was actually fetched; otherwise keep
                # the project pending so a later detail run can still fetch its coordinates.
                if f"/lianjia/detail/{pid}.html.gz" not in str(old.get("raw_path") or ""):
                    continue
                ex = ke_xiangqing_for(pid)
                if not ex:
                    continue
                old["extra_json"] = json.dumps(merge_extra(old.get("extra_json"), ex), ensure_ascii=False)
                if ex.get("delivery_date") and not old.get("build_year"):
                    old["build_year"] = year_of(ex["delivery_date"])
                    e2 = merge_extra(old["extra_json"], {"build_year_basis": "交房年份（同贝壳项目页）"})
                    old["extra_json"] = json.dumps(e2, ensure_ascii=False)
                upsert_listing(conn, old)
                lj[pid] = "ke_xiangqing:" + pid
            except Exception:
                pass
        conn.commit()
    for site, reason in blocked.items():
        manifest["sites"][site]["blocked"] = {"stage": "detail", "reason": reason, "at": now_iso()}
    manifest["detail_updated_at"] = now_iso()
    save_manifest(manifest)
    n = conn.execute("SELECT COUNT(*) FROM listings WHERE property_type='xinfang'").fetchone()[0]
    conn.close()
    print(f"detail finished: ok={counter['ok']} fail={counter['fail']} blocked={blocked} rows={n}", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", choices=["list", "detail", "all"], default="list")
    ap.add_argument("--sites", default="ke,lianjia,fang,anjuke")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--delay", type=float, default=1.0)
    ap.add_argument("--jitter", type=float, default=0.35)
    ap.add_argument("--pause-seconds", type=float, default=15)
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    args.sites = [s.strip() for s in args.sites.split(",") if s.strip()]
    migrate_listings_schema("xinfang")
    manifest = load_manifest()
    if args.stage in ("list", "all"):
        stage_list(args, manifest)
    if args.stage in ("detail", "all"):
        stage_detail(args, manifest)


if __name__ == "__main__":
    main()

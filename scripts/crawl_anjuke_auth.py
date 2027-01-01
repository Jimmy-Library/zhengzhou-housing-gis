# -*- coding: utf-8 -*-
"""
Authenticated Anjuke (zhengzhou.anjuke.com) second-hand inventory crawler.

Uses the user-completed login session saved by work/login/login_helper.py
(work/login/state_anjuke.json).  The state file is equivalent to login
credentials — keep it local; never print, commit or share it.

Why partitioning
----------------
2026-12-31 probe (logged-in session): Anjuke shows a hard cap of total=3000
(50 pages x 60 cards) for ANY query, including a single district.  Results are
therefore split adaptively:
    district -> room type (b169..b174) -> unit-price band (up3037..up3043)
             -> area band (a163..a170)
A node whose reported total is below 3000 is a leaf and is crawled to the end.
A node still reporting 3000 is split further; only the deepest nodes are
allowed to stop at the cap and are flagged "capped" in the manifest.

URL form (verified): /sale/<district>/p<page>/<filter1>/<filter2>/...
Pagination must come BEFORE the filter tokens; /sale/<d>/<filter>/p2/ is
silently ignored by Anjuke and returns page 1 again.

Politeness / evidence
---------------------
* --delay seconds between page fetches (+ small jitter); --pause-every /
  --pause-seconds for periodic cool-downs;
* every HTML page is archived gzip under
  raw/anjuke/listings_auth/<district>/<filters>/pNNN.html.gz;
* every request is logged to work/db/anjuke.sqlite3:crawl_log; manifest in
  work/logs/manifest_anjuke_auth.json; resumable (already archived pages are
  not re-fetched unless page 1, which is needed for node discovery);
* a 58 anti-bot / captcha redirect stops the whole run immediately — no
  retries, no bypass.

Usage:
  python -X utf8 scripts/crawl_anjuke_auth.py --workers 2 --delay 1.1
  python -X utf8 scripts/crawl_anjuke_auth.py --districts 金水,二七 --delay 1.4
"""
from __future__ import annotations

import argparse
import json
import math
import random
import re
import sqlite3
import sys
import threading
import time
import traceback
from datetime import datetime
from pathlib import Path

import requests
from bs4 import BeautifulSoup

from common import (
    RAW, ROOT, init_db, log_fetch, migrate_listings_schema, now_iso, to_float,
    upsert_listing, write_gz, read_gz,
)

STATE = ROOT / "work" / "login" / "state_anjuke.json"
MANIFEST = ROOT / "work" / "logs" / "manifest_anjuke_auth.json"
RAW_DIR = RAW / "anjuke" / "listings_auth"
DOMAIN = "https://zhengzhou.anjuke.com"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept-Language": "zh-CN,zh;q=0.9",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Referer": "https://zhengzhou.anjuke.com/sale/",
}
PAGE_SIZE = 60
MAX_PAGES = 50

# Anjuke district slugs <-> canonical district names (matches common.ALL_DISTRICTS["anjuke"]).
DISTRICTS = [
    ("jinshui", "金水区"), ("erqic", "二七区"), ("zhengdongxinqu", "郑东新区"),
    ("zhongyuanb", "中原区"), ("guanchenga", "管城回族区"), ("xinzhengshi", "新郑市"),
    ("gaoxinqub", "高新区"), ("huiji", "惠济区"), ("zhongmou", "中牟县"),
    ("zzxingyangshi", "荥阳市"), ("jingkaiz", "经开区"), ("hangkongganga", "航空港区"),
    ("zzshangjiequ", "上街区"), ("xinmishi", "新密市"), ("gongyishi", "巩义市"),
    ("dengfengshi", "登封市"),
]
# Split dimensions, in order.
LEVELS = [
    [("b169", "一室"), ("b170", "二室"), ("b171", "三室"), ("b172", "四室"), ("b173", "五室"), ("b174", "五室以上")],
    [("up3037", "9千以下"), ("up3038", "9千-1万"), ("up3039", "1万-1.2万"), ("up3040", "1.2万-1.4万"),
     ("up3041", "1.4万-1.6万"), ("up3042", "1.6万-1.9万"), ("up3043", "1.9万以上")],
    [("a163", "50㎡以下"), ("a164", "50-70㎡"), ("a165", "70-90㎡"), ("a166", "90-120㎡"),
     ("a167", "120-150㎡"), ("a168", "150-200㎡"), ("a169", "200-300㎡"), ("a170", "300㎡以上")],
]
ORIENTATIONS = {"东", "南", "西", "北", "东南", "西南", "东北", "西北", "南北", "东西", "南北东", "南北西", "东南北", "西南北"}
CN_DISTRICT_SHORT = {
    "金水": "金水区", "二七": "二七区", "郑东新区": "郑东新区", "中原": "中原区", "管城": "管城回族区",
    "新郑": "新郑市", "高新区": "高新区", "惠济": "惠济区", "中牟": "中牟县", "荥阳": "荥阳市",
    "经开区": "经开区", "航空港": "航空港区", "上街": "上街区", "新密": "新密市", "巩义": "巩义市",
    "登封": "登封市", "郑州周边": "郑州周边",
}


class Blocked(Exception):
    pass


class LoginExpired(Exception):
    pass


class FetchError(Exception):
    pass


def load_session() -> requests.Session:
    if not STATE.exists():
        raise SystemExit(f"缺少登录态 {STATE}；请先运行 work/login/login_helper.py --site anjuke")
    st = json.loads(STATE.read_text(encoding="utf-8"))
    s = requests.Session()
    s.headers.update(HEADERS)
    for c in st.get("cookies", []):
        try:
            s.cookies.set(c["name"], c["value"], domain=c.get("domain"), path=c.get("path", "/"))
        except Exception:
            pass
    return s


def leaf_url(slug: str, filters: list[str], page: int) -> str:
    """Canonical Anjuke list URL.

    2026-12-31 probes:
      /sale/jinshui/                      /sale/jinshui/p2/
      /sale/jinshui/b169/                 /sale/jinshui/b169/
      /sale/jinshui/b169-up3037/          /sale/jinshui/b169-p2-up3037/
      /sale/jinshui/a163-b169/            /sale/jinshui/a163-b169-p2/
      /sale/jinshui/a163-b169-up3037/     /sale/jinshui/a163-b169-p2-up3037/
    => filters are hyphen-joined in canonical order area(a) -> room(b) -> unit-price(up);
       the page token sits between room(b) and price(up).  A wrong order silently
       ignores the extra filters or the page, so the order here is deliberate.
    """
    if not filters:
        return f"{DOMAIN}/sale/{slug}/" + (f"p{page}/" if page > 1 else "")
    def kind(tok: str) -> str:
        if tok.startswith("a"):
            return "a"
        if tok.startswith("b"):
            return "b"
        return "up"
    tokens = sorted(filters, key=lambda t: {"a": 0, "b": 1, "up": 2}[kind(t)])
    if page > 1:
        idx = max((i + 1 for i, t in enumerate(tokens) if kind(t) == "b"), default=0)
        tokens.insert(idx, f"p{page}")
    return f"{DOMAIN}/sale/{slug}/" + "-".join(tokens) + "/"


def leaf_key(filters: list[str]) -> str:
    return "__".join(filters) if filters else "all"


def detect_block(resp: requests.Response, html: str) -> None:
    url = resp.url or ""
    low = url.lower()
    if "login.anjuke.com" in low or "/login" in low:
        raise LoginExpired(f"被重定向到登录页：{url[:140]}")
    if "callback.58.com" in low or "antibot" in low or "verifycode" in low:
        raise Blocked(f"58 反爬验证码：{url[:140]}")
    if resp.status_code in (403, 429):
        raise Blocked(f"HTTP {resp.status_code}")
    if len(html) < 4000 and ("访问过于频繁" in html or "验证码" in html or "antibot" in html):
        raise Blocked("58 反爬验证码页")
    # A real list page always contains property cards or at least pagination.
    if "property" not in html and "anjuke" not in html.lower():
        raise FetchError(f"unexpected page (status={resp.status_code}, len={len(html)})")


def parse_info(html: str) -> tuple[int | None, int | None]:
    m = re.search(r"total:(\d+)", html)
    total = int(m.group(1)) if m else None
    # base pagination: /sale/p50/ ; filtered pagination: /sale/jinshui/a163-b169-p36/ or ...-p21-up3037/
    pages = [int(x) for x in re.findall(r"[-/]p(\d+)(?:[-/]|$)", html)]
    return total, (max(pages) if pages else None)


def parse_cards(html: str, page_no: int, filter_text: str, captured: str) -> list[dict]:
    soup = BeautifulSoup(html, "lxml")
    out: list[dict] = []
    for card in soup.select("div.property"):
        a = card.select_one("a.property-ex")
        href = (a.get("href") if a else "") or ""
        m = re.search(r"/prop/view/([A-Za-z0-9]+)", href)
        if not m:
            continue
        sid = m.group(1)
        h3 = card.select_one("h3.property-content-title-name")
        title = h3.get_text(" ", strip=True) if h3 else ""
        if not title:
            continue
        rec: dict = {
            "source": "anjuke", "source_id": sid, "captured_at": captured,
            "url": f"{DOMAIN}/prop/view/{sid}", "title": title,
            "city": "郑州", "property_type": "ershoufang", "list_page": page_no,
            "list_sort": filter_text, "raw_path": None,
        }
        # layout: "3 室 2 厅 2 卫"
        attr = card.select_one(".property-content-info-attribute")
        layout = re.sub(r"\s+", "", attr.get_text(" ", strip=True)) if attr else None
        if layout:
            rec["layout"] = layout
            bm = re.search(r"(\d+)室", layout)
            lm = re.search(r"(\d+)厅", layout)
            rec["bedrooms"] = int(bm.group(1)) if bm else None
            rec["living_rooms"] = int(lm.group(1)) if lm else None
        floor_text = None
        for p in card.select(".property-content-info-text"):
            t = " ".join(p.get_text(" ", strip=True).split())
            if not t:
                continue
            if "㎡" in t or "平米" in t:
                v = to_float(t)
                if v is not None:
                    rec["area_sqm"] = v
            elif "年建造" in t or re.search(r"\d{4}\s*年建", t):
                ym = re.search(r"(\d{4})", t)
                if ym:
                    rec["build_year"] = int(ym.group(1))
            elif "层" in t:
                floor_text = t
                fm = re.search(r"共\s*(\d+)\s*层", t)
                if fm:
                    rec["total_floors"] = int(fm.group(1))
            elif t.replace(" ", "") in ORIENTATIONS:
                rec["orientation"] = t.replace(" ", "")
        if floor_text:
            rec["floor_desc"] = floor_text
        comm = card.select_one(".property-content-info-comm-name")
        rec["community_name"] = comm.get_text(" ", strip=True) if comm else None
        spans = [s.get_text(" ", strip=True) for s in card.select(".property-content-info-comm-address span")]
        spans = [s for s in spans if s]
        address = None
        business = None
        district = None
        if len(spans) >= 3:
            district = spans[0]
            business = spans[1]
            address = "".join(spans[2:])
        elif len(spans) == 2:
            district = spans[0]
            business = spans[1]
        elif len(spans) == 1:
            district = spans[0]
        if district:
            rec["district_name"] = CN_DISTRICT_SHORT.get(district, district)
        if business:
            rec["business_area"] = business
        price_num = card.select_one(".property-price-total-num")
        price_text = card.select_one(".property-price-total")
        total_price = to_float(price_num.get_text(" ", strip=True)) if price_num else None
        if total_price is None and price_text:
            total_price = to_float(price_text.get_text(" ", strip=True))
        if total_price is not None:
            rec["total_price_wan"] = total_price
        avg = card.select_one(".property-price-average")
        if avg:
            up = to_float(avg.get_text(" ", strip=True))
            if up is not None:
                rec["unit_price_yuan_sqm"] = up
        tags = [t.get_text(" ", strip=True) for t in card.select(".property-content-info-tag") if t.get_text(" ", strip=True)]
        if tags:
            rec["tags_json"] = json.dumps(tags, ensure_ascii=False)
        img = card.select_one("img.lazy-img") or card.select_one("img")
        if img:
            src = img.get("data-src") or img.get("data-original") or img.get("src")
            if src and "nopic" not in src and src.startswith("http"):
                rec["image_url"] = src
        extra = {
            "floor_text": floor_text,
            "address": address,
            "tag_list": tags,
            "price_text": (price_text.get_text(" ", strip=True) if price_text else None),
            "unit_price_text": (avg.get_text(" ", strip=True) if avg else None),
            "list_origin": "Anjuke 二手房列表卡片",
        }
        rec["extra_json"] = json.dumps({k: v for k, v in extra.items() if v not in (None, "", [])}, ensure_ascii=False)
        out.append(rec)
    return out


class Crawler:
    def __init__(self, args, manifest: dict | None = None, lock: threading.Lock | None = None,
                 stop: threading.Event | None = None):
        self.args = args
        self.stop = stop or threading.Event()
        self.lock = lock or threading.Lock()
        self.manifest = manifest if manifest is not None else {
            "source": "anjuke", "started_at": now_iso(), "state": "running",
            "delay": args.delay, "workers": args.workers, "leaves": {},
            "records_total": 0, "pages_total": 0, "blocked": None,
        }
        if manifest is None and MANIFEST.exists() and not args.fresh:
            try:
                old = json.loads(MANIFEST.read_text(encoding="utf-8"))
                if old.get("source") == "anjuke":
                    old.update({"state": "running", "blocked": None, "resumed_at": now_iso(),
                                "delay": args.delay, "workers": args.workers})
                    self.manifest = old
            except Exception:
                pass
        self.session: requests.Session | None = None
        self.conn: sqlite3.Connection | None = None
        self.pages_this_worker = 0
        self.session = self._new_session()

    def _new_session(self) -> requests.Session:
        return load_session()

    def save_manifest(self) -> None:
        with self.lock:
            tmp = MANIFEST.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(self.manifest, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(MANIFEST)

    def note(self, msg: str) -> None:
        print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)

    def fetch(self, url: str, slug: str, filters: list[str], page: int) -> tuple[int | None, list[dict], str | None]:
        """Fetch one page (or reuse archived page), archive + log. Returns (total, records, raw_rel)."""
        fdir = RAW_DIR / slug / (leaf_key(filters) or "all")
        raw_path = fdir / f"p{page:03d}.html.gz"
        rel = str(raw_path.relative_to(ROOT)).replace("\\", "/")
        html = None
        if raw_path.exists() and page > 1:
            try:
                html = read_gz(raw_path)
            except Exception:
                html = None
        total = None
        records: list[dict] = []
        if html is None:
            for attempt in range(2):
                try:
                    resp = self.session.get(url, timeout=self.args.timeout, allow_redirects=True)
                    html = resp.text
                    detect_block(resp, html)
                    break
                except (Blocked, LoginExpired):
                    raise
                except Exception as e:  # network hiccup
                    if attempt == 1:
                        raise FetchError(str(e)[:140])
                    time.sleep(2.0)
            assert html is not None
            write_gz(raw_path, html)
            try:
                log_fetch(self.conn, "anjuke", url, rel, 200, True, f"anjuke sale p{page} {leaf_key(filters)}")
            except Exception:
                pass
            # pacing only for real network fetches
            self.pages_this_worker += 1
            if self.pages_this_worker % max(1, self.args.pause_every) == 0:
                self.note(f"已请求 {self.pages_this_worker} 页，主动暂停 {self.args.pause_seconds}s 降低风控概率")
                time.sleep(self.args.pause_seconds)
            else:
                time.sleep(self.args.delay + random.uniform(0, self.args.jitter))
        total, _ = parse_info(html)
        records = parse_cards(html, page, leaf_key(filters), now_iso())
        for rec in records:
            rec["raw_path"] = rel
        return total, records, rel

    def upsert(self, records: list[dict]) -> int:
        n = 0
        for rec in records:
            try:
                upsert_listing(self.conn, rec)
                n += 1
            except sqlite3.Error as e:
                self.note(f"DB error {rec.get('source_id')}: {str(e)[:80]}")
        if n:
            self.conn.commit()
        return n

    def crawl_node(self, slug: str, filters: list[str], depth: int) -> None:
        if self.stop.is_set():
            return
        key = leaf_key(filters)
        mkey = f"{slug}|{key}"
        with self.lock:
            info = self.manifest["leaves"].get(mkey, {})
        if info.get("done"):
            return
        base = leaf_url(slug, filters, 1)
        total, records, _ = self.fetch(base, slug, filters, 1)
        total, pages_seen = parse_info(read_gz(RAW_DIR / slug / (leaf_key(filters) or "all") / "p001.html.gz"))
        recs = self.upsert(records)
        capped = (total is not None and total >= 3000) or (pages_seen is not None and pages_seen >= MAX_PAGES)
        if capped and depth < len(LEVELS):
            with self.lock:
                self.manifest["leaves"][mkey] = {"url": base, "total": total, "split": True, "records": recs, "updated_at": now_iso()}
            self.save_manifest()
            if not filters:
                self.note(f"{slug} 命中 3000 上限，按房型拆分（{len(LEVELS[depth])} 个子查询）")
            for code, label in LEVELS[depth]:
                if self.stop.is_set():
                    return
                self.crawl_node(slug, filters + [code], depth + 1)
            with self.lock:
                self.manifest["leaves"][mkey].update({"done": True, "split_done": True, "updated_at": now_iso()})
            self.save_manifest()
            return
        # Leaf: crawl remaining pages.
        if capped:
            pages = MAX_PAGES
        elif pages_seen:
            pages = min(MAX_PAGES, pages_seen)
        elif total is not None:
            pages = min(MAX_PAGES, max(1, math.ceil(total / PAGE_SIZE)))
        else:
            pages = 1
        done_pages = 1
        leaf_records = len(records)
        for page in range(2, pages + 1):
            if self.stop.is_set():
                break
            try:
                _, page_records, _ = self.fetch(leaf_url(slug, filters, page), slug, filters, page)
            except FetchError as e:
                self.note(f"{mkey} p{page} FAILED {e}")
                continue
            n_new = self.upsert(page_records)
            leaf_records += len(page_records)
            done_pages = page
            if page % 5 == 0 or page == pages:
                self.note(f"{slug} {key} p{page}/{pages} cards={len(page_records)} upserted={n_new} total={total}")
            if not page_records:
                # do not stop on a single empty page (transient); mark and continue
                pass
        with self.lock:
            self.manifest["leaves"][mkey] = {
                "url": base, "total": total, "pages": pages, "pages_done": done_pages,
                "records": leaf_records, "capped": capped, "done": not self.stop.is_set(),
                "updated_at": now_iso(),
            }
        self.save_manifest()

    def run_worker(self, districts: list[tuple[str, str]]) -> None:
        # each worker gets its own DB connection and HTTP session
        self.conn = init_db("anjuke")
        self.session = self._new_session()
        try:
            for slug, name in districts:
                if self.stop.is_set():
                    break
                try:
                    self.note(f"=== {name} ({slug}) ===")
                    self.crawl_node(slug, [], 0)
                except (Blocked, LoginExpired) as e:
                    with self.lock:
                        self.manifest["blocked"] = {"reason": str(e), "at": now_iso(), "district": name}
                    self.note(f"!!! 停止：{e}")
                    self.stop.set()
                    break
                except Exception as e:
                    self.note(f"!!! {name} error: {type(e).__name__}: {str(e)[:120]}")
                    self.note(traceback.format_exc()[-1200:])
        finally:
            try:
                self.conn.close()
            except Exception:
                pass

def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--delay", type=float, default=1.1)
    ap.add_argument("--jitter", type=float, default=0.4)
    ap.add_argument("--timeout", type=float, default=35)
    ap.add_argument("--pause-every", type=int, default=120)
    ap.add_argument("--pause-seconds", type=float, default=20)
    ap.add_argument("--districts", default="", help="逗号分隔的中文区县短名，如 金水,二七（测试用）")
    ap.add_argument("--fresh", action="store_true")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    migrate_listings_schema("anjuke")
    crawler = Crawler(args)
    shared_manifest, shared_lock, shared_stop = crawler.manifest, crawler.lock, crawler.stop
    crawler.save_manifest()
    todo = DISTRICTS
    if args.districts:
        want = set(x.strip() for x in args.districts.split(",") if x.strip())
        todo = [(s, n) for s, n in DISTRICTS if n in want or n[:2] in want or n.replace("区", "") in want]
    groups: list[list[tuple[str, str]]] = [[] for _ in range(max(1, args.workers))]
    for i, d in enumerate(todo):
        groups[i % len(groups)].append(d)
    crawler.note(f"Anjuke 二手房：{len(todo)} 个区县，{args.workers} 个 worker，delay={args.delay}s，上限/查询=3000")
    threads = []
    for gi, g in enumerate(groups):
        if not g:
            continue
        c = Crawler(args, manifest=shared_manifest, lock=shared_lock, stop=shared_stop)
        t = threading.Thread(target=c.run_worker, args=(g,), name=f"anjuke-w{gi}", daemon=True)
        t.start()
        threads.append((c, t))
    for c, t in threads:
        t.join()
    merged = shared_manifest
    if merged.get("blocked"):
        merged["state"] = "blocked"
        merged["stopped_at"] = now_iso()
    else:
        merged["state"] = "done"
        merged["finished_at"] = now_iso()
    MANIFEST.write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8")
    con = sqlite3.connect(ROOT / "work" / "db" / "anjuke.sqlite3")
    total = con.execute("SELECT COUNT(*) FROM listings").fetchone()[0]
    merged["records_total"] = total
    MANIFEST.write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8")
    crawler.note(f"结束 state={merged['state']} records={total} blocked={merged.get('blocked')}")


if __name__ == "__main__":
    main()

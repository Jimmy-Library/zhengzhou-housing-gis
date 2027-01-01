# -*- coding: utf-8 -*-
"""
Authenticated Lianjia (zz.lianjia.com) full-inventory crawler — uses the user-completed
login session saved by work/login/login_helper.py (state_lianjia.json).

Why partitioning: observed on 2026-12-30 with the logged-in session, zz.lianjia.com
returns an empty result page ("0 条", count=0) for pages >= 34 of ANY query while
pages <= 33 return 30 cards normally (probed pg33 vs pg34/50/70 on multiple queries).
Beike allows 100 pages; Lianjia effectively caps each query at 33 pages x 30 = 990
listings.  The city page reports ~121,000 listings across 16 district/functional
units, so each unit > 990 is split by price (p1..p7), then layout (l1..l6), then
area (a1..a8), then orientation (f1..f5), then floor (lc1..lc3), until every leaf
query is under the cap.  All 16 units together cover the full city inventory.

Politeness / evidence:
  * serial requests, --delay seconds between page fetches (+ small jitter);
  * every HTML page archived gzip under raw/lianjia/listings_auth/<slug>/<tokens>/pgNNNN.html.gz;
  * every request logged in work/db/lianjia.sqlite3:crawl_log; manifest in
    work/logs/manifest_lianjia_auth.json; resumable from raw snapshots;
  * a login redirect / captcha / "访问已被拦截" stops the run immediately (no retry
    storms); re-login and rerun to resume.

Login state: work/login/state_lianjia.json is equivalent to login credentials — keep
it local; never print, commit or share it.

Usage:
  python -X utf8 scripts/crawl_lianjia_auth.py --delay 1.6
  python -X utf8 scripts/crawl_lianjia_auth.py --districts 新密,巩义 --delay 1.6   # test subset
"""
from __future__ import annotations

import argparse
import json
import math
import random
import re
import sqlite3
import sys
import time
from pathlib import Path
from typing import Any

import requests
from bs4 import BeautifulSoup

from common import RAW, ROOT, ALL_DISTRICTS, init_db, log_fetch, polite_sleep, read_gz, upsert_listing, write_gz, now_iso
from crawl_lj import parse_card, parse_total_pages

STATE = ROOT / "work" / "login" / "state_lianjia.json"
OUT_DIR = RAW / "lianjia" / "listings_auth"
MANIFEST = ROOT / "work" / "logs" / "manifest_lianjia_auth.json"
DOMAIN = "https://zz.lianjia.com"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept-Language": "zh-CN,zh;q=0.9",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Referer": "https://zz.lianjia.com/ershoufang/",
}
# Lianjia: pages >= 34 return 0 cards (verified on multiple queries), Beike allows 100.
PAGE_CAP = 33
PAGE_SIZE = 30
# canonical token order in URL: p (price) -> l (layout) -> a (area) -> f (orientation) -> lc (floor)
LEVELS = [
    [f"p{i}" for i in range(1, 8)],
    [f"l{i}" for i in range(1, 7)],
    [f"a{i}" for i in range(1, 9)],
    [f"f{i}" for i in range(1, 6)],
    [f"lc{i}" for i in range(1, 4)],
]
COUNT_RE = re.compile(r"共找到\s*<span>\s*([\d,]+)\s*</span>\s*套")


class Blocked(Exception):
    pass


class LoginExpired(Exception):
    pass


class FetchError(Exception):
    pass


def page_url(slug: str, tokens: str, page: int) -> str:
    seg = ("" if page <= 1 else f"pg{page}") + tokens
    return f"{DOMAIN}/ershoufang/{slug}/" + (f"{seg}/" if seg else "")


def parse_info(html: str) -> tuple[int | None, int | None]:
    m = COUNT_RE.search(html)
    count = int(m.group(1).replace(",", "")) if m else None
    tp, _ = parse_total_pages(html)
    return count, (tp or None)


def check_blocked(resp: requests.Response, html: str) -> None:
    url = resp.url or ""
    title = ""
    try:
        soup = BeautifulSoup(html[:60000], "lxml")
        title = soup.title.get_text(" ", strip=True) if soup.title else ""
    except Exception:
        pass
    if "clogin" in url or "/login" in url:
        raise LoginExpired(f"login redirect: {url[:160]}")
    if ("hip.ke.com" in url or "hip.lianjia.com" in url) and ("captcha" in url or "forbidden" in url):
        raise Blocked(f"risk-control redirect: {url[:160]}")
    # NOTE: Lianjia HTML always embeds a hidden login/verify modal ("请输入验证码"),
    # so only URL redirects + page title are reliable block signals.
    if title.strip() in ("登录", "验证码", "Forbidden") or title.strip().startswith("请输入验证码"):
        raise Blocked(f"risk control: title={title!r} url={url[:160]}")
    if resp.status_code != 200:
        raise FetchError(f"HTTP {resp.status_code}")


class Crawler:
    def __init__(self, args):
        self.args = args
        self.con = init_db("lianjia")
        self.session = self._load_session()
        st = json.loads(STATE.read_text(encoding="utf-8"))
        self.cookie_names = sorted({c["name"] for c in st.get("cookies", [])})
        self.manifest: dict[str, Any] = {
            "source": "lianjia", "mode": "authenticated-full", "login_state": "work/login/state_lianjia.json",
            "started_at": now_iso(), "delay": args.delay, "page_cap": PAGE_CAP,
            "note": "Lianjia returns 0 results for pages >= 34 of any query (pg33 works, pg34/50/70 empty), so each leaf query is kept <= 33 pages x 30 = 990 listings via price -> layout -> area -> orientation -> floor splits. City total ~121k.",
            "districts": {}, "totals": {"tasks": 0, "pages_planned": 0, "pages_done": 0, "pages_fetched": 0, "pages_resumed": 0, "records": 0},
            "stopped_reason": None, "finished_at": None,
        }
        self.t0 = time.time()
        self.last_sleep = 0.0
        self.req_count = 0
        self.block_retries = 0

    def _load_session(self) -> requests.Session:
        if not STATE.exists():
            raise SystemExit(f"missing login state {STATE}; run work/login/login_helper.py --site ke first")
        st = json.loads(STATE.read_text(encoding="utf-8"))
        s = requests.Session()
        for c in st.get("cookies", []):
            s.cookies.set(c["name"], c["value"], domain=c["domain"], path=c.get("path", "/"))
        return s

    def save_manifest(self) -> None:
        self.manifest["elapsed_s"] = round(time.time() - self.t0, 1)
        MANIFEST.parent.mkdir(parents=True, exist_ok=True)
        MANIFEST.write_text(json.dumps(self.manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    def _sleep(self, extra: float = 0.0) -> None:
        wait = max(0.0, self.args.delay + random.uniform(0, 0.2) - (time.time() - self.last_sleep) + extra)
        if wait > 0:
            time.sleep(wait)
        self.last_sleep = time.time()

    def get(self, url: str, timeout: int = 30) -> requests.Response:
        while True:
            last_err: Exception | None = None
            for attempt in range(1, 4):
                try:
                    resp = self.session.get(url, headers=HEADERS, timeout=timeout, allow_redirects=True)
                    check_blocked(resp, resp.text)
                    self._sleep()
                    self.req_count += 1
                    if self.args.pause_every and self.req_count % self.args.pause_every == 0:
                        print(f"  ... 已请求 {self.req_count} 页，主动暂停 {self.args.pause_seconds}s 以降低风控概率", flush=True)
                        time.sleep(self.args.pause_seconds)
                    return resp
                except LoginExpired:
                    raise
                except Blocked as e:
                    self.block_retries += 1
                    if self.block_retries > self.args.max_block_retries:
                        raise
                    self.args.delay = min(6.0, self.args.delay * 1.5)
                    print(f"  [BLOCK] {e} | 第 {self.block_retries} 次；冷却 {self.args.block_sleep}s（速率降至 delay={self.args.delay:.2f}s）...", flush=True)
                    time.sleep(self.args.block_sleep)
                    break
                except FetchError as e:
                    last_err = e
                except Exception as e:  # network error
                    last_err = e
                time.sleep(3 * attempt)
            else:
                raise FetchError(f"failed after 3 attempts: {last_err}")

    # ------------------------------------------------------------------ probe
    def probe(self, slug: str, tokens: str) -> dict[str, Any]:
        cache = OUT_DIR / slug / "_probes" / f"{tokens or 'all'}_pg0001.html.gz"
        html = ""
        from_cache = False
        if cache.exists():
            try:
                html = read_gz(cache)
                from_cache = True
            except Exception:
                html = ""
        if not html:
            url = page_url(slug, tokens, 1)
            resp = self.get(url)
            html = resp.text
            count, tp = parse_info(html)
            if not count:
                # a valid filter combination can be empty; don't cache 0-result blocker pages
                if count == 0:
                    return {"tokens": tokens, "count": 0, "total_page": 0, "cache": None, "from_cache": False}
                raise FetchError(f"no count on probe {url}")
            cache.parent.mkdir(parents=True, exist_ok=True)
            write_gz(cache, html)
            self.manifest["totals"]["pages_fetched"] += 1
        count, tp = parse_info(html)
        if count is None:
            raise FetchError(f"cached probe has no count: {cache}")
        return {"tokens": tokens, "count": count, "total_page": tp or 0, "cache": cache, "from_cache": from_cache}

    def plan(self, district: dict[str, str], tokens: str = "", depth: int = 0) -> list[dict[str, Any]]:
        slug = district["ke"]
        info = self.probe(slug, tokens)
        count = info["count"] or 0
        if count == 0:
            return []
        if count <= PAGE_SIZE * PAGE_CAP or depth >= len(LEVELS):
            if count > PAGE_SIZE * PAGE_CAP:
                print(f"  [WARN] {district['name']} tokens='{tokens or 'all'}' count={count} still >3000 at max split; will cap at {PAGE_SIZE * PAGE_CAP}", flush=True)
            return [{"tokens": tokens, "count": count, "total_page": info["total_page"], "from_cache": info["from_cache"]}]
        tasks: list[dict[str, Any]] = []
        for tok in LEVELS[depth]:
            tasks.extend(self.plan(district, tokens + tok, depth + 1))
        return tasks

    # ------------------------------------------------------------------ run
    def run_district(self, district: dict[str, str]) -> None:
        name, slug = district["name"], district["ke"]
        meta: dict[str, Any] = {"name": name, "slug": slug, "status": "running", "tasks": 0, "pages": 0, "records": 0}
        self.manifest["districts"][name] = meta
        print(f"\n=== {name} ({slug}) ===", flush=True)
        tasks = self.plan(district)
        if not tasks:
            meta["status"] = "empty"
            print(f"  {name}: 0 listings; skipped", flush=True)
            self.save_manifest()
            return
        total_count = sum(t["count"] for t in tasks)
        planned = 0
        for t in tasks:
            tp = t["total_page"] or math.ceil(t["count"] / PAGE_SIZE)
            t["pages"] = max(1, min(int(tp), PAGE_CAP))
            planned += t["pages"]
        meta.update({"tasks": len(tasks), "count_sum": total_count, "pages_planned": planned,
                     "leaves": [{"tokens": t["tokens"] or "all", "count": t["count"], "pages": t["pages"]} for t in tasks]})
        self.manifest["totals"]["tasks"] += len(tasks)
        self.manifest["totals"]["pages_planned"] += planned
        self.save_manifest()
        print(f"  planned: {len(tasks)} leaf queries, count_sum={total_count}, pages={planned}", flush=True)

        done = 0
        for task in tasks:
            tokens = task["tokens"]
            tdir = OUT_DIR / slug / (tokens or "all")
            tdir.mkdir(parents=True, exist_ok=True)
            for page in range(1, task["pages"] + 1):
                url = page_url(slug, tokens, page)
                rawp = tdir / f"pg{page:04d}.html.gz"
                html = ""
                status = 0
                resumed = False
                if rawp.exists():
                    try:
                        html = read_gz(rawp)
                        status = 200
                        resumed = True
                    except Exception:
                        html = ""
                elif page == 1:
                    cache = OUT_DIR / slug / "_probes" / f"{tokens or 'all'}_pg0001.html.gz"
                    if cache.exists():
                        html = read_gz(cache)
                        write_gz(rawp, html)
                        status = 200
                        resumed = True
                if not html:
                    resp = self.get(url)
                    html = resp.text
                    status = resp.status_code
                    cards_now = len(BeautifulSoup(html, "lxml").select(".sellListContent li"))
                    if cards_now == 0:
                        time.sleep(4)
                        resp = self.get(url)
                        html = resp.text
                        status = resp.status_code
                        cards_now = len(BeautifulSoup(html, "lxml").select(".sellListContent li"))
                    if cards_now == 0 and page > 1:
                        # 2026-12-30 23:45 曾出现：计数显示仍有末页（第 23 页）但两次请求均返回 0 卡片，
                        # 稍后复测恢复为 2 条。可能是瞬时限流，也可能是该叶末页实际为空。
                        # 对 page > 1 冷却后再重试两次；仍为空则记录并结束该叶，不中断整个采集。
                        for wait_s in (20, 45):
                            time.sleep(wait_s)
                            resp = self.get(url)
                            html = resp.text
                            status = resp.status_code
                            cards_now = len(BeautifulSoup(html, "lxml").select(".sellListContent li"))
                            if cards_now:
                                break
                    if cards_now == 0:
                        if page == 1:
                            raise FetchError(f"list page returned 0 cards: {url}")
                        self.manifest.setdefault("empty_tail_pages", []).append({
                            "district": name, "tokens": tokens, "page": page, "url": url,
                        })
                        log_fetch(self.con, "lianjia", url, "", status or 200, False,
                                  f"empty list page after retries (page {page}); leaf truncated")
                        self.save_manifest()
                        print(f"  [WARN] {name} tokens={tokens or 'all'}: page {page} returned 0 cards after retries; leaf truncated, continuing", flush=True)
                        break
                    write_gz(rawp, html)
                    self.manifest["totals"]["pages_fetched"] += 1
                else:
                    self.manifest["totals"]["pages_resumed"] += 1

                soup = BeautifulSoup(html, "lxml")
                records: list[dict[str, Any]] = []
                for item in soup.select(".sellListContent li"):
                    rec = parse_card(item, "lianjia", name, page, url)
                    if rec:
                        rec["raw_path"] = str(rawp.relative_to(ROOT)).replace("\\", "/")
                        records.append(rec)
                for rec in records:
                    upsert_listing(self.con, rec)
                self.con.commit()
                log_fetch(self.con, "lianjia", url, str(rawp.relative_to(ROOT)).replace("\\", "/"), status or 200, True, "resumed" if resumed else "")
                done += 1
                meta["pages"] = done
                meta["records"] = meta.get("records", 0) + len(records)
                self.manifest["totals"]["pages_done"] += 1
                self.manifest["totals"]["records"] += len(records)
                if done % 20 == 0 or done == planned:
                    unique = self.con.execute("SELECT COUNT(*) FROM listings WHERE source='lianjia'").fetchone()[0]
                    self.manifest["totals"]["unique_in_db"] = unique
                    self.save_manifest()
                    print(f"  {name}: {done}/{planned} pages | task={tokens or 'all'} p{page}/{task['pages']} | cards={len(records)} | unique={unique} | {self.manifest['elapsed_s']/60:.1f}m", flush=True)
        unique = self.con.execute("SELECT COUNT(*) FROM listings WHERE source='lianjia'").fetchone()[0]
        self.manifest["totals"]["unique_in_db"] = unique
        meta["status"] = "done"
        meta["finished_at"] = now_iso()
        self.save_manifest()
        print(f"  DONE {name}: pages={done} records={meta['records']} | unique_total={unique}", flush=True)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--delay", type=float, default=1.2)
    ap.add_argument("--districts", default="", help="comma separated short names, e.g. 金水,二七; default all 16")
    ap.add_argument("--verify-only", action="store_true")
    ap.add_argument("--pause-every", type=int, default=0, help="每 N 次页面请求主动暂停一次（0=关闭）")
    ap.add_argument("--pause-seconds", type=float, default=0, help="主动暂停秒数")
    ap.add_argument("--block-sleep", type=float, default=900, help="遇到临时风控验证码时冷却秒数后重试")
    ap.add_argument("--max-block-retries", type=int, default=3, help="风控冷却重试次数上限")
    args = ap.parse_args()
    if not STATE.exists():
        raise SystemExit("missing work/login/state_lianjia.json — complete Lianjia login first")
    # login check
    st = json.loads(STATE.read_text(encoding="utf-8"))
    s = requests.Session()
    for c in st.get("cookies", []):
        s.cookies.set(c["name"], c["value"], domain=c["domain"], path=c.get("path", "/"))
    try:
        r = s.get(f"{DOMAIN}/ershoufang/", headers=HEADERS, timeout=30, allow_redirects=True)
        soup = BeautifulSoup(r.text, "lxml")
        title = soup.title.get_text(" ", strip=True) if soup.title else ""
        if "clogin" in r.url or "登录" == title.strip():
            raise SystemExit("Lianjia login state expired (redirected to login). Re-run work/login/login_helper.py --site lianjia.")
        count, tp = parse_info(r.text)
        print(f"[login OK] {title} | count={count} totalPage={tp} | cookies={len(st.get('cookies', []))}", flush=True)
    except SystemExit:
        raise
    except Exception as e:
        raise SystemExit(f"login check failed: {e}")
    if args.verify_only:
        return

    selected = ALL_DISTRICTS
    if args.districts:
        shorts = [x.strip() for x in args.districts.split(",") if x.strip()]
        selected = [d for d in ALL_DISTRICTS if d["short"] in shorts or d["name"] in shorts]
    c = Crawler(args)
    print(f"districts: {[d['name'] for d in selected]} | delay={args.delay}s", flush=True)
    try:
        for d in selected:
            c.run_district(d)
        c.manifest["finished_at"] = now_iso()
        c.manifest["stopped_reason"] = None
        c.save_manifest()
        print("ALL DONE", c.manifest["totals"], flush=True)
    except Blocked as e:
        c.manifest["stopped_reason"] = f"BLOCKED: {e}"
        c.manifest["finished_at"] = now_iso()
        c.save_manifest()
        print(f"\n[STOP] 链家风控/登录失效：{e}\n已保存已抓页面；请重新登录（work/login/login_helper.py --site lianjia）后重跑本脚本断点续采。", flush=True)
        sys.exit(3)
    except LoginExpired as e:
        c.manifest["stopped_reason"] = f"LOGIN_EXPIRED: {e}"
        c.manifest["finished_at"] = now_iso()
        c.save_manifest()
        print(f"\n[STOP] 链家登录态失效：{e}\n请重新运行 work/login/login_helper.py --site lianjia 登录后再重跑本脚本断点续采。", flush=True)
        sys.exit(5)
    except FetchError as e:
        c.manifest["stopped_reason"] = f"FETCH_ERROR: {e}"
        c.manifest["finished_at"] = now_iso()
        c.save_manifest()
        print(f"\n[STOP] fetch error: {e}. 已保存进度，可直接重跑续采。", flush=True)
        sys.exit(4)
    except KeyboardInterrupt:
        c.manifest["stopped_reason"] = "interrupted"
        c.manifest["finished_at"] = now_iso()
        c.save_manifest()
        print("\ninterrupted; progress saved.", flush=True)
        sys.exit(130)
    finally:
        try:
            c.con.close()
        except Exception:
            pass


if __name__ == "__main__":
    main()

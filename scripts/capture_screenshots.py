"""Capture real browser screenshots for source evidence and the H5 gallery."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sqlite3
import sys
import time
from pathlib import Path

from common import RAW, ROOT, UA_DESKTOP, UA_MOBILE, now_iso, now_slug

SHOT_DIR = RAW / "screenshots"
MANIFEST = ROOT / "work" / "logs" / "screenshot_manifest.json"


def load_manifest() -> dict[str, dict]:
    if MANIFEST.exists():
        try:
            return {x["file"]: x for x in json.loads(MANIFEST.read_text(encoding="utf-8"))}
        except Exception:
            pass
    return {}


def save_manifest(data: dict[str, dict]) -> None:
    MANIFEST.parent.mkdir(parents=True, exist_ok=True)
    MANIFEST.write_text(json.dumps(list(data.values()), ensure_ascii=False, indent=2), encoding="utf-8")


def select_detail_rows(limit: int) -> list[dict]:
    con = sqlite3.connect(ROOT / "work" / "db" / "fang.sqlite3")
    con.row_factory = sqlite3.Row
    rows = [dict(r) for r in con.execute(
        "SELECT source_id,url,district_name,community_name,total_price_wan,unit_price_yuan_sqm FROM fang_details WHERE raw_path IS NOT NULL ORDER BY community_name,source_id"
    ).fetchall()]
    con.close()
    groups: dict[str, list[dict]] = {}
    for r in rows:
        groups.setdefault(r["district_name"] or "未标注", []).append(r)
    # Prioritise urban districts, then round-robin to spread the screenshot archive.
    order = ["金水区", "二七区", "中原区", "管城回族区", "惠济区", "上街区", "郑东新区", "高新区", "经开区", "航空港区"]
    keys = [k for k in order if k in groups] + [k for k in groups if k not in order]
    out = []
    i = 0
    while len(out) < limit:
        added = False
        for k in keys:
            if i < len(groups[k]):
                out.append(groups[k][i]); added = True
                if len(out) >= limit:
                    break
        if not added:
            break
        i += 1
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--detail-limit", type=int, default=120)
    parser.add_argument("--skip-details", action="store_true")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    SHOT_DIR.mkdir(parents=True, exist_ok=True)
    manifest = load_manifest()
    from playwright.sync_api import sync_playwright

    chromium = r"/usr/bin/chromium"
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, executable_path=chromium, args=["--disable-blink-features=AutomationControlled"])

        def shot(page, filename: str, title: str, kind: str, source: str, url: str, viewport: str) -> None:
            path = SHOT_DIR / filename
            page.screenshot(path=str(path), full_page=False)
            manifest[filename] = {
                "file": filename, "title": title, "kind": kind, "source": source,
                "url_original": url, "viewport": viewport, "captured_at": now_iso(),
                "bytes": path.stat().st_size,
            }
            print("SHOT", filename, path.stat().st_size, flush=True)

        # Desktop public list pages and login-wall evidence.
        desktop = browser.new_context(locale="zh-CN", timezone_id="Asia/Shanghai", viewport={"width": 1440, "height": 1000}, user_agent=UA_DESKTOP)
        page = desktop.new_page()
        desktop_items = [
            ("list_ke_p1.png", "贝壳找房 · 郑州二手房城市列表第 1 页（公开）", "list", "ke", "https://zz.ke.com/ershoufang/"),
            ("list_lianjia_p1.png", "链家 · 郑州二手房城市列表第 1 页（公开）", "list", "lianjia", "https://zz.lianjia.com/ershoufang/"),
            ("login_ke.png", "贝壳找房 · 列表第 2 页跳转登录（访问边界证据）", "login", "ke", "https://zz.ke.com/ershoufang/pg2/"),
            ("login_lianjia.png", "链家 · 列表第 2 页跳转登录（访问边界证据）", "login", "lianjia", "https://zz.lianjia.com/ershoufang/pg2/"),
        ]
        for filename, title, kind, source, url in desktop_items:
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=45000)
                page.wait_for_timeout(2200)
                shot(page, filename, title, kind, source, url, "1440x1000 desktop")
            except Exception as exc:
                print("ERROR desktop", url, str(exc)[:200], flush=True)
            time.sleep(1.2)
        desktop.close()

        # Mobile Fang pages.
        mobile = browser.new_context(locale="zh-CN", timezone_id="Asia/Shanghai", viewport={"width": 412, "height": 900}, user_agent=UA_MOBILE, is_mobile=True, has_touch=True, device_scale_factor=1)
        page = mobile.new_page()
        try:
            url = "https://m.fang.com/esf/zz/"
            page.goto(url, wait_until="domcontentloaded", timeout=45000); page.wait_for_timeout(2600)
            shot(page, "list_fang_p1.png", "房天下 · 郑州二手房移动端列表第 1 页（公开）", "list", "fang", url, "412x900 mobile")
        except Exception as exc:
            print("ERROR fang list", str(exc)[:200], flush=True)
        try:
            url = "https://m.fang.com/fangjia/zz/"
            page.goto(url, wait_until="domcontentloaded", timeout=45000); page.wait_for_timeout(2600)
            shot(page, "market_fang_zz.png", "房天下 · 郑州查房价月度走势（公开）", "market", "fang", url, "412x900 mobile")
        except Exception as exc:
            print("ERROR fang market", str(exc)[:200], flush=True)
        if not args.skip_details:
            rows = select_detail_rows(args.detail_limit)
            print("detail screenshots planned", len(rows), flush=True)
            for i, r in enumerate(rows, 1):
                sid = r["source_id"]
                filename = f"detail_fang_{sid}.png"
                url = r["url"]
                try:
                    page.goto(url, wait_until="domcontentloaded", timeout=40000)
                    page.wait_for_timeout(1500)
                    shot(page, filename, f"房天下详情 · {r['community_name'] or sid}（{r['district_name'] or '区域未标注'}）", "detail", "fang", url, "412x900 mobile")
                except Exception as exc:
                    print("ERROR detail", sid, str(exc)[:160], flush=True)
                if i % 20 == 0 or i == len(rows):
                    save_manifest(manifest)
                    print(f"PROGRESS screenshots {i}/{len(rows)}", flush=True)
                time.sleep(.35)
        mobile.close()
        browser.close()

    # Preserve the real Anjuke anti-bot page screenshot captured during probing.
    blocked_src = ROOT / "raw" / "bootstrap" / "anjuke_sale_browser.png"
    if blocked_src.exists():
        target = SHOT_DIR / "blocked_anjuke.png"
        shutil.copy2(blocked_src, target)
        manifest[target.name] = {
            "file": target.name, "title": "安居客 · 搜索页触发文字点选验证（访问边界证据）", "kind": "blocked",
            "source": "anjuke", "url_original": "https://zhengzhou.anjuke.com/sale/",
            "viewport": "1440x1000 desktop", "captured_at": "2026-12-30T12:00:00+08:00",
            "bytes": target.stat().st_size,
        }
    save_manifest(manifest)
    print("DONE screenshots", len(manifest), flush=True)


if __name__ == "__main__":
    main()

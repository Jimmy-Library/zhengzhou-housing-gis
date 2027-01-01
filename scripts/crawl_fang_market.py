"""Collect Fang's published Zhengzhou / district housing-price trend series.

The mobile market report pages embed three-year monthly reference-price series
and a published transaction-count series in pageConfig.  Values are a website
reference/asking price index, not official transaction prices.  We preserve the
raw pages and label all derived fields.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

import requests
from bs4 import BeautifulSoup

from common import (
    RAW, ROOT, URBAN_DISTRICTS, UA_MOBILE, clean, init_db, log_fetch, now_iso,
    write_gz,
)


def extract_config(html: str, key: str) -> dict | None:
    m = re.search(r"pageConfig\." + re.escape(key) + r"\s*=\s*(\{.*?\});", html)
    if not m:
        return None
    try:
        return json.loads(m.group(1))
    except Exception:
        return None


def period_to_iso(label: str) -> str:
    # "24-01" -> "2024-01"
    label = str(label).strip()
    m = re.match(r"(\d{2})-(\d{2})$", label)
    if m:
        return f"20{m.group(1)}-{m.group(2)}"
    if re.match(r"20\d{2}-\d{2}$", label):
        return label
    return label


def parse_report(html: str, is_city: bool) -> dict:
    soup = BeautifulSoup(html, "lxml")
    text = clean(soup.get_text(" ", strip=True))
    series = extract_config(html, "esfCityDealChartData3" if is_city else "areaChartData3")
    title = clean(soup.title.get_text(" ", strip=True)) if soup.title else ""
    # Latest reference price + MoM as displayed in the report header.
    latest_price = latest_mom = None
    if is_city:
        m = re.search(r"(?:二手房\s+)?([\d,]+)\s*元/平\s+\d+月参考均价\s+(-?[\d.]+)%\s*环比上月", text)
    else:
        m = re.search(r"(?:二手房\s+)?([\d,]+)\s*元/平\s+\d+月参考均价\s+(-?[\d.]+)%", text)
    if m:
        latest_price = float(m.group(1).replace(",", ""))
        latest_mom = float(m.group(2))
    # District headline transaction count / previous-month change.
    tx = re.search(r"(\d+)\s*套\s+\d+月成交\s+(-?[\d.]+)%\s*二手房房价走势", text)
    return {
        "title": title, "series": series, "latest_price": latest_price,
        "latest_mom_pct": latest_mom,
        "latest_transaction_count": int(tx.group(1)) if tx else None,
        "latest_transaction_mom_pct": float(tx.group(2)) if tx else None,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--delay", type=float, default=1.2)
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    out_dir = RAW / "fang" / "market"
    out_dir.mkdir(parents=True, exist_ok=True)
    s = requests.Session()
    headers = {"User-Agent": UA_MOBILE, "Accept-Language": "zh-CN,zh;q=0.9"}
    con = init_db("fang")
    manifest = {"source": "fang", "started_at": now_iso(), "pages": {}}
    pages = [("郑州市", "https://m.fang.com/fangjia/zz/", None, "fangjia_zz")] + [
        (d["name"], f"https://m.fang.com/fangjia/zz_list_{d['fang_id']}/", d, f"fangjia_zz_{d['fang_id']}")
        for d in URBAN_DISTRICTS
    ]
    for short_name, url, district, key in pages:
        path = out_dir / f"{key}.html.gz"
        try:
            if path.exists():
                html = __import__("common").read_gz(path)
                status = 200
                resumed = True
            else:
                resp = s.get(url, headers=headers, timeout=30)
                status = resp.status_code
                resp.encoding = "utf-8"
                html = resp.text
                resumed = False
                if status == 200 and len(html) > 10000:
                    write_gz(path, html)
                time.sleep(args.delay)
            report = parse_report(html, is_city=district is None)
            series = report["series"]
            if not series or "x" not in series or "y1" not in series:
                print("SKIP", short_name, "no chart series", report["title"])
                log_fetch(con, "fang_market", url, str(path.relative_to(ROOT)), status, False, "no chart series")
                continue
            rel = str(path.relative_to(ROOT)).replace("\\", "/")
            scope = district["name"] if district else "郑州市"
            n_price = n_tx = 0
            for x, y1, y2 in zip(series["x"], series["y1"], series.get("y2", [])):
                period = period_to_iso(str(x))
                if y1 is not None:
                    con.execute(
                        """INSERT OR REPLACE INTO price_trends
                        (source,scope,period,metric,value,unit,yoy_pct,mom_pct,evidence_url,raw_path,captured_at)
                        VALUES ('fang',?,?,'reference_price',?,'元/㎡',NULL,NULL,?,?,?)""",
                        (scope, period, float(y1), url, rel, now_iso()),
                    )
                    n_price += 1
                if y2 is not None and float(y2) > 0:
                    con.execute(
                        """INSERT OR REPLACE INTO price_trends
                        (source,scope,period,metric,value,unit,yoy_pct,mom_pct,evidence_url,raw_path,captured_at)
                        VALUES ('fang',?,?,'published_transactions',?,'套',NULL,NULL,?,?,?)""",
                        (scope, period, float(y2), url, rel, now_iso()),
                    )
                    n_tx += 1
            con.commit()
            if not resumed:
                log_fetch(con, "fang_market", url, rel, status, True, f"price_points={n_price}, tx_points={n_tx}")
            manifest["pages"][scope] = {
                "url": url, "title": report["title"], "raw_path": rel,
                "price_points": n_price, "transaction_points": n_tx,
                "latest_price": report["latest_price"], "latest_mom_pct": report["latest_mom_pct"],
                "latest_transaction_count": report["latest_transaction_count"],
                "latest_transaction_mom_pct": report["latest_transaction_mom_pct"],
            }
            print(scope, "price_points", n_price, "tx_points", n_tx, "latest", report["latest_price"], "mom", report["latest_mom_pct"], flush=True)
        except Exception as exc:
            print("ERROR", short_name, exc, flush=True)
            log_fetch(con, "fang_market", url, "", 0, False, f"error: {exc}")
    manifest["finished_at"] = now_iso()
    (ROOT / "work" / "logs" / "manifest_fang_market.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    con.close()


if __name__ == "__main__":
    main()

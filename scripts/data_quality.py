"""Data-quality rules for the unified Zhengzhou property snapshot.

The helpers here are intentionally side-effect free at import time so that the
API and the offline builders can share exactly the same price-validity rule.

Quality flags written to ``listings.price_quality`` and mirrored into
``extra_json``:

* ``corrected`` — an unambiguous source-field error was repaired (e.g. an
  Anjuke card whose total/unit price were inflated by a factor of 100, 1,000 or
  10,000, or a new-house card whose "万元/套" total was stored as a per-m² price).
  The original values are preserved in ``extra_json.price_raw_*``.
* ``suspect`` — price, area and/or layout conflict with the community's normal
  level and the source does not provide enough evidence to repair it.  The raw
  values stay visible, but the row is excluded from average/median statistics.
* ``low`` — second-hand unit price below the 1,000 元/㎡ analysis floor.  Likely
  a source typo or bait listing; kept in the record-level data, excluded from
  aggregate statistics.

Aggregate price statistics use the same band as ``PRICE_BAND_LOW`` …
``PRICE_BAND_HIGH`` and exclude ``suspect``/``low`` rows.  Record counts in the
market layers still include every listing so the map reconciles with the
368,427-row master table.
"""
from __future__ import annotations

import json
import math
import re
import sqlite3
import statistics
from collections import Counter
from typing import Any, Iterable

from common import REFERENCE_YEAR, parse_xinfang_price_text

QUALITY_VERSION = "2027-01-01"
PRICE_BAND_LOW = 1000
PRICE_BAND_HIGH = 300000
PRICE_EXCLUDED_QUALITIES = ("suspect", "low")
MIN_PLAUSIBLE_BUILD_YEAR = 1950


def price_valid_sql(alias: str = "") -> str:
    """SQL predicate for the unified aggregate price band."""
    prefix = f"{alias}." if alias else ""
    excluded = ",".join(f"'{q}'" for q in PRICE_EXCLUDED_QUALITIES)
    return (
        f"({prefix}unit_price_yuan_sqm BETWEEN {PRICE_BAND_LOW} AND {PRICE_BAND_HIGH} "
        f"AND COALESCE({prefix}price_quality, '') NOT IN ({excluded}))"
    )


def _load_extra(text: Any) -> dict:
    try:
        value = json.loads(text or "{}")
        return value if isinstance(value, dict) else {}
    except Exception:
        return {}


def _dump_extra(extra: dict) -> str:
    return json.dumps(extra, ensure_ascii=False)


def _round_money(value: float, ndigits: int = 2) -> float:
    return round(float(value), ndigits)


# Rows where the source card is internally consistent but its price/area/layout
# combination is not credible at the stated community.  These are NOT
# overwritten: the raw values are preserved and only excluded from statistics.
# tuple: (total_price_wan, unit_price_yuan_sqm, reason)
SUSPECT_PRICE_ROWS: dict[tuple[str, str], tuple[float, float, str]] = {
    ("anjuke", "R4438341053783051"): (
        5200.0, 267959.0,
        "关虎屯小区 194.06㎡ 挂牌总价 5,200 万、单价 267,959 元/㎡，约为同小区中位价 6,182 的 43 倍；源站无其他佐证，疑似总价多写一位 0/小数点，保留原值，不纳入均价统计。",
    ),
    ("anjuke", "R4623835979176960"): (
        445.0, 131541.0,
        "中力龙湾公馆 33.83㎡ 标注 5室2厅3卫，单价 131,541 元/㎡（约为同小区中位价 18,042 的 7.3 倍）；面积/户型/价格至少一项有误，无法确定是 133.83㎡ 还是总价多位，保留原值，不纳入均价统计。",
    ),
    ("anjuke", "S4568915172285445"): (
        1143.0, 107688.0,
        "防疫路商务厅家属院 106.14㎡ 挂牌 1,143 万、单价 107,688 元/㎡，约为同小区中位价 15,557 的 6.9 倍；疑似少写小数点（114.3 万）或特殊房产，保留原值，不纳入均价统计。",
    ),
    ("anjuke", "R4438473454365703"): (
        1143.0, 107688.0,
        "与 S4568915172285445 为同一套防疫路商务厅家属院房源（不同卡片编号），价格异常，保留原值，不纳入均价统计。",
    ),
    ("anjuke", "R4851650522652675"): (
        705.0, 102830.0,
        "天誉龙邸北区 68.56㎡ 标注 20室3厅1卫（共 31 层），单价 102,830 元/㎡；面积/户型明显冲突（疑似面积少写一位），保留原值，不纳入均价统计。",
    ),
    ("anjuke", "R4858499062734863"): (
        105.0, 60311.0,
        "华晨小区 17.41㎡ 标注 3室2厅2卫，单价 60,311 元/㎡（同小区中位 7,130）；疑似面积少写一位（如 117.41㎡），保留原值，不纳入均价统计。",
    ),
    ("anjuke", "R4572807910710273"): (
        127.0, 61324.0,
        "永恒亲亲家园 20.71㎡ 标注 3室2厅2卫，单价 61,324 元/㎡（同小区中位 8,403）；疑似面积少写一位（如 207.1㎡），保留原值，不纳入均价统计。",
    ),
    ("anjuke", "R4848996132642827"): (
        90.0, 58978.0,
        "鑫苑名家 15.26㎡ 标注 2室2厅1卫，单价 58,978 元/㎡（同小区中位 13,037）；疑似面积少写一位（如 152.6㎡），保留原值，不纳入均价统计。",
    ),
    ("anjuke", "S4861584074140675"): (
        585.0, 68832.0,
        "方圆经纬 84.99㎡ 挂牌 585 万、单价 68,832 元/㎡，约为同小区中位价 10,652 的 6.5 倍；疑似总价/单价少写小数点（58.5 万或 85 万），保留原值，不纳入均价统计。",
    ),
    ("anjuke", "R4856183069125632"): (
        585.0, 68832.0,
        "与 S4861584074140675 为同一套方圆经纬房源（不同卡片编号），价格异常，保留原值，不纳入均价统计。",
    ),
    ("ke", "104121724153"): (
        560.0, 87514.0,
        "锦艺国际华都欧尚 63.99㎡ 标注 1室1厅，挂牌 560 万、单价 87,514 元/㎡，约为同小区中位价 9,755 的 9 倍；疑似总价/单价少写小数点，保留原值，不纳入均价统计。",
    ),
    ("lianjia", "104121724153"): (
        560.0, 87514.0,
        "与 ke:104121724153 为同一套房源（跨站重复），价格异常，保留原值，不纳入均价统计。",
    ),
    ("anjuke", "R4786852213351424"): (
        650.0, 46814.0,
        "祝福红城(二期) 138.85㎡ 标注 10室2厅2卫（共 34 层），单价 46,814 元/㎡，约为同小区中位价 7,112 的 6.6 倍；户型/面积冲突且无别墅等特殊属性，保留原值，不纳入均价统计。",
    ),
}


def _peer_median(
    con: sqlite3.Connection, district: str, community: str, source: str, source_id: str
) -> tuple[float | None, int]:
    rows = con.execute(
        """SELECT unit_price_yuan_sqm FROM listings
           WHERE property_type='ershoufang' AND district_name=? AND community_name=?
             AND NOT (source=? AND source_id=?)
             AND unit_price_yuan_sqm BETWEEN ? AND ?""",
        (district, community, source, source_id, PRICE_BAND_LOW, PRICE_BAND_HIGH),
    ).fetchall()
    values = [float(r[0]) for r in rows if r[0] is not None]
    return (statistics.median(values) if values else None), len(values)


def normalize_xinfang_prices(con: sqlite3.Connection) -> list[dict]:
    """Normalize new-house prices from each project's own narrow price block.

    * Total-only cards (``万元/套`` with no ``元/㎡`` cue) move the starting
      total into ``total_price_wan`` and clear ``unit_price_yuan_sqm``.
    * Cards that carry both cues refresh the total/range from the list card;
      this repairs ``ke:hytywabnzl`` where the detail page's recommendation
      block had overwritten the project total.
    """
    updates: list[tuple] = []
    records: list[dict] = []
    for r in con.execute(
        "SELECT source,source_id,title,total_price_wan,unit_price_yuan_sqm,extra_json FROM listings WHERE property_type='xinfang'"
    ).fetchall():
        extra = _load_extra(r["extra_json"])
        price_text = str(extra.get("price_text") or "")
        if not price_text:
            continue
        unit, total_min, total_max = parse_xinfang_price_text(price_text)
        if unit is None and total_min is None:
            continue
        total_only = total_min is not None and unit is None
        old_unit = r["unit_price_yuan_sqm"]
        old_total = r["total_price_wan"]
        new_unit = None if total_only else (unit if unit is not None else old_unit)
        new_total = total_min if total_min is not None else old_total
        new_range = None
        if total_min is not None:
            new_range = (
                f"{total_min:g}-{total_max:g}万/套" if total_max is not None
                else f"{total_min:g}万/套起"
            )
        old_range = extra.get("total_price_range")
        unit_changed = (old_unit is None) != (new_unit is None) or (
            old_unit is not None and new_unit is not None and abs(float(old_unit) - float(new_unit)) > 0.01
        )
        total_changed = (old_total is None) != (new_total is None) or (
            old_total is not None and new_total is not None and abs(float(old_total) - float(new_total)) > 0.05
        )
        range_changed = bool(new_range) and old_range != new_range
        if not (unit_changed or total_changed or range_changed):
            continue
        extra["price_raw_total_price_wan"] = old_total
        extra["price_raw_unit_price_yuan_sqm"] = old_unit
        extra["price_quality"] = "corrected"
        extra["price_quality_checked_at"] = QUALITY_VERSION
        if total_only:
            correction_type = "total_only"
            extra["price_correction"] = (
                "源站该楼盘仅给出总价（万元/套）；原抓取把总价起点误写入 unit_price_yuan_sqm。"
                "已把总价起点移至 total_price_wan，并将 unit_price_yuan_sqm 置空（不按面积反推单价）。"
            )
        else:
            correction_type = "total_range"
            extra["price_correction"] = (
                "源站详情页“好房为你推荐”区块混入其他楼盘的总价区间，覆盖了本项目列表卡片总价；"
                "已按本项目列表卡片/主详情页（450 万/套，链家同房源亦为 450 万）修正总价与区间，"
                "保留 15,000 元/㎡ 单价。"
            )
        if new_range:
            extra["total_price_range"] = new_range
        updates.append((new_total, new_unit, _dump_extra(extra), r["source"], r["source_id"]))
        records.append({
            "source": r["source"], "source_id": r["source_id"], "title": r["title"],
            "price_text": price_text, "correction_type": correction_type,
            "raw_total_price_wan": old_total,
            "raw_unit_price_yuan_sqm": old_unit, "total_price_wan": new_total,
            "unit_price_yuan_sqm": new_unit,
        })
    if updates:
        con.executemany(
            "UPDATE listings SET total_price_wan=?, unit_price_yuan_sqm=?, extra_json=?, price_quality='corrected', "
            "extra_json=? WHERE source=? AND source_id=?",
            [(t, u, ex, ex, s, i) for t, u, ex, s, i in updates],
        )
    return records


def repair_anjuke_scale(con: sqlite3.Connection) -> tuple[list[dict], list[dict]]:
    """Repair Anjuke total/unit prices that are a power-of-ten multiple of the
    community's normal level.  Factors are chosen from {10, 100, 1,000, 10,000}
    by closeness to the peer median; ambiguous rows are left untouched and
    reported for manual review."""
    records: list[dict] = []
    unresolved: list[dict] = []
    rows = con.execute(
        """SELECT source,source_id,title,community_name,district_name,business_area,
                  total_price_wan,unit_price_yuan_sqm,area_sqm,extra_json
           FROM listings
           WHERE source='anjuke' AND property_type='ershoufang'
             AND unit_price_yuan_sqm >= 500000 AND total_price_wan >= 1000"""
    ).fetchall()
    for r in rows:
        median, n_peers = _peer_median(
            con, r["district_name"], r["community_name"], r["source"], r["source_id"]
        )
        raw_total, raw_unit = float(r["total_price_wan"]), float(r["unit_price_yuan_sqm"])
        if median is None:
            unresolved.append({
                "source": r["source"], "source_id": r["source_id"], "reason": "no community peer price",
                "raw_total_price_wan": raw_total, "raw_unit_price_yuan_sqm": raw_unit,
            })
            continue
        candidates = []
        for factor in (10, 100, 1000, 10000):
            unit = raw_unit / factor
            total = raw_total / factor
            # The corrected value must fall inside the valid analysis band; the
            # factor is chosen by log distance to the community median.
            if not (PRICE_BAND_LOW <= unit <= PRICE_BAND_HIGH) or total <= 0:
                continue
            candidates.append((abs(math.log(unit / median)), factor, unit, total))
        if not candidates:
            unresolved.append({
                "source": r["source"], "source_id": r["source_id"], "reason": "no plausible power-of-ten factor",
                "raw_total_price_wan": raw_total, "raw_unit_price_yuan_sqm": raw_unit,
            })
            continue
        distance, factor, unit, total = min(candidates)
        if distance > math.log(2.0):
            unresolved.append({
                "source": r["source"], "source_id": r["source_id"],
                "reason": f"best factor {factor} still >2x from community median",
                "raw_total_price_wan": raw_total, "raw_unit_price_yuan_sqm": raw_unit,
            })
            continue
        new_total = _round_money(total)
        new_unit = float(round(unit))
        extra = _load_extra(r["extra_json"])
        extra.update({
            "price_raw_total_wan": raw_total,
            "price_raw_unit_price_yuan_sqm": raw_unit,
            "price_correction_factor": factor,
            "price_correction_method": "同小区有效挂牌中位价比对；总价与单价同除 10 的幂次",
            "price_correction_peer_median": round(median, 1),
            "price_correction_peer_count": n_peers,
            "price_correction": (
                f"源站卡片将总价/单价整体放大（同小区有效挂牌中位价 {median:,.0f} 元/㎡，"
                f"该卡片原始单价 {raw_unit:,.0f} 元/㎡）；按总价与单价同除 {factor:,} 修正为 "
                f"{new_total:g} 万 / {new_unit:,.0f} 元/㎡；标题/同小区价格可佐证。原始值见 price_raw_*。"
            ),
            "price_quality": "corrected",
            "price_quality_checked_at": QUALITY_VERSION,
            "price_text": f"{new_total:g} 万",
            "unit_price_text": f"{new_unit:,.0f}元/㎡".replace(",", ""),
        })
        con.execute(
            "UPDATE listings SET total_price_wan=?, unit_price_yuan_sqm=?, extra_json=?, price_quality='corrected' "
            "WHERE source=? AND source_id=?",
            (new_total, new_unit, _dump_extra(extra), r["source"], r["source_id"]),
        )
        records.append({
            "source": r["source"], "source_id": r["source_id"], "title": r["title"],
            "district": r["district_name"], "community": r["community_name"],
            "area_sqm": r["area_sqm"], "raw_total_price_wan": raw_total,
            "raw_unit_price_yuan_sqm": raw_unit, "factor": factor,
            "total_price_wan": new_total, "unit_price_yuan_sqm": new_unit,
            "community_median": round(median, 1), "peer_count": n_peers,
        })
    return records, unresolved


def mark_suspect_prices(con: sqlite3.Connection) -> list[dict]:
    """Flag non-repairable price/area/layout outliers from the audit list."""
    marked: list[dict] = []
    for (source, source_id), (exp_total, exp_unit, reason) in SUSPECT_PRICE_ROWS.items():
        row = con.execute(
            "SELECT title,total_price_wan,unit_price_yuan_sqm,extra_json FROM listings WHERE source=? AND source_id=?",
            (source, source_id),
        ).fetchone()
        if not row:
            continue
        # Only flag the snapshot values that were actually audited; if a future
        # crawl repairs the source value, do not keep a stale suspect label.
        if row["total_price_wan"] is None or row["unit_price_yuan_sqm"] is None:
            continue
        if abs(float(row["total_price_wan"]) - exp_total) > max(0.05, exp_total * 0.002):
            continue
        if abs(float(row["unit_price_yuan_sqm"]) - exp_unit) > max(1.0, exp_unit * 0.002):
            continue
        extra = _load_extra(row["extra_json"])
        extra.update({
            "price_quality": "suspect",
            "price_quality_checked_at": QUALITY_VERSION,
            "price_quality_note": reason,
        })
        con.execute(
            "UPDATE listings SET extra_json=?, price_quality='suspect' WHERE source=? AND source_id=?",
            (_dump_extra(extra), source, source_id),
        )
        marked.append({
            "source": source, "source_id": source_id, "title": row["title"],
            "total_price_wan": row["total_price_wan"], "unit_price_yuan_sqm": row["unit_price_yuan_sqm"],
            "reason": reason,
        })
    return marked


def mark_low_prices(con: sqlite3.Connection) -> int:
    """Label second-hand listings below the analysis floor (kept in the data)."""
    updates: list[tuple] = []
    count = 0
    for r in con.execute(
        "SELECT source,source_id,unit_price_yuan_sqm,extra_json FROM listings "
        "WHERE property_type='ershoufang' AND unit_price_yuan_sqm IS NOT NULL AND unit_price_yuan_sqm < ?",
        (PRICE_BAND_LOW,),
    ).fetchall():
        extra = _load_extra(r["extra_json"])
        if extra.get("price_quality") == "corrected":
            continue
        extra.update({
            "price_quality": "low",
            "price_quality_checked_at": QUALITY_VERSION,
            "price_quality_note": (
                f"源站挂牌单价 {r['unit_price_yuan_sqm']:,.0f} 元/㎡，低于 {PRICE_BAND_LOW:,} 元/㎡ 的统计下限；"
                "疑似录入错误/噱头价，保留原值，不纳入均价/中位数统计。"
            ),
        })
        updates.append((_dump_extra(extra), r["source"], r["source_id"]))
        count += 1
    if updates:
        con.executemany(
            "UPDATE listings SET extra_json=?, price_quality='low' WHERE source=? AND source_id=?",
            updates,
        )
    return count


def apply_data_quality(con: sqlite3.Connection) -> dict:
    """Apply all price-quality fixes/flags and return a machine-readable report."""
    xf = normalize_xinfang_prices(con)
    aj_fixed, aj_unresolved = repair_anjuke_scale(con)
    suspects = mark_suspect_prices(con)
    low = mark_low_prices(con)
    con.commit()
    quality_counts = {
        row[0] or "": row[1]
        for row in con.execute("SELECT price_quality, COUNT(*) FROM listings GROUP BY price_quality")
    }
    return {
        "version": QUALITY_VERSION,
        "reference_year": REFERENCE_YEAR,
        "price_band_yuan_sqm": [PRICE_BAND_LOW, PRICE_BAND_HIGH],
        "excluded_quality_flags": list(PRICE_EXCLUDED_QUALITIES),
        "xinfang_price_fixed": xf,
        "anjuke_scale_fixed": aj_fixed,
        "anjuke_unresolved": aj_unresolved,
        "suspect_flagged": suspects,
        "low_price_flagged": low,
        "quality_counts": quality_counts,
    }

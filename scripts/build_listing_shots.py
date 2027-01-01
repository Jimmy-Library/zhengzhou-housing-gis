"""Build data/web/assets/listing_shots.js from captured real listing screenshots.

Source of truth:
1. data/web/listing_screenshots.json — compressed WebP screenshots captured from
   source websites (Fang / Anjuke mobile pages, plus legacy Fang PNGs compressed)
   and keyed by `source:source_id`.
2. raw/screenshots/detail_<source>_<id>.png — legacy archive PNGs, used only as a
   fallback when a listing has no compressed entry.

The map page reads window.ZZ_LISTING_SHOTS[key] and shows the source-page screenshot
as the first of its three images; listings without a real screenshot keep three
local archive cards.  Run this script after capturing new screenshots:
    python scripts/build_listing_shots.py
build_dataset.py calls the same function when rebuilding the dataset.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from common import DATA, RAW, ROOT

MANIFEST = DATA / "web" / "listing_screenshots.json"
LEGACY_DIR = RAW / "screenshots"
OUT = DATA / "web" / "assets" / "listing_shots.js"


def _manifest_items(data) -> list[dict]:
    items = data.get("items", data) if isinstance(data, dict) else data
    if isinstance(items, list):
        return [x for x in items if isinstance(x, dict)]
    if isinstance(items, dict):
        out = []
        for key, item in items.items():
            if isinstance(item, dict):
                item.setdefault("key", key)
                out.append(item)
        return out
    return []


def _url_exists(url: str) -> bool:
    rel = str(url or "").lstrip("/")
    if rel.startswith("screenshots/"):
        return (RAW / rel).exists()
    return (ROOT / rel).exists()


def build_listing_shots() -> dict[str, str]:
    mapping: dict[str, str] = {}
    if MANIFEST.exists():
        try:
            items = _manifest_items(json.loads(MANIFEST.read_text(encoding="utf-8")))
        except Exception:
            items = []
        for item in items:
            key, url = item.get("key"), item.get("url")
            if not key or not url or item.get("status", "ok") != "ok":
                continue
            if not _url_exists(str(url)):
                continue
            mapping[key] = url
    if LEGACY_DIR.exists():
        for png in sorted(LEGACY_DIR.glob("detail_*.png")):
            m = re.match(r"^detail_([a-z]+)_(.+)\.png$", png.name)
            if not m:
                continue
            key = f"{m.group(1)}:{m.group(2)}"
            mapping.setdefault(key, f"/screenshots/{png.name}")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(
        "window.ZZ_LISTING_SHOTS = " + json.dumps(mapping, ensure_ascii=False, separators=(",", ":")) + ";\n",
        encoding="utf-8",
    )
    return mapping


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    mapping = build_listing_shots()
    by_source: dict[str, int] = {}
    for key in mapping:
        by_source[key.split(":", 1)[0]] = by_source.get(key.split(":", 1)[0], 0) + 1
    print("listing_shots mapping:", len(mapping), "by source:", by_source, "->", OUT)

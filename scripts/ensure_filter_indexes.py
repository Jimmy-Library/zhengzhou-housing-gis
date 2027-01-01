# -*- coding: utf-8 -*-
"""Create/refresh the filter indexes on the delivered SQLite database.

Usage:
    python scripts/ensure_filter_indexes.py
    python scripts/ensure_filter_indexes.py --no-analyze

The build script (build_dataset.py) creates the same indexes for a fresh build;
this script upgrades an existing data/zz_property.sqlite3 in place.  Every
index is IF NOT EXISTS, so it is safe to run repeatedly.
"""
from __future__ import annotations

import argparse
import sqlite3
import sys
import time
from pathlib import Path

from common import DATA, ensure_filter_indexes


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", default=str(DATA / "zz_property.sqlite3"))
    parser.add_argument("--no-analyze", action="store_true")
    args = parser.parse_args()
    path = Path(args.db)
    if not path.exists():
        raise SystemExit(f"database not found: {path}")
    before_bytes = path.stat().st_size
    con = sqlite3.connect(path, timeout=120)
    before = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='index' AND name NOT LIKE 'sqlite_%'")}
    t0 = time.time()
    ensure_filter_indexes(con)
    con.commit()
    created = sorted(
        r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='index' AND name NOT LIKE 'sqlite_%'")
    )
    print(f"indexes: {len(before)} -> {len(created)} (new: {', '.join(sorted(set(created) - before)) or 'none'})", flush=True)
    if not args.no_analyze:
        con.execute("ANALYZE")
        con.commit()
        con.execute("PRAGMA optimize")
        con.commit()
    con.close()
    after_bytes = path.stat().st_size
    print(f"database: {before_bytes / 1048576:.1f} MiB -> {after_bytes / 1048576:.1f} MiB; took {time.time() - t0:.1f}s", flush=True)


if __name__ == "__main__":
    main()

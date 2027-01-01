# -*- coding: utf-8 -*-
"""Map every listing point to OSM subway stations within a walking radius.

The OSM POI layer has subway *stations* (204 unique names, 210 nodes); it does
not contain independent exit coordinates.  For the region filter category
"地铁口" we therefore use straight-line distance <= 1 km to a station point.
A listing can belong to more than one station catchment.

Run:
    python scripts/build_subway_mapping.py
"""
from __future__ import annotations

import argparse
import json
import math
import sqlite3
import sys
import time
from pathlib import Path

import numpy as np

from common import DATA

RADIUS_M = 1000.0


def load_station_points(poi_path: Path):
    poi = json.loads(poi_path.read_text(encoding="utf-8"))
    by_name: dict[str, list[tuple[float, float]]] = {}
    for f in poi.get("features", []):
        p = f.get("properties") or {}
        if p.get("category") != "subway_station":
            continue
        name = (p.get("name") or "").strip()
        coords = (f.get("geometry") or {}).get("coordinates") or []
        if not name or len(coords) < 2:
            continue
        by_name.setdefault(name, []).append((float(coords[0]), float(coords[1])))
    stations = [(name, lon, lat) for name, pts in by_name.items() for lon, lat in pts]
    return stations


def create_table(con: sqlite3.Connection) -> None:
    con.execute(
        """CREATE TABLE IF NOT EXISTS listing_subway (
            source TEXT NOT NULL, source_id TEXT NOT NULL, station TEXT NOT NULL,
            distance_m REAL, PRIMARY KEY (source, source_id, station)
        )"""
    )
    con.execute("CREATE INDEX IF NOT EXISTS idx_subway_station ON listing_subway(station, source, source_id)")


def build_subway_mapping(
    con: sqlite3.Connection,
    poi_path: Path | None = None,
    radius_m: float = RADIUS_M,
    *,
    quiet: bool = False,
) -> dict:
    """Rebuild listing_subway from listing_points and OSM subway stations."""
    t0 = time.time()
    poi_path = poi_path or (DATA / "geo" / "zz_osm_poi.geojson")
    stations = load_station_points(poi_path)
    if not stations:
        raise SystemExit("no subway_station features found in OSM POI layer")
    con.execute("DROP TABLE IF EXISTS listing_subway")
    create_table(con)
    names = np.array([s[0] for s in stations], dtype=object)
    slon = np.array([s[1] for s in stations], dtype=float)
    slat = np.array([s[2] for s in stations], dtype=float)
    points = con.execute(
        "SELECT source, source_id, lon, lat FROM listing_points WHERE lon IS NOT NULL AND lat IS NOT NULL"
    ).fetchall()
    if not points:
        raise SystemExit("no listing_points coordinates")
    lat_mean = math.radians(float(np.mean([p[3] for p in points])))
    # Equirectangular approximation is accurate enough at the 1 km scale.
    kx = 111320.0 * math.cos(lat_mean)
    ky = 110540.0
    rows: list[tuple] = []
    chunk = 20000
    for start in range(0, len(points), chunk):
        part = points[start:start + chunk]
        plon = np.array([p[2] for p in part], dtype=float)[:, None]
        plat = np.array([p[3] for p in part], dtype=float)[:, None]
        dx = (plon - slon[None, :]) * kx
        dy = (plat - slat[None, :]) * ky
        dist = np.sqrt(dx * dx + dy * dy)
        hit = dist <= radius_m
        if not hit.any():
            continue
        # Deduplicate same-name station nodes per listing, keeping the nearest.
        best: dict[tuple[int, str], float] = {}
        for ci in np.where(hit.any(axis=0))[0]:
            col = hit[:, ci]
            ridx = np.where(col)[0]
            nm = names[ci]
            for ri in ridx:
                key = (int(ri), nm)
                d = float(dist[ri, ci])
                if key not in best or d < best[key]:
                    best[key] = d
        for (ri, nm), d in best.items():
            src, sid, _, _ = part[ri]
            rows.append((src, sid, nm, round(d, 1)))
    con.executemany(
        "INSERT OR REPLACE INTO listing_subway(source, source_id, station, distance_m) VALUES (?,?,?,?)",
        rows,
    )
    con.execute("ANALYZE")
    con.commit()
    covered = con.execute("SELECT COUNT(DISTINCT source || '|' || source_id) FROM listing_subway").fetchone()[0]
    stats = {
        "radius_m": radius_m,
        "stations": len(set(s[0] for s in stations)),
        "station_nodes": len(stations),
        "links": len(rows),
        "listings_covered": covered,
        "listings_total": len(points),
        "seconds": round(time.time() - t0, 1),
    }
    if not quiet:
        print(f"subway mapping {stats}", flush=True)
    return stats


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", default=str(DATA / "zz_property.sqlite3"))
    parser.add_argument("--radius", type=float, default=RADIUS_M)
    args = parser.parse_args()
    con = sqlite3.connect(args.db, timeout=120)
    try:
        build_subway_mapping(con, radius_m=args.radius)
    finally:
        con.close()


if __name__ == "__main__":
    main()

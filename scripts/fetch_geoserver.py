"""Download the official GeoServer binary in parallel byte ranges and extract it."""
from __future__ import annotations

import concurrent.futures
import os
import shutil
import sys
import time
import zipfile
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
URL = "https://download.osgeo.org/geoserver/2.28.2/geoserver-2.28.2-bin.zip"
TOTAL = 123841044
CHUNK = 2 * 1024 * 1024


def fetch(idx: int) -> int:
    start = idx * CHUNK
    end = min(TOTAL - 1, start + CHUNK - 1)
    part = ROOT / "tools" / "downloads" / "gs_parts" / f"part_{idx:03d}"
    expected = end - start + 1
    if part.exists() and part.stat().st_size == expected:
        return expected
    for attempt in range(5):
        try:
            r = requests.get(URL, headers={"User-Agent": "Mozilla/5.0", "Range": f"bytes={start}-{end}"},
                             timeout=(15, 75))
            if r.status_code == 206 and len(r.content) == expected:
                part.write_bytes(r.content)
                return expected
        except Exception as exc:
            print("retry", idx, attempt, str(exc)[:100], flush=True)
        time.sleep(2 + attempt * 2)
    raise RuntimeError(f"chunk {idx} failed")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    dl = ROOT / "tools" / "downloads"
    parts = dl / "gs_parts"
    parts.mkdir(parents=True, exist_ok=True)
    n = (TOTAL + CHUNK - 1) // CHUNK
    t0 = time.time()
    done = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        futures = {pool.submit(fetch, i): i for i in range(n)}
        for fut in concurrent.futures.as_completed(futures):
            done += fut.result()
            print(f"bytes {done}/{TOTAL} ({done/TOTAL*100:.1f}%) elapsed {time.time()-t0:.1f}s", flush=True)
    out = dl / "geoserver-2.28.2-bin.zip"
    with open(out, "wb") as f:
        for i in range(n):
            f.write((parts / f"part_{i:03d}").read_bytes())
    with zipfile.ZipFile(out) as z:
        bad = z.testzip()
        if bad:
            raise RuntimeError("zip CRC failed: " + bad)
        z.extractall(ROOT / "tools")
    print("GeoServer extracted", flush=True)


if __name__ == "__main__":
    main()

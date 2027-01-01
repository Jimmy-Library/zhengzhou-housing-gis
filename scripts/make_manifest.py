"""Create a SHA-256 manifest for raw archives, exports, geodata and source code."""
from __future__ import annotations

import csv
import hashlib
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    files: list[Path] = []
    for pattern in [
        "raw/**/*.gz", "raw/**/*.png", "raw/**/*.webp", "data/zz_*", "data/geo/*.geojson", "data/geo/*.json",
        "data/geoserver/shapefiles/*",
        "data/web/*.html", "data/web/*.js", "data/web/*.json", "data/web/assets/*",
        "data/web/vendor/**/*.js", "data/web/vendor/**/*.css", "scripts/*.py", "scripts/*.ps1",
        "docs/*.md", "docs/previews/*.png", "requirements.txt", "README.md",
    ]:
        for p in ROOT.glob(pattern):
            if p.is_file() and p not in files:
                files.append(p)
    out = ROOT / "data" / "file_manifest.csv"
    with open(out, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["path", "bytes", "sha256", "modified_utc"])
        for p in sorted(files, key=lambda x: str(x.relative_to(ROOT)).lower()):
            rel = str(p.relative_to(ROOT)).replace("\\", "/")
            w.writerow([rel, p.stat().st_size, digest(p), datetime.fromtimestamp(p.stat().st_mtime, timezone.utc).isoformat(timespec="seconds")])
    print("manifest rows", len(files), "->", out)


if __name__ == "__main__":
    main()

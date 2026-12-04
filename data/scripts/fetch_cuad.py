"""Download CUAD v1 from its official Zenodo record and select a demo subset of contracts.

Source:  Contract Understanding Atticus Dataset (CUAD) v1, The Atticus Project, CC BY 4.0
         https://zenodo.org/records/4595826

Output (git-ignored):
  data/raw/cuad/CUAD_v1.zip          the original archive
  data/raw/cuad/CUAD_v1.json         expert labels (SQuAD format)
  data/raw/cuad/selected/*.pdf       the demo subset
  data/raw/cuad/selected/manifest.json

Run with an isolated interpreter (the archive is third-party data):
  apps/api/.venv/Scripts/python.exe -I data/scripts/fetch_cuad.py --count 40
"""

import argparse
import hashlib
import json
import sys
import urllib.request
import zipfile
from collections import defaultdict
from pathlib import Path

import pymupdf as fitz

RECORD_API = "https://zenodo.org/api/records/4595826"
REPO = Path(__file__).resolve().parents[2]
OUT = REPO / "data" / "raw" / "cuad"
CREDIT = "CUAD v1, The Atticus Project (CC BY 4.0), https://www.atticusprojectai.org/cuad"


def download(dest: Path) -> None:
    with urllib.request.urlopen(RECORD_API, timeout=30) as r:
        record = json.load(r)
    f = next(x for x in record["files"] if x["key"] == "CUAD_v1.zip")
    url, expected = f["links"]["self"], f["checksum"]  # "md5:..."
    print(f"downloading {f['key']} ({f['size'] / 1e6:.0f} MB) ...", flush=True)
    tmp = dest.with_suffix(".part")
    md5 = hashlib.md5()
    with urllib.request.urlopen(url, timeout=60) as r, open(tmp, "wb") as out:
        while chunk := r.read(1 << 20):
            out.write(chunk)
            md5.update(chunk)
    algo, digest = expected.split(":", 1)
    if algo == "md5" and md5.hexdigest() != digest:
        tmp.unlink()
        sys.exit("checksum mismatch; download discarded")
    tmp.rename(dest)
    print("download verified", flush=True)


def select(zip_path: Path, count: int) -> None:
    sel_dir = OUT / "selected"
    sel_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path) as z:
        json_name = next(n for n in z.namelist() if n.endswith("CUAD_v1.json"))
        labels = json.loads(z.read(json_name))
        (OUT / "CUAD_v1.json").write_bytes(z.read(json_name))
        titles = {d["title"] for d in labels["data"]}

        by_category: dict[str, list[str]] = defaultdict(list)
        for name in sorted(z.namelist()):
            if "/full_contract_pdf/" in name and name.lower().endswith(".pdf"):
                stem = Path(name).stem
                if stem in titles:
                    by_category[Path(name).parent.name].append(name)

        chosen: list[dict] = []
        cats = sorted(by_category)
        cursor = {c: 0 for c in cats}
        while len(chosen) < count and any(cursor[c] < len(by_category[c]) for c in cats):
            for cat in cats:
                if len(chosen) >= count:
                    break
                while cursor[cat] < len(by_category[cat]):
                    name = by_category[cat][cursor[cat]]
                    cursor[cat] += 1
                    data = z.read(name)
                    try:
                        doc = fitz.open(stream=data, filetype="pdf")
                        pages, chars = doc.page_count, sum(len(p.get_text()) for p in doc)
                    except Exception:
                        continue
                    if 2 <= pages <= 35 and chars >= 4000 and chars / pages >= 800:  # real text layer
                        out = sel_dir / Path(name).name
                        out.write_bytes(data)
                        chosen.append({"file": out.name, "cuad_title": Path(name).stem, "category": cat,
                                       "pages": pages, "licence": "CC BY 4.0", "source": CREDIT})
                        break

    (sel_dir / "manifest.json").write_text(json.dumps(chosen, indent=2), encoding="utf-8")
    print(f"selected {len(chosen)} contracts across {len({c['category'] for c in chosen})} categories")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--count", type=int, default=40)
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    zip_path = OUT / "CUAD_v1.zip"
    if not zip_path.exists():
        download(zip_path)
    select(zip_path, args.count)


if __name__ == "__main__":
    main()

"""
Build an AquaSmart image-metadata CSV from a PUBLIC image dataset you have
downloaded yourself (class-per-folder layout). No images are created or altered.

    python build_image_metadata.py --root ~/Downloads/TigerShrimpBD --group Shrimp \
        --dataset "TigerShrimpBD" --url https://data.mendeley.com/datasets/9dj4sk5d55 \
        --license "<copy exact licence from the dataset page>" \
        --out ../data/image_metadata/AquaSmart_Shrimp_Image_Metadata.csv

Every row gets Label_Type = Suspected_Visual, Expert_Verification_Status = Pending,
Lab_Confirmation_Status = Not_Tested, Data_Source = Public_Dataset. A visual label
is never a confirmed diagnosis. Splits are stratified by class and grouped by
file hash so exact duplicates never straddle train/test.
"""
import argparse, csv, hashlib, random
from pathlib import Path

EXT = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}


def size(path):
    try:
        from PIL import Image
        with Image.open(path) as im:
            return im.size
    except Exception:
        return ("", "")


def main():
    ap = argparse.ArgumentParser()
    for a in ("--root", "--group", "--dataset", "--url", "--license", "--out"):
        ap.add_argument(a, required=True)
    ap.add_argument("--mapping", default=str(Path(__file__).resolve().parent.parent / "data/image_metadata/AquaSmart_Image_Class_Mapping.csv"))
    ap.add_argument("--seed", type=int, default=2026)
    a = ap.parse_args()
    mapping = {}
    with open(a.mapping, newline="") as f:
        for r in csv.DictReader(f):
            if r["Species_Group"] == a.group:
                mapping[r["Source_Class"].strip().lower()] = r["AquaSmart_Class"]
    root = Path(a.root).expanduser()
    files = sorted(p for p in root.rglob("*") if p.suffix.lower() in EXT and p.is_file())
    seen, rows = {}, []
    for p in files:
        h = hashlib.sha256(p.read_bytes()).hexdigest()
        if h in seen:
            print(f"duplicate skipped: {p} == {seen[h]}")
            continue
        seen[h] = p
        cls = p.parent.name
        w, hgt = size(p)
        rows.append(dict(Species_Group=a.group, Species="", Farm_ID="", Tank_ID="", Capture_Timestamp="",
                         File_Path=str(p.relative_to(root)), File_SHA256=h, Width_PX=w, Height_PX=hgt,
                         Source_Dataset=a.dataset, Source_URL=a.url, Source_License=a.license, Source_Class=cls,
                         AquaSmart_Class=mapping.get(cls.strip().lower(), "UNMAPPED_" + cls),
                         Label_Type="Suspected_Visual", Predicted_Class="", Prediction_Confidence="",
                         Expert_Verification_Status="Pending", Lab_Confirmation_Status="Not_Tested",
                         Data_Source="Public_Dataset"))
    rnd = random.Random(a.seed)
    by_cls = {}
    for r in rows:
        by_cls.setdefault(r["AquaSmart_Class"], []).append(r)
    for lst in by_cls.values():
        rnd.shuffle(lst)
        n = len(lst)
        for i, r in enumerate(lst):
            r["Data_Split"] = "Train" if i < 0.7 * n else "Validation" if i < 0.85 * n else "Test"
    for i, r in enumerate(rows):
        r["Image_ID"] = f"AQS-IMG-{a.group[:2].upper()}-{i + 1:06d}"
    cols = ["Image_ID"] + [c for c in rows[0] if c != "Image_ID"] if rows else []
    with open(a.out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)
    print(f"{len(rows)} images -> {a.out}; unmapped classes:",
          sorted({r['AquaSmart_Class'] for r in rows if r['AquaSmart_Class'].startswith('UNMAPPED')}))


if __name__ == "__main__":
    main()

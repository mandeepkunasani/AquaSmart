"""Dataset file validation. Files are only PARSED as data — never imported,
unpickled or executed. ZIP archives are inspected without extraction."""
from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path, PurePosixPath

import pandas as pd

from app.core.config import settings

TABULAR = {".csv", ".xlsx", ".json"}
IMAGE = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
ALLOWED = TABULAR | {".zip"} | IMAGE
# Anything that could be executed, imported or deserialised into code is rejected outright.
FORBIDDEN_IN_ZIP = {".py", ".pyc", ".sh", ".bat", ".cmd", ".exe", ".dll", ".so", ".js", ".jar", ".pkl", ".pickle",
                    ".joblib", ".ipynb", ".ps1", ".php", ".rb", ".pl", ".html", ".htm", ".svg"}
LABEL_HINTS = ("label", "risk_level", "status", "class", "mode", "response")
KNOWN_RANGES = {"Dissolved_Oxygen_MG_L": (0, 25), "pH": (0, 14), "Water_Temperature_C": (0, 45),
                "Salinity_PPT": (0, 45), "Turbidity_NTU": (0, 1000), "Ammonia_MG_L": (0, 20), "Nitrite_MG_L": (0, 20)}
MAGIC = {".png": b"\x89PNG", ".jpg": b"\xff\xd8\xff", ".jpeg": b"\xff\xd8\xff", ".bmp": b"BM", ".zip": b"PK\x03\x04",
         ".xlsx": b"PK\x03\x04"}


class ValidationError(ValueError):
    pass


def check_extension_and_magic(filename: str, head: bytes) -> str:
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED:
        raise ValidationError(f"Unsupported file type '{ext}'. Allowed: {', '.join(sorted(ALLOWED))}")
    magic = MAGIC.get(ext)
    if magic and not head.startswith(magic):
        raise ValidationError(f"File content does not match its '{ext}' extension")
    if ext == ".webp" and not (head[:4] == b"RIFF" and head[8:12] == b"WEBP"):
        raise ValidationError("File content does not match its '.webp' extension")
    return ext


def _tabular_summary(df: pd.DataFrame) -> tuple[dict, dict]:
    n = len(df)
    miss = df.isna().sum()
    summary = {
        "rows": n, "columns": int(df.shape[1]), "column_names": [str(c) for c in df.columns][:300],
        "duplicate_rows": int(df.duplicated().sum()),
        "missing_values": {str(c): int(v) for c, v in miss.items() if v},
        "missing_pct_overall": round(float(miss.sum() / max(n * max(df.shape[1], 1), 1) * 100), 3),
        "out_of_range": {}, "warnings": [],
    }
    id_cols = [c for c in df.columns if str(c).lower().endswith("_id") and str(c).lower() in ("record_id", "session_id", "window_id", "image_id", "weather_id")]
    for c in id_cols:
        d = int(df[c].duplicated().sum())
        if d:
            summary["warnings"].append(f"{d} duplicate values in identifier column {c}")
    for c, (lo, hi) in KNOWN_RANGES.items():
        if c in df.columns:
            s = pd.to_numeric(df[c], errors="coerce").dropna()
            bad = int(((s < lo) | (s > hi)).sum())
            if bad:
                summary["out_of_range"][c] = bad
    if "Data_Source" in df.columns:
        summary["data_source_values"] = sorted(map(str, df["Data_Source"].dropna().unique()))[:20]
    if "Timestamp" in df.columns:
        ts = pd.to_datetime(df["Timestamp"], errors="coerce")
        summary["unparseable_timestamps"] = int(ts.isna().sum() - df["Timestamp"].isna().sum())
        if ts.notna().any():
            summary["time_range"] = [str(ts.min()), str(ts.max())]
    if summary["duplicate_rows"]:
        summary["warnings"].append(f"{summary['duplicate_rows']} fully duplicated rows")
    labels = {}
    for c in df.columns:
        lc = str(c).lower()
        if any(h in lc for h in LABEL_HINTS) and df[c].nunique(dropna=True) <= 30:
            labels[str(c)] = {str(k): int(v) for k, v in df[c].value_counts(dropna=False).items()}
    return summary, labels


def _read_tabular(raw: bytes, ext: str) -> pd.DataFrame:
    if ext == ".csv":
        return pd.read_csv(io.BytesIO(raw), low_memory=False)
    if ext == ".xlsx":
        return pd.read_excel(io.BytesIO(raw), engine="openpyxl")     # openpyxl never evaluates macros/formulas
    if ext == ".json":
        data = json.loads(raw.decode("utf-8"))
        if isinstance(data, dict):
            data = data.get("records") or data.get("data") or [data]
        return pd.json_normalize(data)
    raise ValidationError(ext)


def _inspect_zip(raw: bytes) -> tuple[dict, dict]:
    try:
        zf = zipfile.ZipFile(io.BytesIO(raw))
    except zipfile.BadZipFile:
        raise ValidationError("Corrupt ZIP archive")
    infos = zf.infolist()
    if len(infos) > settings.MAX_ZIP_ENTRIES:
        raise ValidationError("ZIP contains too many entries")
    total = 0
    by_ext, by_folder, bad = {}, {}, []
    for i in infos:
        p = PurePosixPath(i.filename)
        if p.is_absolute() or ".." in p.parts or "\\" in i.filename:
            raise ValidationError(f"Unsafe path in ZIP: {i.filename}")
        if (i.external_attr >> 16) & 0o170000 == 0o120000:
            raise ValidationError(f"Symbolic link in ZIP is not allowed: {i.filename}")
        if i.is_dir():
            continue
        total += i.file_size
        if i.compress_size and i.file_size / i.compress_size > 200:
            raise ValidationError("Suspicious compression ratio (possible ZIP bomb)")
        ext = p.suffix.lower()
        if ext in FORBIDDEN_IN_ZIP:
            bad.append(i.filename)
        by_ext[ext or "<none>"] = by_ext.get(ext or "<none>", 0) + 1
        if ext in IMAGE and len(p.parts) >= 2:
            by_folder[p.parts[-2]] = by_folder.get(p.parts[-2], 0) + 1
    if total > settings.MAX_ZIP_UNCOMPRESSED_MB * 1024 * 1024:
        raise ValidationError("ZIP uncompressed size exceeds limit")
    if bad:
        raise ValidationError(f"ZIP contains executable/script/serialised files which are never accepted: {bad[:5]}")
    summary = {"zip_entries": len(infos), "uncompressed_bytes": total, "files_by_extension": by_ext,
               "image_count": sum(v for k, v in by_ext.items() if k in IMAGE), "warnings": []}
    if summary["image_count"] and not by_folder:
        summary["warnings"].append("Images are not organised in class sub-folders; labels must come from a metadata CSV")
    return summary, ({"image_class_folders": by_folder} if by_folder else {})


def validate_bytes(filename: str, raw: bytes) -> dict:
    """Returns {"status": "passed"|"passed_with_warnings"|"failed", "summary": {...}, "labels": {...}}."""
    try:
        ext = check_extension_and_magic(filename, raw[:16])
        if ext in TABULAR:
            try:
                df = _read_tabular(raw, ext)
            except ValidationError:
                raise
            except Exception as e:  # parse errors
                raise ValidationError(f"Could not parse {ext} file: {type(e).__name__}")
            if df.empty:
                raise ValidationError("File contains no rows")
            summary, labels = _tabular_summary(df)
        elif ext == ".zip":
            summary, labels = _inspect_zip(raw)
        else:
            summary, labels = {"image_count": 1, "warnings": []}, {}
    except ValidationError as e:
        return {"status": "failed", "summary": {"error": str(e)}, "labels": {}}
    warn = summary.get("warnings") or summary.get("out_of_range") or summary.get("unparseable_timestamps")
    return {"status": "passed_with_warnings" if warn else "passed", "summary": summary, "labels": labels}

import json
import re
from datetime import datetime
from pathlib import Path
from statistics import mean
from rapidfuzz.distance import Levenshtein
from rapidfuzz.fuzz import ratio

ACCURACY_METRICS = ("cer", "wer", "nik_exact", "nama_exact", "nama_similarity",
                    "tempat_lahir_exact", "tanggal_lahir_exact", "alamat_exact",
                    "alamat_similarity", "pekerjaan_exact", "missing_field_rate",
                    "average_ocr_confidence")

FIELDS = ("nik", "nama", "tempat_lahir", "tanggal_lahir", "alamat", "pekerjaan")

def normalize(text: str) -> str:
    return " ".join(str(text).upper().split())


def cer(reference, hypothesis) -> float | None:
    return Levenshtein.distance(reference, hypothesis)/len(reference) if reference else None


def wer(reference: str, hypothesis: str) -> float | None:
    return cer(reference.split(), hypothesis.split())


def match_fields(lines) -> dict[str, str]:
    """Evaluation-only label matcher, no character repair or production parsing."""
    fields = {}
    labels = {"NIK": "nik", "NAMA": "nama", "ALAMAT": "alamat", "PEKERJAAN": "pekerjaan"}
    for line in lines:
        text = normalize(line.text)
        birth = re.match(r"TEMPAT(?:/|,| )*TGL(?:\.| )*LAHIR\s*:?\s*(.*)", text)
        if birth:
            value = birth.group(1)
            m = re.search(r"(\d{2}[-/]\d{2}[-/]\d{4})", value)
            if m:
                try:
                    fields["tanggal_lahir"] = datetime.strptime(m[1].replace("/", "-"), "%d-%m-%Y").date().isoformat()
                except ValueError:
                    pass
                fields["tempat_lahir"] = value[:m.start()].strip(" ,:")
            continue
        for label, field in labels.items():
            m = re.match(r"^"+label+r"(?:\s*:\s*|\s+)(.+)$", text)
            if m:
                fields[field] = m[1].strip()
    return fields


def load_truth(path: Path | None) -> dict:
    if path is None:
        return {}
    items = json.loads(Path(path).read_text())
    if not isinstance(items, list):
        raise ValueError("ground_truth_must_be_list")
    result = {}
    for item in items:
        filename = item["filename"]
        if filename in result:
            raise ValueError("duplicate_ground_truth_filename")
        result[filename] = item
    return result


def evaluate(result, truth: dict | None) -> dict[str, float]:
    if truth is None:
        return {}
    predicted = match_fields(result.lines)
    metrics = {}
    expected = {k: normalize(v) for k,v in truth.get("fields", {}).items() if k in FIELDS and v is not None and str(v).strip()}
    for field, value in expected.items():
        actual = normalize(predicted.get(field, ""))
        metrics[field+"_exact"] = float(actual == value)
        if field in {"nama", "alamat"}:
            metrics[field+"_similarity"] = ratio(value, actual)/100
    if expected:
        metrics["missing_field_rate"] = sum(not predicted.get(k) for k in expected)/len(expected)
    transcript = truth.get("transcription")
    if transcript:
        actual = normalize(" ".join(line.text for line in result.lines))
        metrics["cer"] = cer(normalize(transcript), actual)
        metrics["wer"] = wer(normalize(transcript), actual)
    return metrics


def aggregate(rows: list[dict]) -> dict[str, float]:
    keys = {k for row in rows for k in row if k not in {"scenario", "image_id", "repeat"}}
    return {**dict.fromkeys(ACCURACY_METRICS), **{key: mean(row[key] for row in rows if row.get(key) is not None)
            for key in keys if any(row.get(key) is not None for row in rows)}}

"""Central label definitions. Fuzzy matching is restricted to label prefixes."""
from dataclasses import dataclass
import re
from rapidfuzz.fuzz import ratio
from .normalizer import normalize_label
from .spatial_parser import TextRow

LABELS = {
    "nik": ("NIK",), "nama_lengkap": ("Nama Lengkap", "Nama"),
    "birth": ("Tempat/Tgl Lahir", "Tempat Tanggal Lahir"),
    "jenis_kelamin": ("Jenis Kelamin",), "golongan_darah": ("Gol. Darah", "Gol Darah"),
    "alamat": ("Alamat",), "rt_rw": ("RT/RW",),
    "kelurahan_desa": ("Kel/Desa", "Kelurahan/Desa"), "kecamatan": ("Kecamatan",),
    "agama": ("Agama",), "status_perkawinan": ("Status Perkawinan",),
    "pekerjaan": ("Pekerjaan",), "kewarganegaraan": ("Kewarganegaraan",),
    "berlaku_hingga": ("Berlaku Hingga",),
}
PATTERNS = {
    "nik": r"N\s*[I1]\s*K(?:\s*/\s*NIS)?", "nama_lengkap": r"(?:NAMA|NARNA|N\s+IMA)(?:\s+LENGKAP)?",
    "birth": r"TEMPAT\s*[/,]?\s*(?:TGL\.?|TANGGAL)\s*LAHIR",
    "jenis_kelamin": r"JENIS\s+KELAMIN", "golongan_darah": r"GOL\s*\.?\s*DARAH",
    "alamat": r"ALAMAT", "rt_rw": r"RT\s*/\s*RW",
    "kelurahan_desa": r"KEL(?:URAHAN)?\s*[/.,]\s*DESA", "kecamatan": r"KECAMATAN",
    "agama": r"AGAMA", "status_perkawinan": r"STATUS\s+PERKAWINAN",
    "pekerjaan": r"PEKERJAAN", "kewarganegaraan": r"KEWARGANEGARAAN",
    "berlaku_hingga": r"BERLAKU\s+HINGGA",
}
COMPILED = {name: re.compile(r"(?<!\w)(?:"+pattern+r")(?=\s|:|$)", re.I)
            for name, pattern in PATTERNS.items()}


@dataclass(frozen=True)
class LabelMatch:
    field: str
    start: int
    end: int
    strategy: str
    similarity: float | None = None


def detect_labels(row: TextRow, threshold: float = 85.) -> tuple[list[LabelMatch], bool]:
    found = []
    for field, pattern in COMPILED.items():
        for match in pattern.finditer(row.text):
            prefix = row.text[:match.start()].strip(" :|;")
            suffix = row.text[match.end():].lstrip()
            contextual_pair = field == "golongan_darah" and COMPILED["jenis_kelamin"].match(row.text)
            if prefix and not suffix.startswith(":") and not contextual_pair:
                continue
            if prefix and not suffix.startswith(":") and COMPILED[field].match(row.text):
                continue
            observed = match[0]
            strategy = ("exact" if observed in LABELS[field] else
                        "normalized" if normalize_label(observed) in {normalize_label(a) for a in LABELS[field]}
                        else "regex")
            found.append(LabelMatch(field, match.start(), match.end(), strategy))
    if found:
        return sorted(found, key=lambda m: m.start), False
    # Only the beginning of a row is eligible; never fuzzy-match identity values.
    colon = row.text.find(":")
    prefixes = [(row.text[:colon], colon)] if 0 < colon <= 40 else []
    if not prefixes:
        tokens = list(re.finditer(r"\S+", row.text))
        prefixes = [(row.text[:m.end()], m.end()) for m in tokens[:3] if m.end() < len(row.text)]
    scores = []
    for prefix, end in prefixes:
        for name, aliases in LABELS.items():
            score = max(ratio(normalize_label(prefix), normalize_label(alias)) for alias in aliases)
            if score >= threshold:
                scores.append((score, name, end))
    if not scores:
        return [], False
    scores.sort(reverse=True)
    best = scores[0]
    if any(score >= best[0]-2 and name != best[1] for score, name, _ in scores):
        return [], True
    return [LabelMatch(best[1], 0, best[2], "fuzzy", best[0]/100)], False

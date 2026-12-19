"""Spatial/text candidates only. No identity value guessing or OCR calls."""
from dataclasses import dataclass
import re
from rapidfuzz.distance import Levenshtein
from .field_labels import detect_labels, LabelMatch
from .normalizer import normalize_label, normalize_nik
from .spatial_parser import TextRow, can_continue

HEADER = re.compile(r"^(PROVINSI(?=\s|:|DKI\b)|KOTA(?=\s|:)|KABUPATEN(?=\s|:))\s*:?\s*(.+)$", re.I)
FOOTER = re.compile(r"^(?:TANDA TANGAN|DITERBITKAN|DICETAK|[0-9]{1,2}[-/.][0-9]{1,2}[-/.][0-9]{4})", re.I)


@dataclass
class Candidate:
    value: str
    sources: list[int]
    strategy: str
    similarity: float | None = None
    value_sources: list[int] | None = None


def recover_identity_labels(rows, matches):
    """Recover damaged short labels only within a well-supported KTP header."""
    fields = {match.field for group in matches for match in group}
    if len(fields & {'birth','jenis_kelamin','alamat','rt_rw','kelurahan_desa','kecamatan',
                     'agama','status_perkawinan','pekerjaan','kewarganegaraan','berlaku_hingga'}) < 3:
        return
    if 'nik' not in fields and not any(HEADER.match(row.text) for row in rows[:5]):
        return
    body = next((index for index, group in enumerate(matches)
                 if any(match.field in {'birth','jenis_kelamin','alamat','rt_rw','kelurahan_desa','kecamatan'} for match in group)), None)
    if body is None:
        return
    if 'nik' not in fields:
        for index, row in enumerate(rows[:body]):
            if matches[index]:
                continue
            number = re.search(r'([0-9][0-9 .-]{14,})$', row.text)
            if number is None or not re.fullmatch(r'[0-9]{16}', normalize_nik(number[1])):
                continue
            prefix = normalize_label(row.text[:number.start(1)])
            if not prefix or (2 <= len(prefix) <= 4 and Levenshtein.distance(prefix,'NIK') <= 1):
                matches[index] = [LabelMatch('nik',0,number.start(1),'regex')]
    identifiers = [index for index, group in enumerate(matches)
                   if any(match.field == 'nik' for match in group)]
    if 'nama_lengkap' in fields or not identifiers:
        return
    label_left = min((row.box[0] for row,group in zip(rows,matches) if group and row.box),default=None)
    for index in range(min(identifiers)+1, body):
        row = rows[index]
        if matches[index]:
            continue
        if (label_left is not None and row.box and row.box[0] > label_left+3*row.height
                and any(ch.isalpha() for ch in row.text)
                and all(ch.isalpha() or ch.isspace() or ch in ".,'’-/()" for ch in row.text)
                and can_continue(rows[min(identifiers)],row) and can_continue(row,rows[body])):
            matches[index] = [LabelMatch('nama_lengkap',0,0,'spatial')]
            continue
        if label_left is not None and row.box and row.box[0] > label_left+2*row.height:
            continue
        label = re.match(r'^(N\s*AMO|N\s*UMA|NARE|MA)(?=\s|:|$)',row.text,re.I)
        if label and (label[1].upper() != 'MA' or row.text[label.end():].lstrip().startswith(':')):
            matches[index] = [LabelMatch('nama_lengkap',0,label.end(),'regex')]


def candidate_end(row: TextRow, start: int, end: int) -> int:
    """Once a value starts, a wide empty gap separates the photo/footer column."""
    previous = None
    for lo,hi,source in row.spans:
        if hi <= start or lo >= end or not row.text[max(lo,start):min(hi,end)].strip(' :|;'):
            continue
        fragment = next(f for f in row.fragments if f.source == source)
        if previous is not None and previous.box and fragment.box:
            gap = fragment.box[0]-previous.box[2]
            if gap > 3*min(previous.height, fragment.height):
                return lo
        previous = fragment
    return end


def extract_candidates(rows: list[TextRow], threshold: float) -> tuple[dict[str, list[Candidate]], list[tuple[str, str | None]], set[str]]:
    matches, warnings = [], []
    for row in rows:
        found, ambiguous = detect_labels(row, threshold)
        matches.append(found)
        if ambiguous:
            warnings.append(("AMBIGUOUS_LABEL", None))
    recover_identity_labels(rows,matches)
    left_edges = [row.box[0] for row, group in zip(rows, matches) if group and row.box]
    if left_edges:
        label_left = min(left_edges)
        for index, row in enumerate(rows):
            if (row.box and row.box[0] > label_left+3*row.height and ":" not in row.text
                    and not any(match.field in {'nik','nama_lengkap'} and match.strategy in {'regex','spatial'}
                                for match in matches[index])):
                # Indented value/continuation text is not a new missing-colon label.
                matches[index] = []
    candidates: dict[str, list[Candidate]] = {}
    fields = {match.field for group in matches for match in group}
    first_body = next((i for i, group in enumerate(matches) if group), len(rows))
    for index, row in enumerate(rows):
        # Header extraction only above body labels; never mine addresses for a province.
        header = HEADER.match(row.text) if index < first_body else None
        if header:
            field = "provinsi" if header[1].upper() == "PROVINSI" else "kabupaten_kota"
            value = header[2] if field == "provinsi" else header[1].upper()+" "+header[2]
            candidates.setdefault(field, []).append(Candidate(value, row.sources(0, len(row.text)), "exact"))
        for position, match in enumerate(matches[index]):
            end = matches[index][position+1].start if position+1 < len(matches[index]) else len(row.text)
            if match.field in {'nik', 'kewarganegaraan', 'berlaku_hingga', 'jenis_kelamin',
                               'golongan_darah', 'pekerjaan', 'agama', 'status_perkawinan'}:
                end = candidate_end(row, match.end, end)
            value = row.text[match.end:end].strip(" :|;")
            sources = row.sources(match.start, end)
            value_sources = []
            value_x = None
            if value:
                start = row.text.find(value, match.end, end)
                value_sources = row.sources(start, start+len(value))
                for lo, hi, source in row.spans:
                    if lo <= start < hi:
                        fragment = next(f for f in row.fragments if f.source == source)
                        if fragment.box:
                            # A line box does not expose character positions. Only a
                            # separate value fragment gives a reliable value column.
                            value_x = fragment.box[0]
                        break
            previous = row
            # Empty label -> next aligned row; address -> bounded adjacent continuation rows.
            if position == len(matches[index])-1 and (not value or match.field == "alamat"):
                for following in range(index+1, min(index+5, len(rows))):
                    next_row = rows[following]
                    if matches[following] or HEADER.match(next_row.text) or FOOTER.match(next_row.text):
                        break
                    if not can_continue(previous, next_row, value_x):
                        break
                    value = (value+" "+next_row.text).strip()
                    sources.extend(next_row.sources(0, len(next_row.text)))
                    value_sources.extend(next_row.sources(0, len(next_row.text)))
                    previous = next_row
                    if match.field != "alamat":
                        break
            if value:
                candidates.setdefault(match.field, []).append(Candidate(value, sorted(set(sources)),
                    match.strategy, match.similarity, sorted(set(value_sources))))
    return candidates, warnings, fields

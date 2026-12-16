"""Spatial/text candidates only. No identity value guessing or OCR calls."""
from dataclasses import dataclass
import re
from .field_labels import detect_labels
from .spatial_parser import TextRow, can_continue

HEADER = re.compile(r"^(PROVINSI|KOTA|KABUPATEN)\s*:?\s+(.+)$", re.I)
FOOTER = re.compile(r"^(?:TANDA TANGAN|DITERBITKAN|DICETAK|[0-9]{1,2}[-/.][0-9]{1,2}[-/.][0-9]{4})", re.I)


@dataclass
class Candidate:
    value: str
    sources: list[int]
    strategy: str
    similarity: float | None = None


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
    left_edges = [row.box[0] for row, group in zip(rows, matches) if group and row.box]
    if left_edges:
        label_left = min(left_edges)
        for index, row in enumerate(rows):
            if row.box and row.box[0] > label_left+3*row.height and ":" not in row.text:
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
            if match.field in {'kewarganegaraan', 'berlaku_hingga', 'jenis_kelamin',
                               'golongan_darah', 'pekerjaan', 'agama', 'status_perkawinan'}:
                end = candidate_end(row, match.end, end)
            value = row.text[match.end:end].strip(" :|;")
            sources = row.sources(match.start, end)
            value_x = None
            if value:
                start = row.text.find(value, match.end, end)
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
                    previous = next_row
                    if match.field != "alamat":
                        break
            if value:
                candidates.setdefault(match.field, []).append(Candidate(value, sorted(set(sources)), match.strategy, match.similarity))
    return candidates, warnings, fields

"""Conservative footer candidates from relative geometry, never header/NIK inference."""
import re
from .field_extractor import Candidate, candidate_end
from .field_labels import detect_labels
from .normalizer import DATE_PATTERN
from .spatial_parser import TextRow


def extract_issuance(rows: list[TextRow]) -> tuple[dict[str, list[Candidate]], set[int]]:
    fragments = [f for row in rows for f in row.fragments if f.box]
    if not fragments or any(f.box is None for row in rows for f in row.fragments):
        return {}, set()
    left = min(f.box[0] for f in fragments)
    top = min(f.box[1] for f in fragments)
    right = max(f.box[2] for f in fragments)
    bottom = max(f.box[3] for f in fragments)
    width, height = right-left, bottom-top
    if width <= 0 or height <= 0:
        return {}, set()
    output, consumed = {}, set()
    for row in rows:
        labels, _ = detect_labels(row, 100)
        protected = set()
        for index,label in enumerate(labels):
            if label.field in {'birth', 'berlaku_hingga'}:
                end = labels[index+1].start if index+1 < len(labels) else len(row.text)
                protected.update(row.sources(label.start, candidate_end(row, label.end, end)))
        for fragment in row.fragments:
            # Birth/expiry values remain protected; a separate footer column can
            # still contain the issue date at the same vertical position.
            if fragment.source in protected:
                continue
            box = fragment.box
            if box[0] < left+.52*width or box[1] < top+.62*height:
                continue
            dates = list(DATE_PATTERN.finditer(fragment.text))
            if len(dates) != 1 or fragment.text[dates[0].end():].strip(' ,:'):
                continue
            match = dates[0]
            prefix = fragment.text[:match.start()].strip(' ,:')
            if prefix and not place_text(prefix):
                continue
            # Invalid calendar dates are retained internally; mapper suppresses them.
            output.setdefault('tanggal_penerbitan', []).append(Candidate(match[0], [fragment.source], 'spatial'))
            consumed.add(fragment.source)
            if prefix:
                output.setdefault('tempat_penerbitan', []).append(Candidate(prefix, [fragment.source], 'spatial'))
                continue
            above = []
            for candidate in fragments:
                cb = candidate.box
                gap = box[1]-cb[3]
                horizontal_overlap = min(cb[2], box[2])-max(cb[0], box[0])
                if (candidate.source != fragment.source and cb[0] >= left+.52*width
                        and cb[1] >= top+.55*height and 0 <= gap <= 2.5*max(fragment.height, candidate.height)
                        and horizontal_overlap > 0 and place_text(candidate.text)):
                    above.append(candidate)
            # Multiple plausible place rows are not resolved by guessing.
            for candidate in above:
                output.setdefault('tempat_penerbitan', []).append(Candidate(candidate.text, [candidate.source], 'spatial'))
                consumed.add(candidate.source)
    return output, consumed


def place_text(text: str) -> bool:
    if not text or ':' in text or any(ch.isdigit() for ch in text):
        return False
    if not all(ch.isalpha() or ch in " .,'-" for ch in text):
        return False
    if re.search(r'\b(?:PROVINSI|TANDA|TANGAN|BERLAKU|SEUMUR|HIDUP|KEPALA|FOTO|NAMA|WNI|WNA|ISLAM|KRISTEN|KATOLIK|HINDU|BUDDHA|KONGHUCU|WIRASWASTA|PEREMPUAN|LAKI)\b', text, re.I):
        return False
    row = TextRow([]);row.text = text
    labels, _ = detect_labels(row, 100)
    return not labels

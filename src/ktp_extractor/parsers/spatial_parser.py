from dataclasses import dataclass, field
import math
from statistics import mean
from ktp_extractor.models.ocr_result import OCRLine
from .normalizer import normalize_text


@dataclass
class Fragment:
    source: int
    text: str
    box: tuple[float, float, float, float] | None

    @property
    def height(self) -> float:
        return self.box[3] - self.box[1] if self.box else 1.


@dataclass
class TextRow:
    fragments: list[Fragment]
    text: str = ""
    spans: list[tuple[int, int, int]] = field(default_factory=list)

    def assemble(self) -> None:
        parts = []
        self.spans = []
        offset = 0
        for fragment in self.fragments:
            parts.append(fragment.text)
            self.spans.append((offset, offset + len(fragment.text), fragment.source))
            offset += len(fragment.text) + 1
        self.text = " ".join(parts)

    @property
    def box(self) -> tuple[float, float, float, float] | None:
        boxes = [f.box for f in self.fragments if f.box]
        return (min(b[0] for b in boxes), min(b[1] for b in boxes),
                max(b[2] for b in boxes), max(b[3] for b in boxes)) if boxes else None

    @property
    def height(self) -> float:
        return mean(f.height for f in self.fragments)

    def sources(self, start: int, end: int) -> list[int]:
        return sorted({source for lo, hi, source in self.spans if hi > start and lo < end})



def valid_box(line: OCRLine) -> tuple[float, float, float, float] | None:
    try:
        box = line.bounding_box
        if len(box) != 4 or any(len(p) != 2 for p in box):
            return None
        xs, ys = [float(p[0]) for p in box], [float(p[1]) for p in box]
        if not all(math.isfinite(x) for x in xs+ys):
            return None
        bounds = min(xs), min(ys), max(xs), max(ys)
        return bounds if bounds[2] > bounds[0] and bounds[3] > bounds[1] else None
    except (TypeError, ValueError):
        return None


def reconstruct(lines: list[OCRLine]) -> tuple[list[TextRow], bool]:
    fragments = [Fragment(i, normalize_text(line.text), valid_box(line))
                 for i, line in enumerate(lines) if normalize_text(line.text)]
    fallback = any(f.box is None for f in fragments)
    if fallback:
        rows = [TextRow([fragment]) for fragment in fragments]
    else:
        rows = []
        for fragment in sorted(fragments, key=lambda f: ((f.box[1]+f.box[3])/2, f.box[0])):
            target = None
            for row in reversed(rows):
                top, bottom = row.box[1], row.box[3]
                overlap = min(bottom, fragment.box[3])-max(top, fragment.box[1])
                if overlap >= .45*min(row.height, fragment.height):
                    target = row
                    break
                if fragment.box[1] > bottom + fragment.height:
                    break
            if target is None:
                rows.append(TextRow([fragment]))
            else:
                target.fragments.append(fragment)
        rows.sort(key=lambda row: (row.box[1], row.box[0]))
        for row in rows:
            row.fragments.sort(key=lambda fragment: fragment.box[0])
    for row in rows:
        row.assemble()
    return rows, fallback


def can_continue(previous: TextRow, current: TextRow, value_x: float | None = None) -> bool:
    if previous.box is None or current.box is None:
        return True
    gap = current.box[1]-previous.box[3]
    aligned = value_x is None or current.box[0] >= value_x - previous.height
    return -.25*previous.height <= gap <= 1.7*max(previous.height, current.height) and aligned

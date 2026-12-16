from dataclasses import dataclass, field
import math
from statistics import mean, median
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



def valid_box(line: OCRLine, angle: float = 0.) -> tuple[float, float, float, float] | None:
    try:
        box = line.bounding_box
        if len(box) != 4 or any(len(p) != 2 for p in box):
            return None
        xs, ys = [float(p[0]) for p in box], [float(p[1]) for p in box]
        if not all(math.isfinite(x) for x in xs+ys):
            return None
        if angle:
            points = [(math.cos(angle)*x+math.sin(angle)*y, -math.sin(angle)*x+math.cos(angle)*y)
                      for x,y in zip(xs,ys)]
            xs,ys = [p[0] for p in points],[p[1] for p in points]
        bounds = min(xs), min(ys), max(xs), max(ys)
        return bounds if bounds[2] > bounds[0] and bounds[3] > bounds[1] else None
    except (TypeError, ValueError):
        return None


def reconstruct(lines: list[OCRLine]) -> tuple[list[TextRow], bool]:
    # Keep Vision's real text corners. An axis-aligned rectangle around a tilted
    # long line can span several neighbouring rows even when the OCR is correct.
    angles = []
    for line in lines:
        if valid_box(line) is None:
            continue
        a,b,c,d = [(float(x),float(y)) for x,y in line.bounding_box]
        width = math.hypot(b[0]-a[0], b[1]-a[1])
        height = math.hypot(d[0]-a[0], d[1]-a[1])
        angle = math.atan2(b[1]-a[1], b[0]-a[0])
        if width >= 2*height and abs(angle) <= math.radians(20):
            angles.append(angle)
    angle = median(angles) if angles else 0.
    fragments = [Fragment(i, normalize_text(line.text), valid_box(line, angle))
                 for i, line in enumerate(lines) if normalize_text(line.text)]
    fallback = any(f.box is None for f in fragments)
    if fallback:
        rows = [TextRow([fragment]) for fragment in fragments]
    else:
        rows = []
        for fragment in sorted(fragments, key=lambda f: ((f.box[1]+f.box[3])/2, f.box[0])):
            candidates = []
            for row in reversed(rows):
                # Two observations occupying the same column belong to different
                # rows. Use the common overlap, never a growing union of boxes.
                if any(min(f.box[2], fragment.box[2])-max(f.box[0], fragment.box[0]) >
                       .15*min(f.box[2]-f.box[0], fragment.box[2]-fragment.box[0]) for f in row.fragments):
                    continue
                top = max(f.box[1] for f in row.fragments)
                bottom = min(f.box[3] for f in row.fragments)
                overlap = min(bottom, fragment.box[3])-max(top, fragment.box[1])
                if overlap >= .45*min(row.height, fragment.height):
                    center = median((f.box[1]+f.box[3])/2 for f in row.fragments)
                    candidates.append((abs(center-(fragment.box[1]+fragment.box[3])/2),row))
            target = min(candidates,key=lambda item:item[0])[1] if candidates else None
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

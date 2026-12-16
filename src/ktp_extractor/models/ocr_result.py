from dataclasses import asdict, dataclass, field
import math


def pixel_box(points, width: int, height: int) -> list[list[float]]:
    return [[max(0., min(float(width), float(x))),
             max(0., min(float(height), float(y)))] for x, y in points]


def vision_box(rect, width: int, height: int) -> list[list[float]]:
    x, y, w, h = rect
    return pixel_box([(x*width, (1-y-h)*height), ((x+w)*width, (1-y-h)*height),
                      ((x+w)*width, (1-y)*height), (x*width, (1-y)*height)], width, height)


def vision_quadrilateral(points, width: int, height: int) -> list[list[float]]:
    return pixel_box([(x*width, (1-y)*height) for x,y in points], width, height)

@dataclass
class OCRLine:
    text: str
    confidence: float | None
    bounding_box: list[list[float]]

    def __post_init__(self) -> None:
        if self.confidence is not None:
            value = float(self.confidence)
            self.confidence = max(0., min(1., value)) if math.isfinite(value) else None

@dataclass
class OCRResult:
    engine: str
    model: str
    image_id: str
    processing_time_ms: float = 0.
    success: bool = False
    lines: list[OCRLine] = field(default_factory=list)
    error: str | None = None
    image_size: tuple[int, int] | None = None
    coordinate_space: str = "preprocessed_image_pixels"
    language: str | None = None

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "OCRResult":
        if not isinstance(data, dict) or not isinstance(data.get("lines", []), list):
            raise ValueError("invalid_ocr_result")
        lines = []
        for line in data.get("lines", []):
            if not isinstance(line, dict) or not isinstance(line.get("text"), str):
                raise ValueError("invalid_ocr_line")
            box = line.get("bounding_box") or []
            if box and (len(box) != 4 or any(len(p) != 2 for p in box)):
                raise ValueError("invalid_bounding_box")
            lines.append(OCRLine(line["text"], line.get("confidence"), box))
        return cls(engine=data.get("engine", "unknown"), model=data.get("model", "unknown"),
                   image_id=str(data.get("image_id", "unknown")), lines=lines,
                   success=data.get("success", bool(lines)), error=data.get("error"),
                   processing_time_ms=float(data.get("processing_time_ms", 0)),
                   image_size=data.get("image_size"), language=data.get("language"),
                   coordinate_space=data.get("coordinate_space", "preprocessed_image_pixels"))

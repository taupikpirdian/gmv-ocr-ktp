from abc import ABC, abstractmethod
from pathlib import Path
from time import perf_counter
from ktp_extractor.models.ocr_result import OCRResult
from ktp_extractor.processors.image_processor import load_image, preprocess, PreprocessConfig

class BaseOCREngine(ABC):
    @abstractmethod
    def initialize(self) -> None: ...

    @abstractmethod
    def infer(self, image, image_id: str) -> OCRResult: ...

    @abstractmethod
    def get_engine_info(self) -> dict: ...

    def recognize(self, image_path: Path, image_id: str = "scan",
                  preprocessing: PreprocessConfig | None = None) -> OCRResult:
        image, orientation, _ = load_image(Path(image_path))
        array, _ = preprocess(image, orientation, preprocessing or PreprocessConfig())
        self.initialize()
        start = perf_counter()
        result = self.infer(array, image_id)
        result.processing_time_ms = (perf_counter()-start)*1000
        return result


def create_engine(name: str, config) -> BaseOCREngine:
    from ktp_extractor.utils.offline import install_offline_guard
    install_offline_guard()
    if name == "paddleocr":
        from .paddle_engine import PaddleEngine
        return PaddleEngine(config)
    if name == "apple-vision":
        from .apple_vision_engine import AppleVisionEngine
        return AppleVisionEngine(config)
    raise ValueError("unknown_engine")

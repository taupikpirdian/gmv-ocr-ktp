import platform
from ktp_extractor.engines.base import BaseOCREngine
from ktp_extractor.models.ocr_result import OCRResult, OCRLine, vision_quadrilateral

class AppleVisionEngine(BaseOCREngine):
    def __init__(self, config):
        self.config = config
        self.request = None
        self.languages = []
        self.selected = []

    def initialize(self) -> None:
        if self.request is not None:
            return
        if self.config.profile not in {"fast", "accurate"}:
            raise ValueError("unsupported_recognition_profile")
        if platform.system() != "Darwin":
            raise RuntimeError("apple_vision_unavailable")
        import Vision
        request = Vision.VNRecognizeTextRequest.alloc().init()
        request.setRecognitionLevel_(Vision.VNRequestTextRecognitionLevelFast if self.config.profile == "fast"
                                     else Vision.VNRequestTextRecognitionLevelAccurate)
        languages, error = request.supportedRecognitionLanguagesAndReturnError_(None)
        if error:
            raise RuntimeError("recognition_languages_unavailable")
        self.languages = list(languages)
        if self.config.language and self.config.language in self.languages:
            self.selected = [self.config.language]
        elif self.config.strict_language:
            raise RuntimeError("recognition_language_unsupported")
        else:
            self.selected = next(([x] for x in self.languages if x.startswith("id")), [])
            if not self.selected:
                self.selected = next(([x] for x in self.languages if x.startswith("en")), self.languages[:1])
        if not self.selected:
            raise RuntimeError("recognition_language_unsupported")
        request.setRecognitionLanguages_(self.selected)
        request.setUsesLanguageCorrection_(self.config.language_correction)
        self.request = request

    def infer(self, image, image_id: str) -> OCRResult:
        import Vision
        from Foundation import NSData, NSDictionary
        from PIL import Image
        from io import BytesIO
        from objc import autorelease_pool
        height, width = image.shape[:2]
        lines = []
        with autorelease_pool():
            buffer = BytesIO()
            Image.fromarray(image).save(buffer, format="PNG")
            data = NSData.dataWithBytes_length_(buffer.getvalue(), len(buffer.getvalue()))
            handler = Vision.VNImageRequestHandler.alloc().initWithData_options_(data, NSDictionary.dictionary())
            ok, error = handler.performRequests_error_([self.request], None)
            if not ok or error:
                raise RuntimeError("vision_recognition_failed")
            for observation in self.request.results() or []:
                candidates = observation.topCandidates_(1)
                if candidates:
                    candidate = candidates[0]
                    points = (observation.topLeft(), observation.topRight(),
                              observation.bottomRight(), observation.bottomLeft())
                    box = vision_quadrilateral([(point.x, point.y) for point in points], width, height)
                    lines.append(OCRLine(str(candidate.string()), candidate.confidence(), box))
        return OCRResult("apple-vision", self.config.profile, image_id, success=bool(lines),
                         lines=lines, error=None if lines else "empty_ocr_result", image_size=(width, height),
                         language=self.selected[0] if self.selected else None)

    def get_engine_info(self) -> dict:
        return {"engine": "apple-vision", "profile": self.config.profile,
                "supported_languages": self.languages, "selected_languages": self.selected,
                "language_correction": self.config.language_correction,
                "acceleration": "not_profiled"}

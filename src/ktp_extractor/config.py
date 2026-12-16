from dataclasses import dataclass, field
import json
from pathlib import Path
from ktp_extractor.models.ktp_data import ALL_FIELDS, DEFAULT_FIELDS
from ktp_extractor.processors.image_processor import PreprocessConfig

MODEL_ROOT = Path("models")
def model_available(directory: Path) -> bool:
    return all((directory/name).is_file() for name in
               ("inference.yml", "inference.json", "inference.pdiparams"))


PROFILES = {"paddleocr": ("mobile", "server"), "apple-vision": ("fast", "accurate")}

@dataclass(frozen=True)
class OCRConfig:
    profile: str = "accurate"
    model_root: Path = MODEL_ROOT
    document_orientation: bool = False
    document_unwarping: bool = False
    text_orientation: bool = False
    language_correction: bool = True
    language: str | None = "id-ID"
    strict_language: bool = True

    def model_names(self) -> tuple[str, str]:
        # PP-OCRv5 server recognition is Chinese/English; use Latin recognition
        # for Indonesian in BOTH profiles. Server profile changes detection only.
        return (f"PP-OCRv5_{self.profile}_det", "latin_PP-OCRv5_mobile_rec")

    def required_models(self) -> list[str]:
        names = list(self.model_names())
        for enabled, name in [(self.document_orientation, "PP-LCNet_x1_0_doc_ori"),
                              (self.document_unwarping, "UVDoc"),
                              (self.text_orientation, "PP-LCNet_x1_0_textline_ori")]:
            if enabled:
                names.append(name)
        return names



@dataclass(frozen=True)
class ExtractionConfig:
    enabled_fields: tuple[str, ...] = DEFAULT_FIELDS
    priority_fields: tuple[str, ...] = ("nik", "nama_lengkap")
    fuzzy_threshold: float = 85.
    language_correction: bool = True
    preprocessing: PreprocessConfig = field(default_factory=PreprocessConfig)

    def __post_init__(self) -> None:
        if (not self.enabled_fields or len(set(self.enabled_fields)) != len(self.enabled_fields)
                or any(k not in ALL_FIELDS for k in self.enabled_fields+self.priority_fields)):
            raise ValueError("invalid_field_configuration")
        if not 0 <= self.fuzzy_threshold <= 100 or not isinstance(self.language_correction, bool):
            raise ValueError("invalid_extraction_configuration")

    def ocr_config(self) -> OCRConfig:
        return OCRConfig(profile="accurate", language_correction=self.language_correction,
                         language="id-ID", strict_language=True)

    @classmethod
    def load(cls, path: Path | None) -> "ExtractionConfig":
        if path is None:
            return cls()
        data = json.loads(path.read_text())
        if not isinstance(data, dict) or set(data)-{"ocr", "extraction", "preprocessing", "validation", "batch"}:
            raise ValueError("invalid_configuration")
        if "batch" in data:
            from ktp_extractor.batch.configuration import BatchConfig
            BatchConfig.from_dict(data["batch"])
        if "validation" in data:
            from ktp_extractor.validators.validation_rules import ValidationRules
            ValidationRules.from_dict(data["validation"])
        ocr = data.get("ocr", {})
        required = {"engine": "apple-vision", "profile": "accurate", "language": "id-ID", "offline": True}
        if set(ocr)-{*required, "language_correction"} or any(ocr.get(k, v) != v for k, v in required.items()):
            raise ValueError("only_offline_apple_vision_accurate_id_ID_is_supported")
        extraction = data.get("extraction", {})
        if set(extraction)-{"enabled_fields", "priority_fields", "fuzzy_threshold"}:
            raise ValueError("invalid_configuration")
        options = dict(extraction)
        for key in ("enabled_fields", "priority_fields"):
            if key in options:
                if not isinstance(options[key], list) or not all(isinstance(x, str) for x in options[key]):
                    raise ValueError("invalid_field_configuration")
                options[key] = tuple(options[key])
        preprocessing = PreprocessConfig(**data.get("preprocessing", {}))
        for value in (preprocessing.orientation, preprocessing.grayscale, preprocessing.denoise, preprocessing.sharpen,
                      preprocessing.deskew,preprocessing.perspective):
            if not isinstance(value, bool):
                raise ValueError("invalid_preprocessing_configuration")
        if preprocessing.resize is not None and (not isinstance(preprocessing.resize, int) or preprocessing.resize < 16):
            raise ValueError("invalid_preprocessing_configuration")
        if not isinstance(preprocessing.contrast, (float, int)) or not .1 <= preprocessing.contrast <= 5:
            raise ValueError("invalid_preprocessing_configuration")
        return cls(**options, language_correction=ocr.get("language_correction", True), preprocessing=preprocessing)

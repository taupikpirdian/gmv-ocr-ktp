from dataclasses import dataclass
from pathlib import Path

MODEL_ROOT = Path("models")
def model_available(directory: Path) -> bool:
    return all((directory/name).is_file() for name in
               ("inference.yml", "inference.json", "inference.pdiparams"))


PROFILES = {"paddleocr": ("mobile", "server"), "apple-vision": ("fast", "accurate")}

@dataclass(frozen=True)
class OCRConfig:
    profile: str = "mobile"
    model_root: Path = MODEL_ROOT
    document_orientation: bool = False
    document_unwarping: bool = False
    text_orientation: bool = False
    language_correction: bool = False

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

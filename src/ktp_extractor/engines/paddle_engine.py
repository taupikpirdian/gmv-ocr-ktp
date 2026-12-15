import os
from ktp_extractor.engines.base import BaseOCREngine
from ktp_extractor.config import model_available
from ktp_extractor.models.ocr_result import OCRLine, OCRResult, pixel_box

class PaddleEngine(BaseOCREngine):
    def __init__(self, config):
        self.config = config
        self.pipeline = None

    def initialize(self) -> None:
        if self.pipeline is not None:
            return
        missing = [n for n in self.config.required_models()
                   if not model_available(self.config.model_root/n)]
        if missing:
            raise RuntimeError("models_unavailable_run_download_models")
        os.environ["PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK"] = "True"
        os.environ["PADDLE_PDX_CACHE_HOME"] = str(self.config.model_root.resolve()/"cache")
        from paddleocr import PaddleOCR
        det, rec = self.config.model_names()
        kwargs = dict(ocr_version="PP-OCRv5", lang="id", device="cpu",
                      text_detection_model_name=det, text_recognition_model_name=rec,
                      text_detection_model_dir=str(self.config.model_root/det),
                      text_recognition_model_dir=str(self.config.model_root/rec),
                      use_doc_orientation_classify=self.config.document_orientation,
                      use_doc_unwarping=self.config.document_unwarping,
                      use_textline_orientation=self.config.text_orientation,
                      enable_mkldnn=False)
        for flag, key, model in [
            (self.config.document_orientation, "doc_orientation_classify", "PP-LCNet_x1_0_doc_ori"),
            (self.config.document_unwarping, "doc_unwarping", "UVDoc"),
            (self.config.text_orientation, "textline_orientation", "PP-LCNet_x1_0_textline_ori")]:
            if flag:
                kwargs[key+"_model_dir"] = str(self.config.model_root/model)
                kwargs[key+"_model_name"] = model
        self.pipeline = PaddleOCR(**kwargs)

    def infer(self, image, image_id: str) -> OCRResult:
        height, width = image.shape[:2]
        lines = []
        # Paddle ndarray input is BGR.
        for item in self.pipeline.predict(image[:, :, ::-1].copy()):
            if self.config.document_orientation or self.config.document_unwarping:
                # Detection polygons belong to Paddle's internally transformed image.
                height, width = item["doc_preprocessor_res"]["output_img"].shape[:2]
            data = item.json["res"]
            for text, score, box in zip(data["rec_texts"], data["rec_scores"], data["rec_polys"]):
                lines.append(OCRLine(text, score, pixel_box(box, width, height)))
        return OCRResult("paddleocr", "+".join(self.config.model_names()), image_id,
                         success=bool(lines), lines=lines, error=None if lines else "empty_ocr_result",
                         image_size=(width, height), coordinate_space=("engine_preprocessed_image_pixels"
                         if self.config.document_orientation or self.config.document_unwarping
                         else "preprocessed_image_pixels"))

    def get_engine_info(self) -> dict:
        return {"engine": "paddleocr", "profile": self.config.profile,
                "models": self.config.required_models(), "device": "cpu", "language": "id",
                "document_orientation": self.config.document_orientation,
                "document_unwarping": self.config.document_unwarping,
                "text_orientation": self.config.text_orientation}

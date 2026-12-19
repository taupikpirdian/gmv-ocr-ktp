"""Single-image extraction with bounded SIM/KTP identity recovery."""
from pathlib import Path
from datetime import date
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ktp_extractor.validators.validation_rules import ValidationRules
    from ktp_extractor.models.validation_result import ValidationResult
from time import perf_counter
from uuid import uuid4
from ktp_extractor.config import ExtractionConfig
from ktp_extractor.engines.base import BaseOCREngine, create_engine
from ktp_extractor.models.extraction_result import ExtractionResult
from ktp_extractor.parsers.ktp_parser import KTPParser
from ktp_extractor.parsers.normalizer import valid_sim_number
from ktp_extractor.processors.image_processor import load_image, preprocess
from ktp_extractor.utils.logger import quiet_native, error_code
from ktp_extractor.utils.offline import install_offline_guard


class ExtractionPipeline:
    def __init__(self, config: ExtractionConfig | None = None, engine: BaseOCREngine | None = None):
        self.config = config or ExtractionConfig()
        install_offline_guard()
        self.engine = engine or create_engine("apple-vision", self.config.ocr_config())
        self.parser = KTPParser(self.config)
        self.initialized = False

    def extract(self, path: Path) -> ExtractionResult:
        image_id = "image_" + uuid4().hex[:12]
        result = ExtractionResult(image_id, enabled_fields=self.config.enabled_fields)
        start = perf_counter()
        timing = {"image_loading_ms": 0., "preprocessing_ms": 0., "initialization_ms": 0.,
                  "ocr_ms": 0., "parser_ms": 0.}
        stage = "IMAGE_READ_ERROR"
        try:
            image, orientation, timing["image_loading_ms"] = load_image(path)
            array, timing["preprocessing_ms"] = preprocess(image, orientation, self.config.preprocessing)
            stage = "OCR_ERROR"
            if not self.initialized:
                initialized_at = perf_counter()
                with quiet_native():
                    self.engine.initialize()
                timing["initialization_ms"] = (perf_counter()-initialized_at)*1000
                self.initialized = True
            ocr_at = perf_counter()
            try:
                with quiet_native():
                    ocr = self.engine.infer(array, image_id)
            finally:
                timing["ocr_ms"] = (perf_counter()-ocr_at)*1000
            stage = "PARSER_ERROR"
            ocr.image_id = image_id
            ocr.processing_time_ms = timing["ocr_ms"]
            result = self.parser.parse(ocr)
            timing["parser_ms"] = result.timing["parser_ms"]
            if result.document_type == 'ktp' and result.status != 'failed':
                from ktp_extractor.processors.ktp_number_recovery import recheck_ktp_number
                recovery_at = perf_counter()
                try:
                    with quiet_native():
                        recheck_ktp_number(array, ocr, result, self.engine)
                except Exception:
                    # Optional OCR failure preserves the observed first pass.
                    pass
                finally:
                    timing['ocr_ms'] += (perf_counter()-recovery_at)*1000
            if (result.document_type == 'sim' and 'no_sim' in result.enabled_fields
                    and not valid_sim_number(result.data.no_sim) and not result.field_candidates.get('no_sim')
                    and result.status != 'failed'):
                from ktp_extractor.processors.sim_number_recovery import recover_sim_number
                recovery_at = perf_counter()
                try:
                    with quiet_native():
                        recovered = recover_sim_number(array,ocr,self.engine)
                except Exception:
                    # Recovery is optional; preserve the first pass for review.
                    recovered = None
                finally:
                    timing['ocr_ms'] += (perf_counter()-recovery_at)*1000
                if recovered is not None:
                    candidate = self.parser.parse(recovered)
                    timing['parser_ms'] += candidate.timing['parser_ms']
                    if (candidate.status != 'failed' and candidate.document_type == 'sim'
                            and valid_sim_number(candidate.data.no_sim)
                            and (result.data.nama_lengkap is None or candidate.data.nama_lengkap == result.data.nama_lengkap)):
                        result = candidate
                        ocr = recovered
            if (result.document_type == 'sim' and 'nama_lengkap' in result.enabled_fields
                    and result.data.nama_lengkap is None and not result.field_candidates.get('nama_lengkap')
                    and result.data.no_sim is not None and result.status != 'failed'):
                from ktp_extractor.processors.sim_name_recovery import recover_sim_name
                recovery_at = perf_counter()
                try:
                    with quiet_native():
                        recovered = recover_sim_name(array, ocr, self.engine, result.field_sources.get('no_sim', []))
                except Exception:
                    recovered = None
                finally:
                    timing['ocr_ms'] += (perf_counter()-recovery_at)*1000
                if recovered is not None:
                    candidate = self.parser.parse(recovered)
                    timing['parser_ms'] += candidate.timing['parser_ms']
                    if (candidate.status != 'failed' and candidate.document_type == 'sim'
                            and candidate.data.nama_lengkap is not None
                            and candidate.data.no_sim == result.data.no_sim):
                        result = candidate
        except Exception as exc:
            result.processing_error_code = error_code(exc)
            result.add_warning(stage)
            result.ocr_status = "failed" if stage != "PARSER_ERROR" else "success"
        finally:
            if result.status == "failed":
                result.missing_fields = list(self.config.enabled_fields)
            timing["total_ms"] = (perf_counter()-start)*1000
            result.timing = timing
        return result

    def extract_validated(self, path: Path, rules: "ValidationRules | None" = None,
                          reference_date: date | None = None) -> "ValidationResult":
        """Phase 2 entry point; preserve extract() as the Phase 1 low-level API."""
        from ktp_extractor.validators.ktp_validator import KTPValidator
        return KTPValidator(rules, reference_date).validate(self.extract(path))

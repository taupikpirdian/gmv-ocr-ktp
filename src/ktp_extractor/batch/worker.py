"""Spawned worker entry point. No native object is ever sent across a connection."""
from contextlib import nullcontext
from datetime import date
import gc
import hashlib
import json
import os
import signal
from time import perf_counter
from ktp_extractor.config import ExtractionConfig
from ktp_extractor.models.batch_job import BatchJob
from ktp_extractor.models.batch_result import BatchResult
from ktp_extractor.pipeline import ExtractionPipeline
from ktp_extractor.utils.logger import quiet_native
from ktp_extractor.utils.offline import install_offline_guard
from ktp_extractor.validators.ktp_validator import KTPValidator

ERROR_MAP = {"image_not_found":"IMAGE_NOT_FOUND","unsupported_image_format":"UNSUPPORTED_IMAGE_FORMAT",
             "corrupt_image":"CORRUPT_IMAGE","temporary_image_read_error":"TEMPORARY_IMAGE_READ_ERROR",
             "temporary_ocr_error":"TEMPORARY_OCR_ERROR","vision_recognition_failed":"TEMPORARY_OCR_ERROR",
             "memory_error":"TEMPORARY_RESOURCE_PRESSURE","dependency_unavailable_or_incompatible":"DEPENDENCY_ERROR"}


class WorkerRuntime:
    def __init__(self,extraction_config: ExtractionConfig,validation_rules,reference_date: date,
                 save_results: bool = False,collect_digest: bool = False):
        install_offline_guard()
        self.pipeline=ExtractionPipeline(extraction_config)
        self.validator=KTPValidator(validation_rules,reference_date)
        self.save_results=save_results;self.collect_digest=collect_digest

    def initialize(self) -> None:
        with quiet_native():self.pipeline.engine.initialize()
        self.pipeline.initialized=True

    def execute(self,job: BatchJob) -> BatchResult:
        from objc import autorelease_pool
        with autorelease_pool():
            source=self.pipeline.extract(job.source_path)
            source.image_id=job.document_id
            result=self.validator.validate(source)
            error=None
            if result.validation_status=="FAILED":
                error=ERROR_MAP.get(source.processing_error_code)
                if error is None:
                    codes={w.code for w in source.warnings}
                    error=next((c for c in ("EMPTY_OCR_RESULT","PARSER_ERROR","IMAGE_READ_ERROR","OCR_ERROR") if c in codes),"VALIDATION_ERROR")
            digest=None
            payload=result.to_dict() if self.save_results or self.collect_digest else None
            if self.collect_digest:
                semantic={k:payload[k] for k in ("data","normalized_data","document_type","validation_status","human_verification_status")}
                semantic["field_statuses"]={k:r["status"] for k,r in payload["field_results"].items()}
                digest=hashlib.sha256(json.dumps(semantic,sort_keys=True,ensure_ascii=False,allow_nan=False).encode()).hexdigest()
            return BatchResult(job.sequence,job.document_id,job.attempt,
                "FAILED" if result.validation_status=="FAILED" else "COMPLETED",result.validation_status,
                error_code=error,duration_ms=result.timing["total_ms"],timing=dict(result.timing),
                structured=payload if self.save_results else None,semantic_digest=digest)

    def close(self) -> None:
        self.pipeline.engine.request=None
        self.pipeline=None
        gc.collect()


def worker_main(connection,worker_id: str,extraction_config,validation_rules,reference_date: date,
                save_results: bool,collect_digest: bool,warmup_path,runtime_factory=WorkerRuntime) -> None:
    # Silence third-party tracebacks/logs for the entire worker lifetime, not just infer().
    fd=os.open(os.devnull,os.O_WRONLY)
    os.dup2(fd,1);os.dup2(fd,2);os.close(fd)
    signal.signal(signal.SIGINT,signal.SIG_IGN)
    install_offline_guard()
    runtime=None; initialized=False
    try:
        started=perf_counter()
        runtime=runtime_factory(extraction_config,validation_rules,reference_date,save_results,collect_digest)
        runtime.initialize()
        initialized=True
        initialization_ms=(perf_counter()-started)*1000
        warmup_ms=0.
        if warmup_path is not None:
            start=perf_counter()
            warmed=runtime.execute(BatchJob(0,"doc_"+"0"*24,warmup_path,attempt=1))
            if warmed.job_status=="FAILED":raise RuntimeError("WARMUP_FAILED")
            warmup_ms=(perf_counter()-start)*1000
        connection.send({"kind":"ready","worker_id":worker_id,"initialization_ms":initialization_ms,"warmup_ms":warmup_ms})
        count=0
        while True:
            job=connection.recv()
            if job is None:break
            start=perf_counter()
            try:
                result=runtime.execute(job)
            except Exception as exc:
                code="TEMPORARY_RESOURCE_PRESSURE" if isinstance(exc,MemoryError) else "TEMPORARY_OCR_ERROR" if isinstance(exc,TimeoutError) else "WORKER_EXECUTION_ERROR"
                result=BatchResult(job.sequence,job.document_id,job.attempt,"FAILED","FAILED",error_code=code,duration_ms=(perf_counter()-start)*1000)
            result.worker_id=worker_id
            connection.send({"kind":"result","result":result})
            count+=1
            if count%50==0:gc.collect()
    except (EOFError,BrokenPipeError):
        pass
    except BaseException:
        try:connection.send({"kind":"fatal","worker_id":worker_id,"error_code":"WORKER_INITIALIZATION_ERROR" if not initialized else "WORKER_ABORTED"})
        except (EOFError,BrokenPipeError,OSError):pass
    finally:
        try:
            if runtime is not None:runtime.close()
        except BaseException:pass
        connection.close()

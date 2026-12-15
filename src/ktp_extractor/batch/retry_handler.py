from dataclasses import replace
from ktp_extractor.models.batch_job import BatchJob
from ktp_extractor.models.batch_result import BatchResult
from .configuration import RetryConfig

RETRYABLE = frozenset({"TEMPORARY_IMAGE_READ_ERROR","TEMPORARY_OCR_ERROR","TEMPORARY_RESOURCE_PRESSURE",
                       "WORKER_TERMINATED","TASK_TIMEOUT"})


class RetryHandler:
    def __init__(self,config: RetryConfig):self.config=config

    def should_retry(self,job: BatchJob,result: BatchResult,stopping: bool = False) -> bool:
        return (not stopping and self.config.enabled and result.job_status=="FAILED" and
                result.error_code in RETRYABLE and job.attempt<self.config.max_attempts)

    def schedule(self,job: BatchJob,now: float) -> BatchJob:
        return replace(job,status="RETRYING",available_at=now+min(30.,self.config.delay_seconds*2**max(0,job.attempt-1)))

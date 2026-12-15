from dataclasses import dataclass

BATCH_STATES = frozenset({"INITIALIZING","SCANNING","RUNNING","PAUSING","PAUSED","STOPPING","COMPLETED","CANCELLED","FAILED"})


@dataclass(frozen=True)
class BatchProgress:
    state: str
    discovered: int
    processed: int
    ready: int
    needs_review: int
    failed: int
    unsupported: int
    cancelled: int
    pending: int
    active_workers: int
    retry_attempts: int
    elapsed_seconds: float
    images_per_second: float | None
    estimated_remaining_seconds: float | None
    percentage: float | None

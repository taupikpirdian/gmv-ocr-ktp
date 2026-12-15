from dataclasses import dataclass, field, replace
from pathlib import Path

JOB_STATUSES = frozenset({"PENDING","PROCESSING","RETRYING","COMPLETED","FAILED","CANCELLED"})


@dataclass(frozen=True)
class BatchJob:
    sequence: int
    document_id: str
    source_path: Path = field(repr=False)
    status: str = "PENDING"
    attempt: int = 0
    available_at: float = 0.

    @property
    def job_id(self) -> str:
        return f"job_{self.sequence:08d}"

    def start_attempt(self) -> "BatchJob":
        return replace(self,status="PROCESSING",attempt=self.attempt+1)

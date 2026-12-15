from dataclasses import dataclass, field


@dataclass
class BatchResult:
    sequence: int
    document_id: str
    attempt: int
    job_status: str
    validation_status: str | None
    worker_id: str = "coordinator"
    error_code: str | None = None
    duration_ms: float | None = None
    timing: dict = field(default_factory=dict)
    structured: dict | None = field(default=None,repr=False)
    semantic_digest: str | None = field(default=None,repr=False)

    source_file: str | None = field(default=None, repr=False)
    relative_path: str | None = field(default=None, repr=False)

    @property
    def job_id(self) -> str:
        return f"job_{self.sequence:08d}"

    def safe_dict(self) -> dict:
        return {"sequence":self.sequence,"job_id":self.job_id,"document_id":self.document_id,
                "attempt":self.attempt,"job_status":self.job_status,"validation_status":self.validation_status,
                "worker_id":self.worker_id,"error_code":self.error_code,"duration_ms":self.duration_ms}

"""Validated batch policy. Paths and identity data are never configuration metadata."""
from dataclasses import dataclass, field
import json
import math
from pathlib import Path


def number(value, minimum: float, maximum: float, integer: bool = False) -> None:
    if isinstance(value, bool) or not isinstance(value, int if integer else (int, float)) or not math.isfinite(value) or not minimum <= value <= maximum:
        raise ValueError("invalid_batch_configuration")


@dataclass(frozen=True)
class RetryConfig:
    enabled: bool = True
    max_attempts: int = 2
    delay_seconds: float = .25

    def __post_init__(self) -> None:
        if not isinstance(self.enabled, bool):raise ValueError("invalid_retry_configuration")
        number(self.max_attempts,1,5,True)
        number(self.delay_seconds,0,30)


@dataclass(frozen=True)
class ResourceConfig:
    monitoring_interval_seconds: float = 2.
    memory_warning_percent: float = 75.
    memory_pause_percent: float = 85.
    memory_resume_percent: float = 70.
    minimum_free_disk_mb: float = 256.
    maximum_pause_seconds: float = 300.

    def __post_init__(self) -> None:
        number(self.monitoring_interval_seconds,.05,60)
        for value in (self.memory_warning_percent,self.memory_pause_percent,self.memory_resume_percent):number(value,0,100)
        if not self.memory_resume_percent < self.memory_warning_percent < self.memory_pause_percent:
            raise ValueError("invalid_memory_hysteresis")
        number(self.minimum_free_disk_mb,0,1e7)
        number(self.maximum_pause_seconds,1,86400)


@dataclass(frozen=True)
class ProgressConfig:
    update_interval_seconds: float = 1.

    def __post_init__(self) -> None:
        number(self.update_interval_seconds,.05,60)


@dataclass(frozen=True)
class OutputConfig:
    save_structured_results: bool = False
    save_raw_ocr: bool = False
    format: str = "json"
    flush_interval_seconds: float = 1.

    def __post_init__(self) -> None:
        if not isinstance(self.save_structured_results,bool) or self.save_raw_ocr is not False or self.format not in {"json", "jsonl"}:
            raise ValueError("raw_ocr_export_is_not_supported")
        number(self.flush_interval_seconds,.05,60)


@dataclass(frozen=True)
class BatchConfig:
    workers: int = 1
    max_workers: int = 8
    recursive: bool = True
    queue_size: int = 32
    supported_extensions: tuple[str,...] = (".jpg",".jpeg",".png")
    retry: RetryConfig = field(default_factory=RetryConfig)
    resource: ResourceConfig = field(default_factory=ResourceConfig)
    progress: ProgressConfig = field(default_factory=ProgressConfig)
    output: OutputConfig = field(default_factory=OutputConfig)
    worker_start_timeout_seconds: float = 60.
    task_timeout_seconds: float = 120.
    shutdown_timeout_seconds: float = 130.
    max_worker_restarts: int = 2

    def __post_init__(self) -> None:
        number(self.max_workers,1,8,True);number(self.workers,1,self.max_workers,True)
        number(self.queue_size,1,1024,True)
        if not isinstance(self.recursive,bool):raise ValueError("invalid_batch_configuration")
        if not isinstance(self.supported_extensions,tuple) or not self.supported_extensions or len(set(self.supported_extensions)) != len(self.supported_extensions) or any(x not in {".jpg",".jpeg",".png"} for x in self.supported_extensions):
            raise ValueError("invalid_supported_extensions")
        for value in (self.worker_start_timeout_seconds,self.task_timeout_seconds,self.shutdown_timeout_seconds):number(value,.1,86400)
        number(self.max_worker_restarts,0,16,True)
        for value,kind in [(self.retry,RetryConfig),(self.resource,ResourceConfig),(self.progress,ProgressConfig),(self.output,OutputConfig)]:
            if not isinstance(value,kind):raise ValueError("invalid_batch_configuration")

    @classmethod
    def from_dict(cls,data: dict | None = None) -> "BatchConfig":
        if data is None:return cls()
        if not isinstance(data,dict):raise ValueError("invalid_batch_configuration")
        options=dict(data)
        for name,kind in [("retry",RetryConfig),("resource",ResourceConfig),("progress",ProgressConfig),("output",OutputConfig)]:
            if name in options:options[name]=kind(**options[name])
        if "supported_extensions" in options:
            if not isinstance(options["supported_extensions"],list):raise ValueError("invalid_supported_extensions")
            options["supported_extensions"]=tuple(options["supported_extensions"])
        return cls(**options)

    @classmethod
    def load(cls,path: Path | None) -> "BatchConfig":
        if path is None:return cls()
        data=json.loads(path.read_text())
        if not isinstance(data,dict):raise ValueError("invalid_batch_configuration")
        if set(data)&{"ocr","extraction","preprocessing","validation","batch"}:
            if set(data)-{"ocr","extraction","preprocessing","validation","batch"}:raise ValueError("invalid_configuration")
            return cls.from_dict(data.get("batch",{}))
        return cls.from_dict(data)

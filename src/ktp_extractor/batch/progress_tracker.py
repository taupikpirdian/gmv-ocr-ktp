"""Bounded live-job ledger: completed document payloads/IDs are not retained."""
from collections import Counter
from dataclasses import replace
from time import monotonic
from ktp_extractor.models.batch_job import BatchJob
from ktp_extractor.models.batch_progress import BatchProgress
from ktp_extractor.models.batch_result import BatchResult


class ProgressTracker:
    def __init__(self,total: int = 0,clock=monotonic):
        self.clock=clock;self.started_at=clock();self.total=total;self.discovered=0
        self.live={};self.last_registered=0;self.counts=Counter();self.retries=0;self.duplicates=0
        self.peak_live=0;self.smoothed_rate=None;self.last_rate_at=self.started_at;self.last_rate_count=0

    def register(self,job: BatchJob) -> None:
        if job.sequence<=self.last_registered:raise ValueError("JOB_SEQUENCE_NOT_INCREASING")
        self.last_registered=job.sequence;self.discovered+=1;self.live[job.sequence]=job
        self.total=max(self.total,self.discovered);self.peak_live=max(self.peak_live,len(self.live))

    def start(self,job: BatchJob) -> None:
        self.live[job.sequence]=job

    def retry(self,job: BatchJob) -> None:
        self.live[job.sequence]=job;self.retries+=1

    def finish(self,result: BatchResult) -> bool:
        job=self.live.get(result.sequence)
        if job is None or job.attempt!=result.attempt:
            self.duplicates+=1;return False
        del self.live[result.sequence]
        self.counts["CANCELLED" if result.job_status=="CANCELLED" else result.validation_status or "FAILED"]+=1
        self.update_rate()
        return True

    @property
    def processed(self) -> int:
        return sum(self.counts[s] for s in ("READY","NEEDS_REVIEW","FAILED","UNSUPPORTED"))

    @property
    def terminal(self) -> int:return self.processed+self.counts["CANCELLED"]

    def update_rate(self) -> None:
        now=self.clock();duration=now-self.last_rate_at
        if duration>=.5:
            current=(self.processed-self.last_rate_count)/duration
            self.smoothed_rate=current if self.smoothed_rate is None else .3*current+.7*self.smoothed_rate
            self.last_rate_at=now;self.last_rate_count=self.processed

    def snapshot(self,state: str,active: int = 0) -> BatchProgress:
        self.update_rate();elapsed=max(0.,self.clock()-self.started_at)
        remaining=max(0,self.total-self.terminal)
        eta=(remaining/self.smoothed_rate if self.processed>=2 and self.smoothed_rate and state=="RUNNING" else None)
        return BatchProgress(state,self.total,self.processed,self.counts["READY"],self.counts["NEEDS_REVIEW"],
            self.counts["FAILED"],self.counts["UNSUPPORTED"],self.counts["CANCELLED"],remaining,active,self.retries,
            elapsed,self.processed/elapsed if elapsed and self.processed else None,eta,
            100*self.terminal/self.total if self.total else None)

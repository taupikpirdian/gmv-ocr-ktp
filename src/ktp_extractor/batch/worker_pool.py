"""One in-flight task per spawn process; coordinator owns a separate bounded waiting queue."""
from dataclasses import dataclass
import multiprocessing as mp
from multiprocessing.connection import Connection
from time import monotonic
from ktp_extractor.models.batch_job import BatchJob
from ktp_extractor.models.batch_result import BatchResult
from .worker import WorkerRuntime, worker_main


@dataclass
class WorkerSlot:
    worker_id: str
    process: object
    connection: Connection
    started_at: float
    ready: bool = False
    assigned: BatchJob | None = None
    task_started_at: float = 0.
    stopped: bool = False


class WorkerPool:
    def __init__(self,config,extraction_config,validation_rules,reference_date,warmup_path=None,
                 collect_digest: bool = False,runtime_factory=WorkerRuntime):
        self.config=config;self.extraction_config=extraction_config;self.validation_rules=validation_rules
        self.reference_date=reference_date;self.warmup_path=warmup_path;self.collect_digest=collect_digest
        self.runtime_factory=runtime_factory;self.context=mp.get_context("spawn")
        self.slots=[];self.lifecycle=[];self.restarts=0;self.forced_terminations=0;self.fatal_code=None

    def _spawn(self,index: int,generation: int = 1) -> WorkerSlot:
        parent,child=self.context.Pipe()
        worker_id=f"worker_{index:02d}_g{generation}"
        process=self.context.Process(target=worker_main,args=(child,worker_id,self.extraction_config,self.validation_rules,
            self.reference_date,self.config.output.save_structured_results,self.collect_digest,self.warmup_path,self.runtime_factory),name=worker_id)
        slot=WorkerSlot(worker_id,process,parent,monotonic())
        process.start();child.close()
        return slot

    def start(self) -> None:
        for index in range(1,self.config.workers+1):self.slots.append(self._spawn(index))

    @property
    def idle(self) -> list[WorkerSlot]:
        return [s for s in self.slots if s.ready and s.assigned is None and not s.stopped and s.process.is_alive()]

    @property
    def active(self) -> int:
        return sum(s.assigned is not None for s in self.slots)

    @property
    def all_ready(self) -> bool:
        return bool(self.slots) and all(s.ready and not s.stopped for s in self.slots)

    def submit(self,slot: WorkerSlot,job: BatchJob) -> None:
        if slot not in self.idle:raise RuntimeError("WORKER_NOT_IDLE")
        slot.assigned=job;slot.task_started_at=monotonic()
        try:slot.connection.send(job)
        except (OSError,EOFError):self._terminate(slot)

    def _terminate(self,slot: WorkerSlot) -> None:
        if slot.process.is_alive():
            slot.process.terminate();slot.process.join(.5)
            if slot.process.is_alive():slot.process.kill();slot.process.join(.5)
        else:slot.process.join(.1)

    def poll(self) -> list[dict]:
        events=[]
        for index,slot in enumerate(list(self.slots)):
            if slot.stopped:continue
            try:
                while slot.connection.poll():
                    message=slot.connection.recv()
                    if message.get("kind")=="ready":
                        slot.ready=True
                        message["startup_ms"]=(monotonic()-slot.started_at)*1000
                        self.lifecycle.append(dict(message));events.append(message)
                    elif message.get("kind")=="result":
                        result=message["result"]
                        if slot.assigned and (result.sequence,result.attempt)==(slot.assigned.sequence,slot.assigned.attempt):
                            message["job"]=slot.assigned;slot.assigned=None;events.append(message)
                        else:events.append({"kind":"duplicate"})
                    elif message.get("kind")=="fatal":
                        self.fatal_code=message["error_code"];self._terminate(slot)
            except (EOFError,OSError):pass
            timed_out=slot.assigned is not None and monotonic()-slot.task_started_at>self.config.task_timeout_seconds
            start_timed_out=not slot.ready and monotonic()-slot.started_at>self.config.worker_start_timeout_seconds
            if timed_out or start_timed_out:self._terminate(slot)
            if not slot.process.is_alive():
                if slot.assigned:
                    job=slot.assigned;slot.assigned=None
                    events.append({"kind":"result","job":job,"result":BatchResult(job.sequence,job.document_id,job.attempt,
                        "FAILED","FAILED",slot.worker_id,"TASK_TIMEOUT" if timed_out else "WORKER_TERMINATED",
                        (monotonic()-slot.task_started_at)*1000)})
                slot.connection.close();slot.stopped=True
                if start_timed_out:self.fatal_code="WORKER_START_TIMEOUT"
                if not self.fatal_code and self.restarts<self.config.max_worker_restarts:
                    self.restarts+=1
                    self.slots[index]=self._spawn(index+1,self.restarts+1)
                elif not self.fatal_code:self.fatal_code="WORKER_RECOVERY_EXHAUSTED"
        return events

    def shutdown(self,timeout: float | None = None) -> None:
        deadline=monotonic()+(timeout if timeout is not None else self.config.shutdown_timeout_seconds)
        for slot in self.slots:
            if not slot.stopped:
                try:slot.connection.send(None)
                except (OSError,EOFError):pass
        for slot in self.slots:
            slot.process.join(max(0.,deadline-monotonic()))
            if slot.process.is_alive():
                self.forced_terminations+=1;self._terminate(slot)
            slot.connection.close()
            slot.stopped=True

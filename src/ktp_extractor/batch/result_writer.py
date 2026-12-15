"""Single-coordinator incremental storage. Summary-only is the privacy default."""
from abc import ABC,abstractmethod
import csv
import json
import os
from pathlib import Path
from time import monotonic
from ktp_extractor.models.batch_result import BatchResult


class BatchResultWriter(ABC):
    @abstractmethod
    def write(self,result: BatchResult) -> None:...
    @abstractmethod
    def flush(self) -> None:...
    @abstractmethod
    def close(self) -> None:...


class SummaryOnlyWriter(BatchResultWriter):
    def __init__(self):self.written=0
    def write(self,result: BatchResult) -> None:self.written+=1
    def flush(self) -> None:pass
    def close(self) -> None:pass


class JSONLResultWriter(BatchResultWriter):
    def __init__(self,path: Path,flush_interval_seconds: float = 1.):
        path.parent.mkdir(parents=True,exist_ok=True,mode=0o700);path.parent.chmod(0o700)
        fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|getattr(os,"O_NOFOLLOW",0),0o600)
        self.stream=os.fdopen(fd,"wb",buffering=0);self.written=0;self.last_flush=monotonic()
        self.interval=flush_interval_seconds;self.failed=False

    def write(self,result: BatchResult) -> None:
        if self.failed:raise OSError("RESULT_WRITER_FAILED")
        payload={**result.safe_dict(),"human_verification_status":"unreviewed"}
        if result.structured is not None:payload["result"]=result.structured
        data=(json.dumps(payload,ensure_ascii=False,allow_nan=False)+"\n").encode()
        start=self.stream.tell()
        try:
            remaining=memoryview(data)
            while remaining:
                count=self.stream.write(remaining)
                if not count:raise OSError("DISK_WRITE_ERROR")
                remaining=remaining[count:]
            if monotonic()-self.last_flush>=self.interval:self.flush()
            self.written+=1
        except OSError:
            self.failed=True
            try:os.ftruncate(self.stream.fileno(),start)
            except OSError:pass
            raise OSError("DISK_WRITE_ERROR") from None

    def flush(self) -> None:
        self.stream.flush();os.fsync(self.stream.fileno());self.last_flush=monotonic()

    def close(self) -> None:
        if not self.stream.closed:
            try:self.flush()
            finally:self.stream.close()


class TechnicalCSV:
    def __init__(self,path: Path,fields: list[str]):
        fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        self.stream=os.fdopen(fd,"w",newline="",buffering=1)
        self.writer=csv.DictWriter(self.stream,fieldnames=fields,extrasaction="ignore")
        self.writer.writeheader()

    def write(self,row: dict) -> None:self.writer.writerow(row)
    def close(self) -> None:
        if not self.stream.closed:
            try:self.stream.flush()
            finally:self.stream.close()

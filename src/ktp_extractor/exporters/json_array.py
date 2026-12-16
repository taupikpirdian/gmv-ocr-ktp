"""Streaming JSON arrays, private temporary files, atomic publication by one coordinator."""
from collections import Counter
import json
import os
from pathlib import Path
from time import monotonic
from uuid import uuid4
from ktp_extractor.batch.result_writer import BatchResultWriter, JSONLResultWriter, TechnicalCSV
from ktp_extractor.models.batch_result import BatchResult
from ktp_extractor.utils.storage import write_private
from .mapper import GMVOutputMapper, validate_record


class IncrementalJSONArray:
    def __init__(self, path: Path, flush_interval: float = 1.):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        path.parent.chmod(0o700)
        if path.exists() or path.is_symlink():raise FileExistsError('OUTPUT_EXISTS')
        self.temporary = path.with_name('.'+path.name+'.'+uuid4().hex+'.tmp')
        fd = os.open(self.temporary, os.O_WRONLY|os.O_CREAT|os.O_EXCL|getattr(os, 'O_NOFOLLOW', 0), 0o600)
        self.stream = os.fdopen(fd, 'w+b', buffering=0)
        self.count = 0;self.interval = flush_interval;self.last_flush = monotonic();self.finalized = False
        self._write_all(b'[\n')

    def _write_all(self, data: bytes) -> None:
        remaining = memoryview(data)
        while remaining:
            count = self.stream.write(remaining)
            if not count:raise OSError('DISK_WRITE_ERROR')
            remaining = remaining[count:]

    def append(self, row: dict) -> None:
        if self.finalized:raise ValueError('ARRAY_ALREADY_FINALIZED')
        data = ((',' if self.count else '')+json.dumps(row, ensure_ascii=False, allow_nan=False)+'\n').encode('utf-8')
        position = self.stream.tell()
        try:
            self._write_all(data)
            if monotonic()-self.last_flush >= self.interval:self.flush()
        except OSError:
            try:self.stream.truncate(position);self.stream.seek(position)
            except OSError:pass
            raise OSError('DISK_WRITE_ERROR') from None
        self.count += 1

    def flush(self) -> None:
        if not self.stream.closed:
            self.stream.flush();os.fsync(self.stream.fileno());self.last_flush = monotonic()

    def finalize(self, partial: bool = False) -> Path:
        if self.finalized:raise ValueError('ARRAY_ALREADY_FINALIZED')
        target = self.path.with_name(self.path.stem+'.partial.json') if partial else self.path
        if target.exists() or target.is_symlink():raise FileExistsError('OUTPUT_EXISTS')
        try:
            self._write_all(b']\n');self.flush();self.stream.close()
            # The private run directory has exactly one writer. Never replace an existing target.
            if target.exists() or target.is_symlink():raise FileExistsError('OUTPUT_EXISTS')
            os.rename(self.temporary, target)
            directory_fd = os.open(target.parent, os.O_RDONLY)
            try:os.fsync(directory_fd)
            finally:os.close(directory_fd)
            self.finalized = True
            return target
        finally:
            if not self.stream.closed:self.stream.close()


class JSONExportWriter(BatchResultWriter):
    """Main business arrays plus a separately protected review result and path manifest."""
    def __init__(self, directory: Path, flush_interval_seconds: float = 1., input_path: str | None = None):
        self.results = IncrementalJSONArray(directory/'results.json', flush_interval_seconds)
        self.failed = IncrementalJSONArray(directory/'failed.json', flush_interval_seconds)
        self.technical = JSONLResultWriter(directory/'technical_results.jsonl', flush_interval_seconds)
        self.manifest = TechnicalCSV(directory/'manifest.csv', ['document_id','source_file','relative_path',
            'output_file','output_index','validation_status','requires_review','export_issue_codes'])
        self.directory = directory;self.mapper = GMVOutputMapper();self.written = 0;self.counts = Counter()
        self.input_path = input_path
        self.closed = False

    def write(self, result: BatchResult) -> None:
        if not result.source_file or result.relative_path is None:raise ValueError('SOURCE_CONTEXT_REQUIRED')
        output_file = None;index = None;issues = []
        payload = result.structured or {}
        if result.job_status == 'CANCELLED':
            self.counts['cancelled'] += 1
        elif result.validation_status == 'UNSUPPORTED' or payload.get('document_type') == 'non_ktp':
            output_file = 'failed.json';index = self.failed.count
            self.failed.append({'source_file': result.source_file, 'status': 'UNSUPPORTED', 'error_code': 'UNSUPPORTED_DOCUMENT'})
            self.counts['unsupported'] += 1
        elif result.job_status == 'FAILED' or result.validation_status == 'FAILED':
            output_file = 'failed.json';index = self.failed.count
            self.failed.append({'source_file': result.source_file, 'status': 'FAILED', 'error_code': result.error_code or 'OCR_ERROR'})
            self.counts['failed'] += 1
        elif payload.get('document_type') not in {'ktp', 'sim'}:
            output_file = 'failed.json';index = self.failed.count
            self.failed.append({'source_file': result.source_file, 'status': 'FAILED', 'error_code': 'DOCUMENT_TYPE_UNKNOWN'})
            self.counts['failed'] += 1
        else:
            output_file = 'results.json';index = self.results.count
            mapped, issues = self.mapper.map(payload, result.source_file)
            is_review = result.validation_status != 'READY' or bool(issues)
            mapped['status'] = 'NEEDS_REVIEW' if is_review else 'READY'
            validate_record(mapped)
            self.results.append(mapped)
            self.counts['extracted'] += 1
            self.counts['needs_review' if is_review else 'ready'] += 1
        self.technical.write(result)
        self.manifest.write({'document_id':result.document_id,'source_file':result.source_file,
            'relative_path':result.relative_path,'output_file':output_file,'output_index':index,
            'validation_status':result.validation_status,'requires_review':result.validation_status=='NEEDS_REVIEW' or bool(issues),
            'export_issue_codes':json.dumps(issues,separators=(',',':'))})
        self.written += 1

    def flush(self) -> None:
        for stream in (self.results,self.failed,self.technical):stream.flush()

    def close(self) -> None:
        if not self.closed:
            failure = False
            for operation in (self.flush,self.technical.close,self.manifest.close):
                try:operation()
                except OSError:failure = True
            self.closed = True
            if failure:raise OSError('DISK_WRITE_ERROR')

    def finalize(self, summary: dict, started_at: float | None = None) -> dict:
        partial = summary['status'] != 'COMPLETED'
        results = self.results.finalize(partial)
        failures = self.failed.finalize(partial)
        elapsed = monotonic()-started_at if started_at is not None else summary['performance']['elapsed_seconds']
        performance=summary['performance'];processed=summary['summary']['processed']
        performance['elapsed_seconds']=elapsed
        performance['images_per_second']=processed/elapsed if elapsed else None
        performance['images_per_minute']=processed/elapsed*60 if elapsed else None
        performance['estimated_50k_hours']=50000/(processed/elapsed)/3600 if processed and elapsed else None
        counts = summary['summary']
        flat = {'input_path':self.input_path,'total_files':counts['discovered'],'processed':counts['processed'],
            **{name:self.counts[name] for name in ('extracted','ready','needs_review','failed','unsupported','cancelled')},
            'duration_seconds':elapsed,'images_per_second':counts['processed']/elapsed if elapsed else None,
            'workers':summary['workers'],'status':summary['status'],
            'results_file':results.name,'failed_file':failures.name,'records_written':self.written,
            'pending':counts['pending']}
        write_private(self.directory/'summary.json',json.dumps(flat,indent=2,allow_nan=False)+'\n')
        return flat

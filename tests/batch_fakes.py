"""Serializable synthetic runtimes used by genuine spawn integration tests."""
import os
from time import sleep
from ktp_extractor.models.batch_result import BatchResult

class FakeRuntime:
    def __init__(self,extraction,rules,reference,save_results=False,collect_digest=False):
        self.save=save_results;self.digest=collect_digest;self.initialized=False
    def initialize(self):
        import socket
        try:socket.getaddrinfo("localhost",80)
        except PermissionError:pass
        else:raise AssertionError("WORKER_NETWORK_NOT_BLOCKED")
        self.initialized=True
    def execute(self,job):
        assert self.initialized
        value=job.source_path.read_text()
        if value=='crash' and job.attempt==1:os._exit(23)
        if value=='timeout':raise TimeoutError('PRIVATE DATA MUST NOT LEAK')
        if value=='slow':sleep(.08)
        if value=='hang':sleep(1)
        if value=='retry' and job.attempt==1:
            return BatchResult(job.sequence,job.document_id,job.attempt,'FAILED','FAILED',error_code='TEMPORARY_OCR_ERROR',duration_ms=1.)
        if value=='corrupt':return BatchResult(job.sequence,job.document_id,job.attempt,'FAILED','FAILED',error_code='CORRUPT_IMAGE',duration_ms=1.)
        status='NEEDS_REVIEW' if value=='review' else 'UNSUPPORTED' if value=='unsupported' else 'READY'
        return BatchResult(job.sequence,job.document_id,job.attempt,'COMPLETED',status,duration_ms=1.,
            structured={'data':{'nama_lengkap':'NAMA FIKTIF'}} if self.save else None,
            semantic_digest='synthetic-digest' if self.digest else None)
    def close(self):pass

class BadInit(FakeRuntime):
    def initialize(self):raise RuntimeError('SENSITIVE PATH')


class ExportRuntime(FakeRuntime):
    def execute(self,job):
        result=super().execute(job)
        if result.job_status=='COMPLETED':
            result.structured={'document_type':'non_ktp' if result.validation_status=='UNSUPPORTED' else 'ktp',
                'data':{'nik':'0000000000000000','nama_lengkap':'NAMA FIKTIF','kewarganegaraan':'WNI'},
                'field_results':{},'warnings':[]}
        return result

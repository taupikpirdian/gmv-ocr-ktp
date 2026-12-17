"""Streaming coordinator; only live jobs and bounded latency samples are retained."""
from collections import Counter, deque
from dataclasses import asdict
from datetime import date
import json
from pathlib import Path
import random
from time import monotonic, sleep
import numpy as np
from ktp_extractor.config import ExtractionConfig
from ktp_extractor.models.ktp_data import ALL_FIELDS
from ktp_extractor.exporters.json_array import JSONExportWriter
from ktp_extractor.models.batch_result import BatchResult
from ktp_extractor.utils.offline import install_offline_guard
from ktp_extractor.utils.storage import write_private
from ktp_extractor.validators.validation_rules import ValidationRules
from .configuration import BatchConfig
from .control import BatchControl, terminal_controls
from .progress_tracker import ProgressTracker
from .resource_monitor import ResourceMonitor, ResourceGuard
from .result_writer import SummaryOnlyWriter, JSONLResultWriter, TechnicalCSV
from .retry_handler import RetryHandler
from .scanner import DirectoryScanner
from .run_directory import create_run_directory
from .worker import WorkerRuntime
from .worker_pool import WorkerPool


class BatchProcessor:
    def __init__(self,config=None,extraction_config=None,validation_rules=None,control=None,
                 runtime_factory=WorkerRuntime,progress_callback=None):
        self.config=config or BatchConfig()
        full_export = self.config.output.save_structured_results and self.config.output.format=='json'
        self.extraction=extraction_config or (ExtractionConfig(enabled_fields=ALL_FIELDS) if full_export else ExtractionConfig())
        self.validation=validation_rules or ValidationRules();self.control=control or BatchControl()
        self.runtime_factory=runtime_factory;self.progress_callback=progress_callback
        self.digests={}

    def scanner(self,input,output,limit):
        return DirectoryScanner(input,self.config.recursive,self.config.supported_extensions,(output,Path('output').resolve()),limit)

    def run(self,input: Path,output: Path=Path('output/batch'),limit: int | None=100,
            warmup: bool=False,collect_digest: bool=False,interactive: bool=True) -> dict:
        if collect_digest and (limit is None or limit>1000):raise ValueError('DIGEST_COLLECTION_REQUIRES_BOUNDED_BENCHMARK')
        install_offline_guard();started=monotonic();cfg=self.config
        scanner=self.scanner(input,output,limit)
        first=None;total=0
        with terminal_controls(self.control,interactive) as poll_keys:
            if self.progress_callback:
                self.progress_callback(ProgressTracker().snapshot("SCANNING"),None)
            for job in scanner.discover():
                first=first or job.source_path;total+=1;poll_keys()
                if self.control.stopped.is_set():break
            inventory_signature=scanner.signature.hexdigest();scan_seconds=monotonic()-started
            # A cancelled initial scan selects only the files already counted.
            selected_limit=total if self.control.stopped.is_set() and total else limit
            output.mkdir(parents=True,exist_ok=True,mode=0o700);output.chmod(0o700)
            directory=create_run_directory(output,scanner.root);run_id=directory.name
            write_private(directory/'run_config.json',json.dumps({'batch':asdict(cfg),'extraction':asdict(self.extraction),
                'validation':asdict(self.validation),'limit':limit,'warmup':warmup},indent=2))
            tracker=ProgressTracker(total);tracker.started_at=started
            writer = SummaryOnlyWriter()
            if cfg.output.save_structured_results:
                writer = (JSONExportWriter(directory,cfg.output.flush_interval_seconds,input_path=str(input.resolve())) if cfg.output.format=='json' else
                          JSONLResultWriter(directory/'results.jsonl',cfg.output.flush_interval_seconds))
            details=TechnicalCSV(directory/'processing_metrics.csv',list(BatchResult(0,'',0,'',None).safe_dict())+['ocr_ms','parser_ms','validation_ms'])
            resource_fields=['elapsed_seconds','total_memory_bytes','available_memory_bytes','system_memory_percent','system_cpu_percent',
                'coordinator_rss_bytes','child_rss_bytes','application_rss_bytes','child_processes_observable','active_workers',
                'free_disk_bytes','temperature_celsius','fan_speeds_rpm','thermal_pressure']
            resources=TechnicalCSV(directory/'resource_metrics.csv',resource_fields)
            monitor=ResourceMonitor(directory,cfg.resource);guard=ResourceGuard(cfg.resource);retry=RetryHandler(cfg.retry)
            pool=WorkerPool(cfg,self.extraction,self.validation,date.today(),first if warmup else None,collect_digest,self.runtime_factory)
            pending=deque();errors=Counter();fatal=None;exhausted=False;startup_seconds=None;latest_sample=None
            iterator=self.scanner(input,output,selected_limit).discover() if total else iter(())
            latency=[];latency_count=0;latency_sum=0.;rng=random.Random(0);last_update=0.;state='INITIALIZING';writer_broken=False
            def accept(result):
                nonlocal fatal,writer_broken,latency_count,latency_sum
                source_job = tracker.live.get(result.sequence)
                if not tracker.finish(result):return
                if cfg.output.save_structured_results and source_job is not None:
                    result.source_file = source_job.source_path.name
                    result.relative_path = source_job.source_path.relative_to(scanner.root).as_posix()
                if result.error_code:errors[result.error_code]+=1
                if collect_digest:self.digests[result.document_id]=result.semantic_digest
                if result.duration_ms is not None and result.job_status!='CANCELLED':
                    latency_count+=1;latency_sum+=result.duration_ms
                    if len(latency)<4096:latency.append(result.duration_ms)
                    else:
                        index=rng.randrange(latency_count)
                        if index<4096:latency[index]=result.duration_ms
                if not writer_broken:
                    try:
                        writer.write(result);details.write({**result.safe_dict(),**result.timing})
                    except OSError:
                        writer_broken=True;fatal='DISK_WRITE_ERROR';self.control.stop()
            try:
                if total and not self.control.stopped.is_set():pool.start()
                while True:
                    poll_keys()
                    for event in pool.poll():
                        if event['kind']=='result':
                            result=event['result'];job=event['job']
                            if retry.should_retry(job,result,self.control.stopped.is_set()):
                                scheduled=retry.schedule(job,monotonic());tracker.retry(scheduled);pending.append(scheduled)
                            else:accept(result)
                    if pool.fatal_code and tracker.terminal<total:
                        fatal=pool.fatal_code;self.control.stop()
                    sample=monitor.sample(pool.active)
                    if sample:
                        latest_sample=sample
                        try:resources.write({'elapsed_seconds':monotonic()-started,**sample,
                            'fan_speeds_rpm':json.dumps(sample.get('fan_speeds_rpm'),separators=(',',':'))})
                        except OSError:fatal='DISK_WRITE_ERROR';self.control.stop()
                        action=guard.update(sample)
                        if action in {'DISK_SPACE_LOW','RESOURCE_PAUSE_TIMEOUT'}:fatal=action;self.control.stop()
                        if action=='WARNING':errors['MEMORY_WARNING']+=1
                    stopping=self.control.stopped.is_set()
                    paused=self.control.paused.is_set() or guard.paused
                    if stopping:state='STOPPING'
                    elif paused:state='PAUSING' if pool.active else 'PAUSED'
                    else:state='RUNNING' if pool.all_ready or not total else 'INITIALIZING'
                    # Retried jobs share the same live ledger. Total outstanding never exceeds queue + workers.
                    while not exhausted and len(tracker.live)<cfg.queue_size+cfg.workers:
                        try:job=next(iterator)
                        except StopIteration:exhausted=True;break
                        tracker.register(job);pending.append(job)
                    if stopping:
                        while pending:
                            job=pending.popleft();accept(BatchResult(job.sequence,job.document_id,job.attempt,'CANCELLED',None))
                    elif not paused and pool.all_ready:
                        if startup_seconds is None:startup_seconds=monotonic()-started
                        for slot in pool.idle:
                            index=next((i for i,j in enumerate(pending) if j.available_at<=monotonic()),None)
                            if index is None:break
                            job=pending[index];del pending[index];job=job.start_attempt();tracker.start(job);pool.submit(slot,job)
                    now=monotonic()
                    if now-last_update>=cfg.progress.update_interval_seconds:
                        if self.progress_callback:self.progress_callback(tracker.snapshot(state,pool.active),latest_sample)
                        last_update=now
                    if exhausted and not pending and not pool.active:break
                    sleep(.01)
                if tracker.discovered!=total:fatal='INPUT_CHANGED_DURING_RUN'
                # Compare the complete second metadata scan with the initial inventory.
                if not stopping and total and exhausted:
                    current=self.scanner(input,output,selected_limit);current.count()
                    if current.signature.hexdigest()!=inventory_signature:fatal='INPUT_CHANGED_DURING_RUN'
            except Exception:
                fatal='BATCH_COORDINATOR_ERROR';self.control.stop()
            finally:
                pool.shutdown()
                for job in list(tracker.live.values()):
                    accept(BatchResult(job.sequence,job.document_id,job.attempt,'CANCELLED',None))
                for stream in (writer,details,resources):
                    try:stream.close()
                    except OSError:fatal='DISK_WRITE_ERROR'
            elapsed=monotonic()-started
            state='FAILED' if fatal else 'CANCELLED' if self.control.stopped.is_set() else 'COMPLETED'
            if state=='COMPLETED' and tracker.terminal!=total:state='FAILED';fatal='UNFINISHED_TASKS'
            counts={'discovered':tracker.discovered,'processed':tracker.processed,'ready':tracker.counts['READY'],
                'needs_review':tracker.counts['NEEDS_REVIEW'],'failed':tracker.counts['FAILED'],'unsupported':tracker.counts['UNSUPPORTED'],
                'cancelled':tracker.counts['CANCELLED'],'pending':max(0,total-tracker.terminal),'retry_attempts':tracker.retries}
            rate=tracker.processed/elapsed if elapsed else None
            summary={'schema_version':'1.0','run_id':run_id,'engine':'apple-vision' if self.runtime_factory is WorkerRuntime else 'injected_test_runtime',
                'profile':'accurate','language':'id-ID','workers':cfg.workers,'status':state,'error_code':fatal,'summary':counts,
                'performance':{'elapsed_seconds':elapsed,'scan_seconds':scan_seconds,'startup_seconds':startup_seconds,
                    'worker_lifecycle':pool.lifecycle,'average_processing_ms':latency_sum/latency_count if latency_count else None,
                    **{f'p{p}_latency_ms':float(np.percentile(latency,p)) if latency else None for p in (50,95,99)},
                    'latency_reservoir_capacity':4096,'latency_approximate':latency_count>4096,'images_per_second':rate,
                    'images_per_minute':rate*60 if rate else None,'estimated_50k_hours':50000/rate/3600 if rate else None},
                'resources':monitor.summary(),'control':{'resource_pauses':guard.pause_count,'pause_requests':self.control.pause_requests,
                    'resume_requests':self.control.resume_requests},'queue':{'peak_live_jobs':tracker.peak_live,'maximum_live_jobs':cfg.queue_size+cfg.workers},
                'storage':{'structured_results_enabled':cfg.output.save_structured_results,'records_written':writer.written},
                'workers_restarted':pool.restarts,'forced_terminations':pool.forced_terminations,'duplicate_results_ignored':tracker.duplicates}
            if isinstance(writer,JSONExportWriter):
                try:
                    summary['export'] = writer.finalize(summary,started)
                except (OSError,ValueError):
                    summary['status']='FAILED';summary['error_code']='EXPORT_FINALIZATION_ERROR'
                    fatal='EXPORT_FINALIZATION_ERROR'
            if fatal:errors[fatal]+=1
            from .reporter import report_batch
            report_batch(directory,summary,errors)
            self.run_directory=directory
            return summary

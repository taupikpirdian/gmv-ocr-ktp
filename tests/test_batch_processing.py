import json
from dataclasses import replace
from pathlib import Path
import stat
import threading
from time import sleep
import pytest
from typer.testing import CliRunner
from ktp_extractor.batch.configuration import BatchConfig,ResourceConfig,RetryConfig,OutputConfig
from ktp_extractor.batch.control import BatchControl
from ktp_extractor.batch.processor import BatchProcessor
from ktp_extractor.batch.scanner import DirectoryScanner
from ktp_extractor.batch.resource_monitor import ResourceGuard,ResourceMonitor
from ktp_extractor.batch.progress_tracker import ProgressTracker
from ktp_extractor.batch.retry_handler import RetryHandler
from ktp_extractor.batch.result_writer import JSONLResultWriter
from ktp_extractor.models.batch_job import BatchJob
from ktp_extractor.models.batch_result import BatchResult
from ktp_extractor.cli import app
from batch_fakes import FakeRuntime,BadInit


def dataset(tmp_path,values=('ok',)):
    root=tmp_path/'input';root.mkdir()
    for index,value in enumerate(values):(root/f'{index:04d}.jpg').write_text(value)
    return root

@pytest.mark.parametrize('option,value',[('workers',0),('workers',9),('queue_size',0),('max_workers',9),('recursive',1),('task_timeout_seconds',float('nan'))])
def test_invalid_config(option,value):
    with pytest.raises(ValueError):BatchConfig(**{option:value})

def test_scanner(tmp_path):
    root=dataset(tmp_path);(root/'nested').mkdir();(root/'nested'/'a.PNG').write_text('ok')
    (root/'hidden.jpg').symlink_to(root/'0000.jpg');(root/'.private.jpg').write_text('secret')
    (root/'a.txt').write_text('no');(root/'out').mkdir();(root/'out'/'ignore.jpg').write_text('no')
    scanner=DirectoryScanner(root,exclude=(root/'out',),limit=None)
    jobs=list(scanner.discover())
    assert len(jobs)==2 and scanner.stats.unsupported_files==1 and scanner.stats.symbolic_links==1
    assert scanner.stats.hidden_entries==1 and all(j.document_id.startswith('doc_') for j in jobs)
    assert [j.document_id for j in jobs]==[j.document_id for j in scanner.discover()]
    assert len(list(DirectoryScanner(root,limit=1).discover()))==1
    assert len(list(DirectoryScanner(root,recursive=False).discover()))==1
    with pytest.raises(ValueError):DirectoryScanner(root/'missing')

def test_empty_scanner(tmp_path):assert DirectoryScanner(tmp_path).count().supported_files==0

@pytest.mark.parametrize('workers',[1,2,4])
def test_spawn_batch(tmp_path,workers):
    root=dataset(tmp_path,('ok','review','unsupported','corrupt','retry'))
    processor=BatchProcessor(BatchConfig(workers=workers,queue_size=1),runtime_factory=FakeRuntime)
    summary=processor.run(root,tmp_path/'out',interactive=False)
    c=summary['summary']
    assert summary['status']=='COMPLETED' and c['processed']==5 and c['ready']==2
    assert c['failed']==1 and c['needs_review']==1 and c['unsupported']==1 and c['retry_attempts']==1
    assert summary['queue']['peak_live_jobs']<=workers+1
    assert not (processor.run_directory/'results.jsonl').exists()
    text=(processor.run_directory/'batch_summary.json').read_text()
    assert str(root) not in text and 'NAMA FIKTIF' not in text
    assert len(summary['performance']['worker_lifecycle'])==workers

def test_worker_crash_retry(tmp_path):
    root=dataset(tmp_path,('crash','ok'))
    summary=BatchProcessor(runtime_factory=FakeRuntime).run(root,tmp_path/'out',interactive=False)
    assert summary['summary']['processed']==2 and summary['summary']['retry_attempts']==1
    assert summary['workers_restarted']==1 and summary['status']=='COMPLETED'

def test_init_failure(tmp_path):
    summary=BatchProcessor(runtime_factory=BadInit).run(dataset(tmp_path),tmp_path/'out',interactive=False)
    assert summary['status']=='FAILED' and summary['summary']['cancelled']==1
    assert 'SENSITIVE' not in json.dumps(summary)

def test_cancel_pause_resume(tmp_path):
    root=dataset(tmp_path,('slow',)*20);control=BatchControl();control.pause()
    processor=BatchProcessor(BatchConfig(queue_size=1),control=control,runtime_factory=FakeRuntime)
    def actions():
        sleep(.3);control.resume();sleep(.8);control.stop()
    thread=threading.Thread(target=actions);thread.start()
    summary=processor.run(root,tmp_path/'out',interactive=False);thread.join()
    assert summary['status']=='CANCELLED'
    c=summary['summary'];assert c['processed']+c['cancelled']==20 and c['pending']==0
    assert summary['control']['pause_requests']==1 and summary['control']['resume_requests']==1

def test_progress_duplicate_eta():
    now=[0.];tracker=ProgressTracker(4,lambda:now[0])
    for i in (1,2):
        job=BatchJob(i,'doc',Path('unused'),attempt=1);tracker.register(job);now[0]+=1
        result=BatchResult(i,'doc',1,'COMPLETED','READY');assert tracker.finish(result)
        assert not tracker.finish(result)
    snap=tracker.snapshot('RUNNING');assert snap.processed==2 and snap.estimated_remaining_seconds==2
    assert snap.percentage==50 and tracker.duplicates==2

def test_guard():
    now=[0.];guard=ResourceGuard(ResourceConfig(),lambda:now[0])
    sample={'free_disk_bytes':1024**4,'system_memory_percent':75}
    assert guard.update(sample)=='WARNING'
    sample['system_memory_percent']=85;assert guard.update(sample)=='PAUSED'
    sample['system_memory_percent']=74;assert guard.update(sample)=='PAUSED'
    sample['system_memory_percent']=70;assert guard.update(sample)=='RESUMED'
    sample['free_disk_bytes']=0;assert guard.update(sample)=='DISK_SPACE_LOW'

def test_monitor(tmp_path):
    monitor=ResourceMonitor(tmp_path,ResourceConfig());sample=monitor.sample(force=True)
    assert sample['application_rss_bytes']>0
    assert sample['temperature_celsius'] is None or 0<sample['temperature_celsius']<150
    assert monitor.sample() is None


def test_monitor_records_available_hardware_sensors(tmp_path):
    class Sensors:
        def sample(self):return {'temperature_celsius':68.5,'fan_speeds_rpm':[2700.,2900.]}
    monitor=ResourceMonitor(tmp_path,ResourceConfig())
    monitor.sensors=Sensors()
    sample=monitor.sample(force=True)
    assert sample['temperature_celsius']==68.5
    assert sample['fan_speeds_rpm']==[2700.,2900.]
    assert monitor.summary()['peak_temperature_celsius']==68.5

@pytest.mark.parametrize('code,retryable',[('TEMPORARY_OCR_ERROR',True),('CORRUPT_IMAGE',False),('INVALID_NIK',False),('IMAGE_NOT_FOUND',False)])
def test_retry(code,retryable):
    job=BatchJob(1,'doc',Path('unused'),attempt=1);handler=RetryHandler(RetryConfig())
    result=BatchResult(1,'doc',1,'FAILED','FAILED',error_code=code)
    assert handler.should_retry(job,result)==retryable
    assert not handler.should_retry(replace(job,attempt=2),result)
    assert not handler.should_retry(job,result,True)

def test_jsonl(tmp_path):
    path=tmp_path/'out'/'results.jsonl';writer=JSONLResultWriter(path)
    writer.write(BatchResult(1,'doc',1,'COMPLETED','READY',structured={'data':{'nama_lengkap':'NAMA FIKTIF'}}));writer.close()
    assert json.loads(path.read_text())['result']['data']['nama_lengkap']=='NAMA FIKTIF'
    assert stat.S_IMODE(path.stat().st_mode)==0o600 and stat.S_IMODE(path.parent.stat().st_mode)==0o700
    with pytest.raises(FileExistsError):JSONLResultWriter(path)

def test_disk_failure(tmp_path,monkeypatch):
    writer=JSONLResultWriter(tmp_path/'results.jsonl',.05)
    monkeypatch.setattr(writer,'flush',lambda:(_ for _ in ()).throw(OSError('disk full')))
    writer.last_flush=0
    with pytest.raises(OSError,match='DISK_WRITE_ERROR'):writer.write(BatchResult(1,'doc',1,'COMPLETED','READY'))
    assert writer.written==0 and (tmp_path/'results.jsonl').stat().st_size==0
    writer.stream.close()

def test_dry_run_no_ocr(tmp_path,monkeypatch):
    root=dataset(tmp_path,('not-image',))
    monkeypatch.setattr(BatchProcessor,'run',lambda *a,**k:pytest.fail('OCR invoked'))
    result=CliRunner().invoke(app,['batch','--input',str(root),'--dry-run'])
    assert result.exit_code==0 and 'supported_files' in result.stdout

def test_structured_opt_in(tmp_path):
    cfg=BatchConfig(output=OutputConfig(save_structured_results=True,format="jsonl"))
    processor=BatchProcessor(cfg,runtime_factory=FakeRuntime)
    processor.run(dataset(tmp_path),tmp_path/'out',interactive=False)
    assert len((processor.run_directory/'results.jsonl').read_text().splitlines())==1

def test_timeout_max_attempts(tmp_path):
    summary=BatchProcessor(BatchConfig(retry=RetryConfig(delay_seconds=0)),runtime_factory=FakeRuntime).run(
        dataset(tmp_path,('timeout',)),tmp_path/'out',interactive=False)
    assert summary['summary']['failed']==1 and summary['summary']['retry_attempts']==1
    assert 'PRIVATE DATA' not in json.dumps(summary)

def test_resource_pause_resume_integration(tmp_path,monkeypatch):
    from ktp_extractor.batch import processor as module
    original=module.ResourceMonitor
    class Monitor(original):
        def sample(self,*args,**kwargs):
            result=super().sample(*args,force=True)
            result['system_memory_percent']=90 if self.samples==1 else 60
            return result
    monkeypatch.setattr(module,'ResourceMonitor',Monitor)
    summary=BatchProcessor(runtime_factory=FakeRuntime).run(dataset(tmp_path),tmp_path/'out',interactive=False)
    assert summary['status']=='COMPLETED' and summary['control']['resource_pauses']==1

def test_coordinator_disk_failure_flushes_partial(tmp_path,monkeypatch):
    original=JSONLResultWriter.write
    def write(self,result):
        if self.written==1:raise OSError('PRIVATE PATH')
        original(self,result)
    monkeypatch.setattr(JSONLResultWriter,'write',write)
    cfg=BatchConfig(queue_size=1,output=OutputConfig(save_structured_results=True,format="jsonl"))
    processor=BatchProcessor(cfg,runtime_factory=FakeRuntime)
    summary=processor.run(dataset(tmp_path,('ok',)*5),tmp_path/'out',interactive=False)
    assert summary['status']=='FAILED' and summary['error_code']=='DISK_WRITE_ERROR'
    assert summary['storage']['records_written']==1
    assert len((processor.run_directory/'results.jsonl').read_text().splitlines())==1
    assert summary['summary']['processed']+summary['summary']['cancelled']==5

def test_empty_batch(tmp_path):
    root=tmp_path/'empty';root.mkdir()
    result=BatchProcessor(runtime_factory=BadInit).run(root,tmp_path/'out',interactive=False)
    assert result['status']=='COMPLETED' and result['summary']['processed']==0

def test_common_configuration(tmp_path):
    from ktp_extractor.config import ExtractionConfig
    from ktp_extractor.validators.validation_rules import ValidationRules
    path=tmp_path/'config.json';path.write_text(json.dumps({'batch':{'workers':2}}))
    assert BatchConfig.load(path).workers==2
    assert ExtractionConfig.load(path).language_correction is True
    assert ValidationRules.load(path).priority_fields==('nik','nama_lengkap')

def test_python_network_guard():
    import socket
    from ktp_extractor.utils.offline import install_offline_guard
    install_offline_guard()
    with pytest.raises(PermissionError):socket.getaddrinfo('localhost',80)

def test_benchmark_reports(tmp_path):
    from ktp_extractor.batch.benchmark import benchmark_workers
    root=dataset(tmp_path,('ok','review'))
    result=benchmark_workers(root,tmp_path/'bench',(1,2),2,1,runtime_factory=FakeRuntime)
    assert all(r['result_consistency'] for r in result['comparison'])
    assert result['comparison'][0]['speedup']==1
    for filename in ('worker_comparison.json','worker_comparison.csv','worker_benchmark.md','resource_metrics.csv','processing_details.csv'):
        text=(tmp_path/'bench'/filename).read_text()
        assert str(root) not in text and 'NAMA FIKTIF' not in text and 'synthetic-digest' not in text
    with pytest.raises(FileExistsError):benchmark_workers(root,tmp_path/'bench',(1,),2,1,runtime_factory=FakeRuntime)

def test_task_timeout_releases_worker(tmp_path):
    cfg=BatchConfig(task_timeout_seconds=.1,retry=RetryConfig(max_attempts=1))
    summary=BatchProcessor(cfg,runtime_factory=FakeRuntime).run(dataset(tmp_path,('hang','ok')),tmp_path/'out',interactive=False)
    assert summary['summary']['failed']==1 and summary['summary']['ready']==1
    assert summary['workers_restarted']==1 and summary['summary']['retry_attempts']==0

def test_inaccessible_directory_safe(tmp_path,monkeypatch):
    from ktp_extractor.batch import scanner as module
    root=dataset(tmp_path);private=root/'sensitive';private.mkdir();(private/'hidden.jpg').write_text('no')
    original=module.os.scandir
    def scan(path):
        if Path(path)==private:raise PermissionError('SENSITIVE PATH')
        return original(path)
    monkeypatch.setattr(module.os,'scandir',scan)
    scanner=DirectoryScanner(root,limit=None);assert len(list(scanner.discover()))==1
    assert scanner.stats.errors['DIRECTORY_ACCESS_ERROR']==1 and 'SENSITIVE' not in str(scanner.stats.safe_dict())

def test_input_output_exclusion(tmp_path):
    with pytest.raises(ValueError,match='INPUT_IS_OUTPUT_DIRECTORY'):DirectoryScanner(tmp_path,exclude=(tmp_path,))

def test_ctrl_c_graceful_handler_restored():
    import signal
    from ktp_extractor.batch.control import terminal_controls
    previous=signal.getsignal(signal.SIGINT);control=BatchControl()
    with terminal_controls(control,enabled=False):
        signal.raise_signal(signal.SIGINT)
        assert control.stopped.is_set()
    assert signal.getsignal(signal.SIGINT)==previous


def test_resource_pause_timeout():
    now=[0.];guard=ResourceGuard(ResourceConfig(maximum_pause_seconds=1),lambda:now[0])
    sample={'system_memory_percent':90,'free_disk_bytes':1024**4}
    assert guard.update(sample)=='PAUSED';now[0]=2
    assert guard.update(sample)=='RESOURCE_PAUSE_TIMEOUT'

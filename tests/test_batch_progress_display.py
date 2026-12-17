from io import StringIO

from rich.console import Console
from typer.testing import CliRunner

from ktp_extractor.batch.configuration import BatchConfig, ProgressConfig, ResourceConfig
from ktp_extractor.batch.processor import BatchProcessor
from ktp_extractor.batch.progress_tracker import ProgressTracker
from ktp_extractor.cli import app
from batch_fakes import FakeRuntime


def test_running_resources_remain_visible_in_narrow_terminal(monkeypatch,tmp_path):
    from ktp_extractor import cli
    output=StringIO()
    terminal=Console(file=output,width=80,color_system=None)
    monkeypatch.setattr(cli,'console',terminal)
    sample={'system_cpu_percent':42.5,'system_memory_percent':60.,
            'total_memory_bytes':16*1024**3,'available_memory_bytes':6.4*1024**3,
            'application_rss_bytes':1.5*1024**3,'temperature_celsius':68.5,
            'fan_speeds_rpm':[2719.,2941.]}

    def run(self,*args,**kwargs):
        snapshot=ProgressTracker(10000).snapshot('RUNNING',2)
        self.progress_callback(snapshot,sample)
        self.progress_callback(snapshot,None)
        return {'status':'COMPLETED','run_id':'test_run'}

    monkeypatch.setattr(BatchProcessor,'run',run)
    result=CliRunner().invoke(app,['batch','--input',str(tmp_path)])
    assert result.exit_code==0
    rendered=output.getvalue()
    assert 'CPU sistem 42.5%' in rendered
    assert 'RAM sistem 60.0%' in rendered
    assert '9.6/16.0 GiB' in rendered
    assert 'RAM OCR 1.50 GiB' in rendered
    assert 'Suhu CPU 68.5 °C' in rendered
    assert 'Kipas 1 2719 RPM' in rendered and 'Kipas 2 2941 RPM' in rendered
    assert 'None%' not in rendered


def test_progress_receives_latest_resource_sample_between_measurements(tmp_path):
    root=tmp_path/'input';root.mkdir()
    for index in range(2):(root/f'{index}.jpg').write_text('slow')
    updates=[]
    config=BatchConfig(resource=ResourceConfig(monitoring_interval_seconds=60),
                       progress=ProgressConfig(update_interval_seconds=.05))
    processor=BatchProcessor(config,runtime_factory=FakeRuntime,
        progress_callback=lambda snapshot,sample: updates.append((snapshot.state,sample)))
    result=processor.run(root,tmp_path/'out',interactive=False)
    assert result['status']=='COMPLETED'
    measurements=[sample for state,sample in updates if state!='SCANNING']
    assert len(measurements)>1
    assert all(sample is not None and sample['application_rss_bytes']>0 for sample in measurements)

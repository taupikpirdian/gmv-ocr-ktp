"""Opt-in native spawn test. Run under sandbox-exec with deny network*."""
import os
from pathlib import Path
import pytest
from ktp_extractor.batch.configuration import BatchConfig
from ktp_extractor.batch.processor import BatchProcessor

@pytest.mark.integration
@pytest.mark.parametrize('workers',[1,2])
def test_native_batch_spawn(tmp_path,workers):
    if os.environ.get('RUN_OCR_INTEGRATION')!='1':pytest.skip('explicit native opt-in')
    processor=BatchProcessor(BatchConfig(workers=workers,queue_size=2))
    summary=processor.run(Path('data/synthetic/phase1'),tmp_path/'out',limit=3,interactive=False)
    assert summary['status']=='COMPLETED' and summary['summary']['processed']==3
    assert summary['summary']['failed']==0 and summary['workers_restarted']==0
    assert summary['queue']['peak_live_jobs']<=2+workers
    assert not (processor.run_directory/'results.jsonl').exists()

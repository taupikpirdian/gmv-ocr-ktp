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

@pytest.mark.integration
@pytest.mark.parametrize('workers',[1,2])
def test_native_business_export_with_footer(tmp_path,workers):
    import json
    from ktp_extractor.batch.configuration import OutputConfig
    from ktp_extractor.exporters.mapper import validate_record
    if os.environ.get('RUN_OCR_INTEGRATION')!='1':pytest.skip('explicit native opt-in')
    source=Path('data/synthetic/phase3_1')
    if not source.exists():pytest.skip('run create_phase3_1_dataset.py first')
    processor=BatchProcessor(BatchConfig(workers=workers,output=OutputConfig(save_structured_results=True)))
    summary=processor.run(source,tmp_path/'out',limit=1,interactive=False)
    assert summary['status']=='COMPLETED'
    with (processor.run_directory/'results.json').open(encoding='utf-8') as stream:rows=json.load(stream)
    assert len(rows)==1;validate_record(rows[0])
    assert rows[0]['issued_in']=='JAKARTA UTARA' and rows[0]['issued_at']=='2015-10-02'
    assert rows[0]['birthdate']=='1995-01-01' and rows[0]['is_lifetime'] is True
    assert rows[0]['source_file']=='000 KTP fiktif é_日本.png'

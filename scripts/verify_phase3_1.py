"""Verify only known synthetic Phase 3.1 outputs; never prints identity values or filenames."""
import csv
import json
from pathlib import Path
from time import perf_counter
import tracemalloc
from ktp_extractor.exporters.json_array import IncrementalJSONArray
from ktp_extractor.exporters.mapper import GMVOutputMapper,validate_record
from ktp_extractor.utils.storage import write_private


def verify_native(root: Path) -> list[dict]:
    measurements=[]
    for name in ('single','ten','hundred'):
        runs=sorted((root/name).glob('run_*'))
        if not runs:raise ValueError('NATIVE_VERIFICATION_RUN_MISSING')
        run=runs[-1]
        with (run/'results.json').open(encoding='utf-8') as stream:rows=json.load(stream)
        with (run/'failed.json').open(encoding='utf-8') as stream:failures=json.load(stream)
        summary=json.loads((run/'summary.json').read_text())
        for row in rows:validate_record(row)
        assert all(set(row)=={'source_file','error_code'} for row in failures)
        assert len(rows)==summary['extracted']==summary['ready']+summary['needs_review']
        assert len(failures)==summary['failed']+summary['unsupported']
        assert len(rows)+len(failures)==summary['processed']
        assert summary['processed']+summary['cancelled']+summary['pending']==summary['total_files']
        assert all(row['issued_in']=='JAKARTA UTARA' and row['issued_at']=='2015-10-02' for row in rows)
        assert all(row['birthdate']=='1995-01-01' and row['nik']=='0000000000000000' for row in rows)
        assert all(row['is_lifetime'] is True for row in rows)
        with (run/'manifest.csv').open(encoding='utf-8') as stream:manifest=list(csv.DictReader(stream))
        assert len({row['document_id'] for row in manifest})==summary['total_files']
        assert all(not Path(row['relative_path']).is_absolute() for row in manifest)
        if name=='hundred':
            assert sum(row['source_file']=='nama sama 日本.png' for row in rows)==2
        measurements.append({'scenario':name,'run_id':run.name,'json_load_success':True,
            'every_object_schema_valid':True,'footer_matches_authored_source':True,'summary':summary})
    return measurements


def writer_scale(root: Path) -> dict:
    directory=root/'writer_scale';directory.mkdir(parents=True,exist_ok=True,mode=0o700)
    path=directory/'results.json'
    row,_=GMVOutputMapper().map({'data':{'nik':'0000000000000000','nama_lengkap':'NAMA FIKTIF'}},'synthetic.png')
    tracemalloc.start();started=perf_counter()
    writer=IncrementalJSONArray(path)
    for _ in range(50000):validate_record(row);writer.append(row)
    writer.finalize();elapsed=perf_counter()-started
    _,peak=tracemalloc.get_traced_memory();tracemalloc.stop()
    # Loading all records is only a verification step, excluded from writer memory measurement.
    with path.open(encoding='utf-8') as stream:rows=json.load(stream)
    assert len(rows)==50000
    for record in rows:validate_record(record)
    result={'objects':len(rows),'json_load_success':True,'every_object_schema_valid':True,
        'writer_elapsed_seconds':elapsed,'peak_writer_traced_python_bytes':peak,'output_bytes':path.stat().st_size,
        'ocr_invocations':0,'memory_excludes_json_load_verification':True,
        'timing_includes_tracemalloc_instrumentation':True}
    write_private(directory/'writer_metrics.json',json.dumps(result,indent=2)+'\n')
    return result


if __name__=='__main__':
    root=Path('output/phase3_1')
    native=verify_native(root);scale=writer_scale(root)
    write_private(root/'verification.json',json.dumps({'native':native,'writer_scale':scale},indent=2)+'\n')
    print(json.dumps({'native_runs_verified':len(native),'writer_scale':scale},indent=2))

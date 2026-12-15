"""Aggregate technical telemetry only; never loads structured identity output."""
import csv
import json
from pathlib import Path
from statistics import mean


def analyze(directory: Path) -> dict:
    summary=json.loads((directory/'batch_summary.json').read_text())
    with (directory/'resource_metrics.csv').open() as stream:resources=list(csv.DictReader(stream))
    with (directory/'processing_metrics.csv').open() as stream:details=list(csv.DictReader(stream))
    measured=[r for r in resources if float(r['elapsed_seconds'])>=max(2.,summary['performance']['elapsed_seconds']*.2)]
    rss=[int(r['application_rss_bytes']) for r in measured]
    durations=[float(r['duration_ms']) for r in details if r['duration_ms']]
    quarter=max(1,len(durations)//4)
    ids=[r['document_id'] for r in details]
    result={'run_id':summary['run_id'],'documents':len(details),'unique_documents':len(set(ids)),
        'duplicate_records':len(ids)-len(set(ids)),'missing_records':summary['summary']['discovered']-len(details),
        'rss_after_initial_20_percent_first_bytes':rss[0] if rss else None,
        'rss_after_initial_20_percent_last_bytes':rss[-1] if rss else None,
        'rss_after_initial_20_percent_peak_bytes':max(rss) if rss else None,
        'rss_late_change_bytes':rss[-1]-rss[0] if rss else None,
        'first_quarter_mean_pipeline_ms':mean(durations[:quarter]) if durations else None,
        'last_quarter_mean_pipeline_ms':mean(durations[-quarter:]) if durations else None,
        'sample_count':len(resources),'worker_restarts':summary['workers_restarted'],
        'forced_terminations':summary['forced_terminations'],
        'interpretation':'Short synthetic stability observation, not proof of absence of leaks or production accuracy.'}
    return result

if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser();parser.add_argument('directory',type=Path)
    print(json.dumps(analyze(parser.parse_args().directory),indent=2))

"""Aggregate reports contain no source paths or extracted field values."""
import json
from ktp_extractor.utils.storage import write_private
from .result_writer import TechnicalCSV


def report_batch(directory,summary,errors):
    write_private(directory/'batch_summary.json',json.dumps(summary,indent=2,allow_nan=False))
    stream=TechnicalCSV(directory/'error_summary.csv',['error_code','count'])
    try:
        for code,count in sorted(errors.items()):stream.write({'error_code':code,'count':count})
    finally:stream.close()
    counts=summary['summary'];perf=summary['performance']
    text='# Batch report\n\n'+f"Run: {summary['run_id']}\n\nStatus: {summary['status']}\n\n"
    text+='| Outcome | Count |\n|---|---:|\n'+''.join(f'| {k} | {v} |\n' for k,v in counts.items())
    text+=f"\nEnd-to-end elapsed: {perf['elapsed_seconds']:.3f} s. Throughput: {perf['images_per_second'] or 0:.3f} images/s.\n"
    text+=f"\n50K hours extrapolation: {perf['estimated_50k_hours']}. This is not an actual 50K run.\n"
    text+='\nREADY is automated validation, not human verification. Resume is supported only within this live session. '
    text+='RSS sums coordinator and child processes; shared pages may be counted twice and OS Vision services may be excluded. '
    text+='CPU temperature and fan RPM are sampled from AppleSMC when available; unavailable readings are null. Thermal pressure is unavailable.\n'
    write_private(directory/'batch_report.md',text)

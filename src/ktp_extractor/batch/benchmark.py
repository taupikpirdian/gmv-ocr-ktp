"""Sequential worker-count experiments; never run configurations concurrently."""
import csv
from dataclasses import replace
import json
from pathlib import Path
from statistics import mean
from ktp_extractor.utils.storage import write_private
from .processor import BatchProcessor
from .configuration import BatchConfig
from .result_writer import TechnicalCSV


def benchmark_workers(input: Path,output: Path,workers=(1,2,4,8),limit=100,repeat=3,
                      config=None,extraction=None,validation=None,runtime_factory=None):
    if not 1<=limit<=1000 or not 1<=repeat<=10 or not workers or 1 not in workers or len(set(workers))!=len(workers):
        raise ValueError('INVALID_BENCHMARK_CONFIGURATION')
    cfg=config or BatchConfig()
    for count in workers:replace(cfg,workers=count)
    output.mkdir(parents=True,exist_ok=True,mode=0o700);output.chmod(0o700)
    # Exclusively reserve the comparison before starting expensive experiments.
    reservation=output/'worker_comparison.json'
    write_private(reservation,'{"status":"RUNNING"}\n')
    baseline=None;runs=[];comparisons=[]
    resource_writer=None;detail_writer=None
    try:
        for count in sorted(workers):
            for iteration in range(1,repeat+1):
                kwargs={'runtime_factory':runtime_factory} if runtime_factory else {}
                processor=BatchProcessor(replace(cfg,workers=count,output=replace(cfg.output,save_structured_results=False)),extraction,validation,**kwargs)
                result=processor.run(input,output/'runs',limit,warmup=True,collect_digest=True,interactive=False)
                digests=processor.digests
                if baseline is None:baseline=dict(digests)
                consistent=(digests==baseline and result['status']=='COMPLETED')
                result.update(repeat=iteration,result_consistency=consistent);runs.append(result)
                for name in ('resource_metrics','processing_metrics'):
                    with (processor.run_directory/(name+'.csv')).open() as stream:
                        reader=csv.DictReader(stream)
                        if name=='resource_metrics':
                            if resource_writer is None:resource_writer=TechnicalCSV(output/'resource_metrics.csv',['workers','repeat']+reader.fieldnames)
                            writer=resource_writer
                        else:
                            if detail_writer is None:detail_writer=TechnicalCSV(output/'processing_details.csv',['workers','repeat','result_consistent']+reader.fieldnames)
                            writer=detail_writer
                        for row in reader:
                            row.update(workers=count,repeat=iteration)
                            if name=='processing_metrics':row['result_consistent']=digests.get(row['document_id'])==baseline.get(row['document_id'])
                            writer.write(row)
        sequential=mean(r['performance']['elapsed_seconds'] for r in runs if r['workers']==1)
        for count in sorted(workers):
            selected=[r for r in runs if r['workers']==count]
            elapsed=mean(r['performance']['elapsed_seconds'] for r in selected)
            throughput=sum(r['summary']['processed'] for r in selected)/sum(r['performance']['elapsed_seconds'] for r in selected)
            comparisons.append({'workers':count,'repeat':repeat,'documents_per_run':selected[0]['summary']['discovered'],
                'successful_processing_count':sum(r['summary']['processed']-r['summary']['failed'] for r in selected),
                'failed_processing_count':sum(r['summary']['failed'] for r in selected),
                'average_elapsed_seconds':elapsed,'images_per_second':throughput,'images_per_minute':throughput*60,
                'p95_latency_ms':mean(r['performance']['p95_latency_ms'] or 0 for r in selected),
                'peak_application_rss_bytes':max(r['resources']['peak_application_rss_bytes'] for r in selected),
                'speedup':sequential/elapsed,'parallel_efficiency':sequential/elapsed/count,
                'estimated_50k_hours':50000/throughput/3600 if throughput else None,
                'retry_count':sum(r['summary']['retry_attempts'] for r in selected),
                'result_consistency':all(r['result_consistency'] for r in selected),
                'all_runs_completed':all(r['status']=='COMPLETED' for r in selected)})
        payload={'runs':runs,'comparison':comparisons,'synthetic_is_not_production_accuracy':True}
        write_private(reservation,json.dumps(payload,indent=2),overwrite=True)
        writer=TechnicalCSV(output/'worker_comparison.csv',list(comparisons[0]))
        try:
            for row in comparisons:writer.write(row)
        finally:writer.close()
        eligible=[r for r in comparisons if r['all_runs_completed'] and r['result_consistency'] and not r['failed_processing_count']]
        best=max(eligible,key=lambda r:r['images_per_second']) if eligible else None
        text='# Worker benchmark\n\n| Workers | Total seconds (mean) | Images/s | P95 ms (mean) | Peak RSS bytes | Speedup | Efficiency | 50K hours extrapolation | Consistent |\n|---:|---:|---:|---:|---:|---:|---:|---:|---|\n'
        for r in comparisons:
            text+=f"| {r['workers']} | {r['average_elapsed_seconds']:.3f} | {r['images_per_second']:.3f} | {r['p95_latency_ms']:.2f} | {r['peak_application_rss_bytes']} | {r['speedup']:.3f} | {r['parallel_efficiency']:.3f} | {r['estimated_50k_hours']} | {r['result_consistency']} |\n"
        text+=f"\nFastest consistent tested configuration: {best['workers'] if best else 'N/A'} workers. This is a dataset-specific observation, not a production recommendation.\n"
        text+='\nThroughput includes metadata scanning, process startup, per-worker initialization and warm-up, processing, and worker shutdown. Warm-up is excluded from document outcomes; its duration is separately recorded. Compare actual structured values in memory via private digests; no identity values or digests are published. Input must remain unchanged during experiments.\n'
        write_private(output/'worker_benchmark.md',text)
        return payload
    finally:
        for writer in (resource_writer,detail_writer):
            if writer:writer.close()

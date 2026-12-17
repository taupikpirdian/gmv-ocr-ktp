"""Apple Vision-only extraction CLI. Historical benchmark lives in legacy_cli."""
from dataclasses import replace
from datetime import date
import re
import json
import os
from pathlib import Path
from typing import Optional
import typer
from rich.console import Console
from ktp_extractor.config import ExtractionConfig
from ktp_extractor.models.extraction_result import ExtractionResult
from ktp_extractor.models.ocr_result import OCRResult
from ktp_extractor.parsers.ktp_parser import KTPParser
from ktp_extractor.pipeline import ExtractionPipeline
from ktp_extractor.utils.hardware import detect
from ktp_extractor.utils.logger import quiet_native
from ktp_extractor.utils.storage import write_structured, validate_output_name
from ktp_extractor.validators.ktp_validator import KTPValidator
from ktp_extractor.validators.validation_rules import ValidationRules
from ktp_extractor.models.validation_result import ValidationResult

app = typer.Typer(no_args_is_help=True, pretty_exceptions_enable=False)
console = Console()


def options(path: Path | None, language_correction: bool | None, fields: str | None) -> ExtractionConfig:
    config = ExtractionConfig.load(path)
    if language_correction is not None:
        config = replace(config, language_correction=language_correction)
    if fields is not None:
        config = replace(config, enabled_fields=tuple(k.strip() for k in fields.split(",")))
    return config


def output_preflight(output: Path | None, overwrite: bool, source: Path | None = None) -> None:
    if output:
        validate_output_name(output)
        if source is not None and (output.resolve() == source.resolve() or
                                   (output.exists() and source.exists() and output.samefile(source))):
            raise ValueError("output_cannot_replace_input")
        if (output.exists() or output.is_symlink()) and not overwrite:
            raise FileExistsError("output_exists")


def finish(result: ExtractionResult | ValidationResult, output: Path | None, overwrite: bool) -> None:
    if output:
        write_structured(output, result, overwrite)
    console.print_json(json.dumps(result.safe_summary()))
    if getattr(result, "status", None) == "failed" or getattr(result, "validation_status", None) == "FAILED":
        raise typer.Exit(1)


@app.command()
def doctor() -> None:
    try:
        with quiet_native():
            environment = detect()
        console.print_json(json.dumps(environment))
        if not environment["native_arm64"] or not environment["required_language_available"]:
            raise typer.Exit(1)
    except typer.Exit:
        raise
    except Exception:
        console.print("DOCTOR_ERROR")
        raise typer.Exit(1)


@app.command()
def extract(image: Path = typer.Option(...), output: Optional[Path] = None,
            config: Optional[Path] = None, language_correction: Optional[bool] = None,
            fields: Optional[str] = None, overwrite: bool = False,
            extraction_only: bool = False, reference_date: Optional[str] = None) -> None:
    """Extract once using offline Apple Vision Accurate / id-ID. No values printed."""
    try:
        output_preflight(output, overwrite, image)
        selected = options(config, language_correction, fields)
        pipeline = ExtractionPipeline(selected)
        result = (pipeline.extract(image) if extraction_only else
                  pipeline.extract_validated(image, ValidationRules.load(config), reference(reference_date)))
        finish(result, output, overwrite)
    except typer.Exit:
        raise
    except FileExistsError:
        console.print("OUTPUT_EXISTS: use --overwrite to replace explicitly")
        raise typer.Exit(1)
    except Exception:
        console.print("EXTRACTION_COMMAND_ERROR")
        raise typer.Exit(1)


@app.command(name="parse")
def parse_command(input: Path = typer.Option(...), output: Optional[Path] = None,
                  config: Optional[Path] = None, fields: Optional[str] = None,
                  overwrite: bool = False) -> None:
    """Parse a local standardized OCRResult; does not invoke OCR."""
    try:
        output_preflight(output, overwrite, input)
        selected = options(config, None, fields)
        data = json.loads(input.read_text())
        ocr = OCRResult.from_dict(data)
        # User-supplied IDs may contain personal data; do not trust them in terminal/output.
        from uuid import uuid4
        ocr.image_id = "image_"+uuid4().hex[:12]
        finish(KTPParser(selected).parse(ocr), output, overwrite)
    except typer.Exit:
        raise
    except FileExistsError:
        console.print("OUTPUT_EXISTS: use --overwrite to replace explicitly")
        raise typer.Exit(1)
    except Exception:
        console.print("PARSER_INPUT_ERROR")
        raise typer.Exit(1)


@app.command(name="evaluate-parser")
def evaluate_parser(input: Path = typer.Option(...), ground_truth: Optional[Path] = None,
                    output: Path = Path("output/evaluation"), config: Optional[Path] = None,
                    limit: int = typer.Option(100, min=1, max=100), overwrite: bool = False) -> None:
    """Evaluate correction off/on sequentially on at most 100 images. No raw data saved."""
    try:
        from ktp_extractor.evaluation.runner import evaluate_directory
        summary = evaluate_directory(input, ground_truth, output, ExtractionConfig.load(config), limit, overwrite)
        console.print_json(json.dumps({"reports_generated": True,
                                      "documents_per_condition": summary["runs"][0]["total_documents"],
                                      "language_correction_conditions": [False, True]}))
        if any(run["failed_documents"] for run in summary["runs"]):
            raise typer.Exit(1)
    except typer.Exit:
        raise
    except FileExistsError:
        console.print("OUTPUT_EXISTS: use --overwrite to replace explicitly")
        raise typer.Exit(1)
    except Exception:
        console.print("EVALUATION_ERROR")
        raise typer.Exit(1)



def reference(value: str | None) -> date | None:
    if value is None:
        return None
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise ValueError("invalid_reference_date")
    return date.fromisoformat(value)


@app.command(name="validate")
def validate_command(input: Path = typer.Option(...), output: Optional[Path] = None,
                     config: Optional[Path] = None, reference_date: Optional[str] = None,
                     overwrite: bool = False) -> None:
    """Validate existing extraction JSON; never instantiate or invoke OCR."""
    try:
        output_preflight(output, overwrite, input)
        extraction = ExtractionResult.from_dict(json.loads(input.read_text()))
        result = KTPValidator(ValidationRules.load(config), reference(reference_date)).validate(extraction)
        finish(result, output, overwrite)
    except typer.Exit:
        raise
    except FileExistsError:
        console.print("OUTPUT_EXISTS: use --overwrite to replace explicitly")
        raise typer.Exit(1)
    except Exception:
        console.print("VALIDATION_INPUT_ERROR")
        raise typer.Exit(1)


@app.command(name="evaluate-validation")
def evaluate_validation(input: Path = typer.Option(...), ground_truth: Optional[Path] = None,
                        output: Path = Path("output/validation"), config: Optional[Path] = None,
                        input_format: str = "images", limit: int = typer.Option(100, min=1, max=100),
                        reference_date: Optional[str] = None, overwrite: bool = False,
                        relaxed_min: float = typer.Option(.80, min=0, max=1),
                        balanced_min: float = typer.Option(.90, min=0, max=1),
                        strict_min: float = typer.Option(.95, min=0, max=1)) -> None:
    """Bounded evaluation: extract once, then replay at three validation thresholds."""
    try:
        from ktp_extractor.evaluation.validation_evaluator import evaluate_validation_directory
        summary = evaluate_validation_directory(input, ground_truth, output,
                    ExtractionConfig.load(config) if input_format == "images" else ExtractionConfig(),
                    ValidationRules.load(config), limit, overwrite, input_format,
                    reference(reference_date), {"Relaxed": relaxed_min, "Balanced": balanced_min, "Strict": strict_min})
        console.print_json(json.dumps({"reports_generated": True, "documents": summary["total_documents"],
                                      "threshold_profiles": [r["profile"] for r in summary["profiles"]]}))
    except FileExistsError:
        console.print("OUTPUT_EXISTS: use --overwrite to replace explicitly")
        raise typer.Exit(1)
    except Exception:
        console.print("VALIDATION_EVALUATION_ERROR")
        raise typer.Exit(1)


@app.command(name="batch")
def batch_command(input: Path = typer.Option(...), workers: Optional[int] = typer.Option(None,min=1,max=8),
                  output: Path = Path("output/batch"), config: Optional[Path] = None,
                  recursive: Optional[bool] = None, limit: int = typer.Option(100,min=1),
                  all_images: bool = typer.Option(False,"--all"), save_results: bool = False,
                  dry_run: bool = False, output_format: Optional[str] = None) -> None:
    """Bounded local processing. P pause, R resume, Q stop in an interactive terminal."""
    try:
        from ktp_extractor.batch.configuration import BatchConfig
        from ktp_extractor.batch.processor import BatchProcessor
        from rich.live import Live
        from rich.progress import Progress, BarColumn, TextColumn
        from rich.console import Group
        from rich.text import Text
        selected=BatchConfig.load(config)
        selected=replace(selected,workers=workers if workers is not None else selected.workers,
                         recursive=recursive if recursive is not None else selected.recursive,
                         output=replace(selected.output,save_structured_results=save_results,
                                        format=output_format if output_format is not None else selected.output.format))
        extraction=ExtractionConfig.load(config)
        explicit_fields = config is not None and 'enabled_fields' in json.loads(config.read_text()).get('extraction',{})
        if save_results and selected.output.format=='json' and not explicit_fields:
            from ktp_extractor.models.ktp_data import ALL_FIELDS
            extraction=replace(extraction,enabled_fields=ALL_FIELDS)
        processor=BatchProcessor(selected,extraction,ValidationRules.load(config))
        if dry_run:
            stats=processor.scanner(input,output,None if all_images else limit).count()
            console.print_json(json.dumps({"dry_run":True,**stats.safe_dict(),"configuration":__import__('dataclasses').asdict(selected),
                                           "estimated_duration_seconds":None}))
            return
        progress=Progress(TextColumn("{task.description}"),BarColumn(),TextColumn("{task.completed}/{task.total}"),console=console)
        task=progress.add_task("INITIALIZING",total=0)
        counts=Text(overflow='fold')
        performance=Text(overflow='fold')
        hardware=Text('CPU sistem N/A | RAM sistem N/A\nRAM OCR N/A\nSuhu CPU N/A | Kipas N/A',overflow='fold')
        latest_sample=None
        def update(snapshot,sample):
            nonlocal latest_sample
            if sample is not None:latest_sample=sample
            counts.plain=(f"EXTRACTED {snapshot.ready+snapshot.needs_review} READY {snapshot.ready} REVIEW {snapshot.needs_review} FAILED {snapshot.failed} "
                          f"UNSUPPORTED {snapshot.unsupported} CANCELLED {snapshot.cancelled} PENDING {snapshot.pending}")
            performance.plain=(f"ACTIVE {snapshot.active_workers} RETRY {snapshot.retry_attempts} "
                               f"speed {snapshot.images_per_second or 0:.2f}/s elapsed {snapshot.elapsed_seconds:.1f}s "
                               f"ETA {round(snapshot.estimated_remaining_seconds,1) if snapshot.estimated_remaining_seconds is not None else 'N/A'}")
            if latest_sample is not None:
                cpu=latest_sample['system_cpu_percent']
                cpu_text=f'{cpu:.1f}%' if cpu is not None else 'N/A'
                total=latest_sample['total_memory_bytes']/1024**3
                used=total-latest_sample['available_memory_bytes']/1024**3
                rss=latest_sample['application_rss_bytes']/1024**3
                temperature=latest_sample.get('temperature_celsius')
                temperature_text=f'{temperature:.1f} °C' if temperature is not None else 'N/A'
                fans=latest_sample.get('fan_speeds_rpm')
                fan_text=(' | '.join(f"Kipas {index+1} {speed:.0f} RPM" if speed is not None else f"Kipas {index+1} N/A"
                                     for index,speed in enumerate(fans)) if fans else
                          'Tanpa kipas' if fans == [] else 'Kipas N/A')
                hardware.plain=(f"CPU sistem {cpu_text} | RAM sistem {latest_sample['system_memory_percent']:.1f}% "
                                f"({used:.1f}/{total:.1f} GiB)\nRAM OCR {rss:.2f} GiB\n"
                                f"Suhu CPU {temperature_text} | {fan_text}")
            progress.update(task,total=snapshot.discovered,completed=snapshot.processed+snapshot.cancelled,description=snapshot.state)
        processor.progress_callback=update
        with Live(Group(progress,counts,performance,hardware),console=console,auto_refresh=False) as live:
            original=processor.progress_callback
            def refresh(snapshot,sample):original(snapshot,sample);live.refresh()
            processor.progress_callback=refresh
            summary=processor.run(input,output,None if all_images else limit)
        console.print_json(json.dumps(summary))
        console.print(f"Output run: {summary['run_id']}")
        if summary['status']=="FAILED":raise typer.Exit(1)
        if summary['status']=="CANCELLED":raise typer.Exit(130)
    except typer.Exit:raise
    except Exception:
        console.print("BATCH_COMMAND_ERROR")
        raise typer.Exit(1)


@app.command(name="copy-success-images")
def copy_success_images_command(run: Path = typer.Option(...), input: Optional[Path] = None) -> None:
    """Compress and copy READY images from a saved JSON run without OCR."""
    try:
        from ktp_extractor.exporters.review_images import copy_success_images
        source = input
        if source is None:
            source = Path(json.loads((run / 'summary.json').read_text())['input_path'])
        stats = copy_success_images(run, source)
        console.print_json(json.dumps({'directory': 'success-images', **stats}))
    except Exception:
        console.print('SUCCESS_IMAGE_COPY_ERROR')
        raise typer.Exit(1)


@app.command(name="copy-review-images")
def copy_review_images_command(run: Path = typer.Option(...), input: Optional[Path] = None) -> None:
    """Compress and copy NEEDS_REVIEW images from a saved JSON run without OCR."""
    try:
        from ktp_extractor.exporters.review_images import copy_review_images
        source = input
        if source is None:
            source = Path(json.loads((run / 'summary.json').read_text())['input_path'])
        stats = copy_review_images(run, source)
        console.print_json(json.dumps({'directory': 'review-images', **stats}))
    except Exception:
        console.print('REVIEW_IMAGE_COPY_ERROR')
        raise typer.Exit(1)


@app.command(name="copy-failure-images")
def copy_failure_images_command(run: Path = typer.Option(...), input: Optional[Path] = None) -> None:
    """Compress and copy failed/unsupported images from a saved JSON run without OCR."""
    try:
        from ktp_extractor.exporters.failure_images import compress_failure_images
        source = input
        if source is None:
            source = Path(json.loads((run / 'summary.json').read_text())['input_path'])
        stats = compress_failure_images(run, source)
        console.print_json(json.dumps({'directory': 'failure-images', **stats}))
    except Exception:
        console.print('FAILURE_IMAGE_COPY_ERROR')
        raise typer.Exit(1)


@app.command(name="export-excel")
def export_excel_command(run: Path = typer.Option(..., help="Folder hasil batch JSON yang sudah selesai.")) -> None:
    """Create Excel from saved results, including failed/cancelled files, without OCR."""
    try:
        from ktp_extractor.exporters.excel import export_run_excel
        summary = json.loads((run / 'batch_summary.json').read_text())
        paths, count = export_run_excel(run, partial=summary['status'] != 'COMPLETED',
            expected_records=summary['storage']['records_written'])
        console.print_json(json.dumps({'excel_files': {category: path.name for category, path in paths.items()},
                                       'records_written': count}))
    except FileExistsError:
        console.print('OUTPUT_EXISTS')
        raise typer.Exit(1)
    except Exception:
        console.print('EXCEL_EXPORT_ERROR')
        raise typer.Exit(1)


@app.command(name="benchmark-batch")
def benchmark_batch_command(input: Path = typer.Option(...), workers: str = "1,2,4,8",
                            limit: int = typer.Option(100,min=1,max=1000),
                            repeat: int = typer.Option(3,min=1,max=10),
                            output: Path = Path("output/benchmark/batch"),config: Optional[Path] = None) -> None:
    """Run worker configurations separately, with a per-worker warm-up."""
    try:
        from ktp_extractor.batch.benchmark import benchmark_workers
        from ktp_extractor.batch.configuration import BatchConfig
        result=benchmark_workers(input,output,tuple(int(x) for x in workers.split(',')),limit,repeat,
                                 BatchConfig.load(config),ExtractionConfig.load(config),ValidationRules.load(config))
        console.print_json(json.dumps({"comparison":result['comparison']}))
        if any(not row['all_runs_completed'] for row in result['comparison']):raise typer.Exit(1)
    except typer.Exit:raise
    except Exception:
        console.print("BATCH_BENCHMARK_ERROR")
        raise typer.Exit(1)


if __name__ == "__main__":
    os.umask(0o077)
    app()

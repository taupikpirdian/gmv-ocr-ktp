from pathlib import Path
from time import perf_counter
from rich.progress import track
from ktp_extractor.engines.base import create_engine
from ktp_extractor.models.ocr_result import OCRResult
from ktp_extractor.processors.image_processor import load_image, preprocess
from ktp_extractor.utils.logger import quiet_native, error_code
from .metrics import ResourceMonitor, summarize
from .evaluator import evaluate, aggregate, ACCURACY_METRICS


def run_scenario(name, config, paths, preprocessing, truth, repeats=3, warmup=1, factory=create_engine):
    engine = factory(name, config)
    scenario = name+"-"+config.profile
    rows, accuracy = [], []
    initialization_error = None
    start = perf_counter()
    try:
        with quiet_native():
            engine.initialize()
    except Exception as exc:
        initialization_error = error_code(exc)
    initialization_ms = (perf_counter()-start)*1000
    # Warmup tries the first readable image; excluded from all measured rows.
    if not initialization_error:
        for path in paths:
            try:
                image, orientation, _ = load_image(path)
                array, _ = preprocess(image, orientation, preprocessing)
                with quiet_native():
                    for _ in range(warmup):
                        engine.infer(array, "warmup")
                break
            except Exception:
                continue
    with ResourceMonitor() as monitor:
        for iteration in range(repeats):
            for index, path in track(list(enumerate(paths)), description=f"{scenario} {iteration+1}/{repeats}"):
                image_id = f"image_{index+1:04d}"
                row = {"scenario": scenario, "image_id": image_id, "repeat": iteration+1,
                       "load_ms": None, "preprocess_ms": None, "inference_ms": None}
                start = perf_counter()
                result = OCRResult(name, config.profile, image_id)
                try:
                    if initialization_error:
                        raise RuntimeError(initialization_error)
                    image, orientation, row["load_ms"] = load_image(path)
                    array, row["preprocess_ms"] = preprocess(image, orientation, preprocessing)
                    inference_start = perf_counter()
                    try:
                        with quiet_native():
                            result = engine.infer(array, image_id)
                    finally:
                        row["inference_ms"] = (perf_counter()-inference_start)*1000
                except Exception as exc:
                    result.error = initialization_error or error_code(exc)
                row.update(total_ms=(perf_counter()-start)*1000 if not initialization_error else None, success=result.success, error=result.error)
                rows.append(row)
                evaluated = {**dict.fromkeys(ACCURACY_METRICS), **evaluate(result, truth.get(path.name))}
                confidences = [line.confidence for line in result.lines if line.confidence is not None]
                if confidences:
                    evaluated["average_ocr_confidence"] = sum(confidences)/len(confidences)
                accuracy.append({"scenario": scenario, "image_id": image_id, "repeat": iteration+1, **evaluated})
    summary = {"scenario": scenario, **summarize(rows, initialization_ms, monitor.result()),
               "accuracy": aggregate(accuracy), "initialization_error": initialization_error,
               "engine_info": engine.get_engine_info(), "preprocessing": preprocessing.to_dict(),
               "repeats": repeats, "warmup": warmup, "workers": 1,
               "annotated_images": sum(p.name in truth for p in paths),
               "nik_name_coverage": sum(all(truth.get(p.name, {}).get("fields", {}).get(k) for k in ("nik", "nama")) for p in paths)/len(paths) if paths else 0}
    return summary, rows, accuracy


def _worker(connection, args):
    try:
        connection.send((True, run_scenario(*args)))
    except Exception as exc:
        connection.send((False, error_code(exc)))
    finally:
        connection.close()


def isolated_scenario(*args) -> tuple[dict, list[dict], list[dict]]:
    """Each profile gets a clean process so retained native allocators cannot bias RSS."""
    import multiprocessing
    context = multiprocessing.get_context("spawn")
    parent, child = context.Pipe(duplex=False)
    process = context.Process(target=_worker, args=(child, args))
    process.start()
    child.close()
    try:
        ok, result = parent.recv()
    except EOFError:
        ok, result = False, "scenario_process_failed"
    finally:
        parent.close()
        process.join()
    if not ok:
        name, config, paths, preprocessing, truth, repeats, warmup = args
        summary = {"scenario": name+"-"+config.profile, **summarize([], None, {}),
                   "total_images": len(paths), "skipped_images": len(paths)*repeats,
                   "accuracy": aggregate([]), "initialization_error": result, "engine_info": {},
                   "preprocessing": preprocessing.to_dict(), "repeats": repeats,
                   "warmup": warmup, "workers": 1, "nik_name_coverage": 0}
        return summary, [], []
    return result

import contextlib
import os

@contextlib.contextmanager
def quiet_native():
    """Suppress third-party output (including native file descriptors) that may expose paths/text."""
    with open(os.devnull, "w") as sink:
        saved = [os.dup(1), os.dup(2)]
        try:
            os.dup2(sink.fileno(), 1)
            os.dup2(sink.fileno(), 2)
            with contextlib.redirect_stdout(sink), contextlib.redirect_stderr(sink):
                yield
        finally:
            os.dup2(saved[0], 1)
            os.dup2(saved[1], 2)
            for fd in saved:
                os.close(fd)


def error_code(exc):
    if isinstance(exc, MemoryError):
        return "memory_error"
    from ktp_extractor.processors.image_processor import ImageInputError
    if isinstance(exc, ImageInputError):
        return str(exc) if str(exc) in {"image_not_found","unsupported_image_format","corrupt_image","temporary_image_read_error"} else "image_read_error"
    if isinstance(exc, TimeoutError):
        return "temporary_ocr_error"
    if isinstance(exc, ImportError):
        return "dependency_unavailable_or_incompatible"
    allowed = {"models_unavailable_run_download_models", "apple_vision_unavailable",
               "recognition_languages_unavailable", "recognition_language_unsupported",
               "vision_recognition_failed"}
    return str(exc) if str(exc) in allowed else "ocr_operation_failed"

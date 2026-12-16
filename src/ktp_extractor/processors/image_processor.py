from dataclasses import dataclass, asdict
from pathlib import Path
from time import perf_counter
import cv2
import errno
import numpy as np
from PIL import Image, ImageOps, ImageEnhance, UnidentifiedImageError
from .geometry_normalizer import normalize_document_geometry

class ImageInputError(ValueError):
    pass

@dataclass(frozen=True)
class PreprocessConfig:
    resize: int | None = None
    grayscale: bool = False
    contrast: float = 1.0
    orientation: bool = True
    denoise: bool = False
    sharpen: bool = False
    deskew: bool = True
    perspective: bool = False

    def to_dict(self) -> dict:
        return asdict(self)


def load_image(path: Path) -> tuple[Image.Image, int, float]:
    start = perf_counter()
    if not path.is_file():
        raise ImageInputError("image_not_found")
    if path.suffix.lower() not in {".jpg", ".jpeg", ".png"}:
        raise ImageInputError("unsupported_image_format")
    try:
        with Image.open(path) as source:
            if source.format not in {"JPEG", "PNG"}:
                raise ImageInputError("unsupported_image_format")
            source.load()
            image = source.copy()
            orientation = source.getexif().get(274, 1)
    except (UnidentifiedImageError, Image.DecompressionBombError) as exc:
        raise ImageInputError("corrupt_image") from exc
    except OSError as exc:
        if exc.errno in {errno.EAGAIN,errno.EINTR,errno.EBUSY,errno.EMFILE,errno.ENFILE,errno.ETIMEDOUT}:
            raise ImageInputError("temporary_image_read_error") from exc
        if exc.errno == errno.ENOENT:
            raise ImageInputError("image_not_found") from exc
        raise ImageInputError("corrupt_image") from exc
    return image, orientation, (perf_counter()-start)*1000


def preprocess(image: Image.Image, orientation: int, config: PreprocessConfig) -> tuple[np.ndarray, float]:
    start = perf_counter()
    # Metadata orientation defines the displayed original, consistently for both engines.
    if config.orientation:
        image = ImageOps.exif_transpose(image)
    image = image.convert("RGB")
    if config.deskew or config.perspective:
        normalized,_ = normalize_document_geometry(np.asarray(image).copy(),deskew=config.deskew,perspective=config.perspective)
        image = Image.fromarray(normalized)
    if config.resize:
        image.thumbnail((config.resize, config.resize))
    if config.grayscale:
        image = image.convert("L").convert("RGB")
    if config.contrast != 1:
        image = ImageEnhance.Contrast(image).enhance(config.contrast)
    array = np.asarray(image).copy()
    if config.denoise:
        array = cv2.fastNlMeansDenoisingColored(array, None, 5, 5, 7, 21)
    if config.sharpen:
        array = cv2.addWeighted(array, 1.5, cv2.GaussianBlur(array, (0, 0), 1), -.5, 0)
    return array, (perf_counter()-start)*1000

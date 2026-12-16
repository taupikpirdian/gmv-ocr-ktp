"""Small local result copies. Preserve sources, filenames and relative directories."""
import csv
from io import BytesIO, StringIO
import os
from pathlib import Path
from uuid import uuid4

from PIL import Image, ImageOps, UnidentifiedImageError


def grouped_image_path(relative: Path, copied_count: int) -> Path:
    return Path(f'batch-{copied_count // 20 + 1:03d}') / relative


def publish(path: Path, data: bytes, replace_original: bytes | None = None) -> None:
    if path.is_symlink():
        raise ValueError('INVALID_REVIEW_IMAGE_PATH')
    replacing = path.exists()
    if replacing:
        existing = path.read_bytes()
        if existing == data:
            return
        if replace_original is None or existing != replace_original:
            raise FileExistsError('REVIEW_IMAGE_EXISTS')
    temporary = path.with_name('.' + path.name + '.' + uuid4().hex + '.tmp')
    try:
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, 'wb') as stream:
            stream.write(data);stream.flush();os.fsync(stream.fileno())
        if replacing:
            if path.is_symlink() or path.read_bytes() != replace_original:
                raise FileExistsError('REVIEW_IMAGE_EXISTS')
            os.replace(temporary, path)
        else:
            os.link(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def compress_image(original: bytes, suffix: str) -> tuple[bytes, str]:
    try:
        with Image.open(BytesIO(original)) as source:
            image = ImageOps.exif_transpose(source)
            try:
                image.thumbnail((1600, 1600), Image.Resampling.LANCZOS)
                output = BytesIO()
                if suffix.lower() in {'.jpg', '.jpeg'}:
                    converted = image.convert('RGB')
                    try:
                        converted.save(output, format='JPEG', quality=75, optimize=True, progressive=True)
                    finally:
                        converted.close()
                else:
                    image.save(output, format='PNG', optimize=True, compress_level=9)
                compressed = output.getvalue()
            finally:
                image.close()
        if len(compressed) < len(original):
            return compressed, 'COMPRESSED'
        return original, 'ALREADY_SMALL'
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        # Preserve the review item even when decoding fails; record this explicitly.
        return original, 'UNREADABLE'


def _copy_result_images(directory: Path, input_path: Path, ready: bool) -> dict:
    root = input_path.resolve(strict=True)
    category = 'success' if ready else 'review'
    destination = directory / (category + '-images')
    if destination.is_symlink():
        raise ValueError('INVALID_REVIEW_IMAGE_PATH')
    destination.mkdir(mode=0o700, exist_ok=True);destination.chmod(0o700)
    report_path = directory / (category + '_images.csv')
    if report_path.is_symlink():
        raise ValueError('INVALID_REVIEW_IMAGE_PATH')
    previous_report = report_path.read_bytes() if report_path.exists() else None
    report = StringIO(newline='')
    writer = csv.writer(report)
    writer.writerow(['relative_path', category + '_image', 'compression_status', 'original_bytes', 'stored_bytes'])
    stats = dict(images_copied=0, compressed=0, already_small=0, unreadable=0, original_bytes=0, stored_bytes=0)
    with (directory / 'manifest.csv').open(encoding='utf-8', newline='') as manifest:
        for row in csv.DictReader(manifest):
            if row['output_file'] not in {'results.json', 'results.partial.json'}:
                continue
            needs_review = row['validation_status'] == 'NEEDS_REVIEW' or row['requires_review'].lower() == 'true'
            if ready and (row['validation_status'] != 'READY' or needs_review):
                continue
            if not ready and not needs_review:
                continue
            relative = Path(row['relative_path'])
            if relative.is_absolute() or '..' in relative.parts or not relative.name:
                raise ValueError('INVALID_REVIEW_IMAGE_PATH')
            source = root / relative
            if source.is_symlink() or not source.resolve(strict=True).is_relative_to(root) or not source.is_file():
                raise ValueError('INVALID_REVIEW_IMAGE_PATH')
            copied_relative = relative if ready else grouped_image_path(relative, stats['images_copied'])
            parent = destination
            for component in copied_relative.parts[:-1]:
                parent = parent / component
                if parent.is_symlink():
                    raise ValueError('INVALID_REVIEW_IMAGE_PATH')
                parent.mkdir(mode=0o700, exist_ok=True);parent.chmod(0o700)
            original = source.read_bytes()
            data, status = compress_image(original, relative.suffix)
            target = destination / copied_relative
            if target.exists() and source.samefile(target):
                raise ValueError('IMAGE_COPY_IS_SOURCE')
            publish(target, data);target.chmod(0o600)
            writer.writerow([relative.as_posix(), target.relative_to(directory).as_posix(), status, len(original), len(data)])
            stats['images_copied'] += 1;stats[status.lower()] += 1
            stats['original_bytes'] += len(original);stats['stored_bytes'] += len(data)
    publish(report_path, report.getvalue().encode('utf-8'), replace_original=previous_report)
    stats['bytes_saved'] = stats['original_bytes'] - stats['stored_bytes']
    return stats


def copy_review_images(directory: Path, input_path: Path) -> dict:
    return _copy_result_images(directory, input_path, ready=False)


def copy_success_images(directory: Path, input_path: Path) -> dict:
    return _copy_result_images(directory, input_path, ready=True)

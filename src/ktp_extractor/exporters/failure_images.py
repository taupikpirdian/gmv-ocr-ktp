"""Compress failed/unsupported copies, including existing copies of the originals."""
import csv
from io import StringIO
from pathlib import Path

from .review_images import compress_image, grouped_image_path, publish


def compress_failure_images(directory: Path, input_path: Path) -> dict:
    root = input_path.resolve(strict=True)
    destination = directory / 'failure-images'
    if destination.is_symlink():
        raise ValueError('INVALID_FAILURE_IMAGE_PATH')
    destination.mkdir(mode=0o700, exist_ok=True);destination.chmod(0o700)
    report_path = directory / 'failure_images.csv'
    if report_path.is_symlink():
        raise ValueError('INVALID_FAILURE_IMAGE_PATH')
    previous_report = report_path.read_bytes() if report_path.exists() else None
    report = StringIO(newline='')
    writer = csv.writer(report)
    writer.writerow(['relative_path', 'failure_image', 'compression_status', 'original_bytes', 'stored_bytes'])
    stats = dict(images_copied=0, compressed=0, already_small=0, unreadable=0, original_bytes=0, stored_bytes=0)
    with (directory / 'manifest.csv').open(encoding='utf-8', newline='') as stream:
        for row in csv.DictReader(stream):
            if row['output_file'] not in {'failed.json', 'failed.partial.json'}:
                continue
            relative = Path(row['relative_path'])
            if relative.is_absolute() or '..' in relative.parts or not relative.name:
                raise ValueError('INVALID_FAILURE_IMAGE_PATH')
            source = root / relative
            if source.is_symlink() or not source.resolve(strict=True).is_relative_to(root) or not source.is_file():
                raise ValueError('INVALID_FAILURE_IMAGE_PATH')
            copied_relative = grouped_image_path(relative, stats['images_copied'])
            parent = destination
            for component in copied_relative.parts[:-1]:
                parent = parent / component
                if parent.is_symlink():
                    raise ValueError('INVALID_FAILURE_IMAGE_PATH')
                parent.mkdir(mode=0o700, exist_ok=True);parent.chmod(0o700)
            original = source.read_bytes()
            data, status = compress_image(original, relative.suffix)
            target = destination / copied_relative
            if target.exists() and source.samefile(target):
                raise ValueError('FAILURE_COPY_IS_SOURCE')
            # Older runs contain exact original copies; only those may be replaced.
            publish(target, data, replace_original=original);target.chmod(0o600)
            writer.writerow([relative.as_posix(), target.relative_to(directory).as_posix(), status, len(original), len(data)])
            stats['images_copied'] += 1;stats[status.lower()] += 1
            stats['original_bytes'] += len(original);stats['stored_bytes'] += len(data)
    publish(report_path, report.getvalue().encode('utf-8'), replace_original=previous_report)
    stats['bytes_saved'] = stats['original_bytes'] - stats['stored_bytes']
    return stats


def copy_failure_images(directory: Path, input_path: Path) -> int:
    return compress_failure_images(directory, input_path)['images_copied']

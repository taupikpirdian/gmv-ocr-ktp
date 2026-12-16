import csv
from pathlib import Path

import pytest

from ktp_extractor.exporters.failure_images import compress_failure_images
from ktp_extractor.exporters.review_images import copy_review_images


@pytest.mark.parametrize('category,copier', [
    ('failure', compress_failure_images), ('review', copy_review_images),
])
@pytest.mark.parametrize('count,group_sizes', [(20, [20]), (21, [20, 1]), (41, [20, 20, 1])])
def test_copies_are_grouped_by_twenty_selected_images(tmp_path, category, copier, count, group_sizes):
    root = tmp_path / 'input';root.mkdir()
    run = tmp_path / 'run';run.mkdir()
    with (run / 'manifest.csv').open('w', newline='') as stream:
        writer = csv.writer(stream)
        writer.writerow(['relative_path', 'output_file', 'validation_status', 'requires_review'])
        for index in range(count):
            relative = Path(f'customer-{index:03d}/same.jpg')
            source = root / relative;source.parent.mkdir()
            source.write_bytes(f'fictional image {index}'.encode())
            writer.writerow([relative.as_posix(),
                'failed.json' if category == 'failure' else 'results.json',
                'FAILED' if category == 'failure' else 'NEEDS_REVIEW', True])
            # Unselected records must not consume a place in a group.
            writer.writerow([f'ready-{index}.jpg', 'results.json', 'READY', False])
    stats = copier(run, root)
    assert stats['images_copied'] == count
    destination = run / f'{category}-images'
    groups = sorted(destination.iterdir())
    assert [group.name for group in groups] == [f'batch-{index:03d}' for index in range(1, len(group_sizes)+1)]
    assert [len(list(group.rglob('*.jpg'))) for group in groups] == group_sizes
    with (run / f'{category}_images.csv').open(newline='') as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == count
    for index, row in enumerate(rows):
        relative = Path(row['relative_path'])
        target = run / row[f'{category}_image']
        assert target == destination / f'batch-{index // 20 + 1:03d}' / relative
        assert target.read_bytes() == (root / relative).read_bytes()
    assert copier(run, root) == stats


@pytest.mark.parametrize('category,copier', [
    ('failure', compress_failure_images), ('review', copy_review_images),
])
def test_saved_run_report_is_updated_for_grouped_copies(tmp_path, category, copier):
    root = tmp_path / 'input';root.mkdir()
    run = tmp_path / 'run';run.mkdir()
    (root / 'sample.jpg').write_bytes(b'fictional image')
    with (run / 'manifest.csv').open('w', newline='') as stream:
        writer = csv.writer(stream)
        writer.writerow(['relative_path', 'output_file', 'validation_status', 'requires_review'])
        writer.writerow(['sample.jpg', 'failed.json' if category == 'failure' else 'results.json',
                         'FAILED' if category == 'failure' else 'NEEDS_REVIEW', True])
    report = run / f'{category}_images.csv'
    report.write_text(f'relative_path,{category}_image,compression_status,original_bytes,stored_bytes\n'
                      f'sample.jpg,{category}-images/sample.jpg,UNREADABLE,15,15\n')
    assert copier(run, root)['images_copied'] == 1
    with report.open(newline='') as stream:
        rows = list(csv.DictReader(stream))
    assert rows[0][f'{category}_image'] == f'{category}-images/batch-001/sample.jpg'
    assert (run / rows[0][f'{category}_image']).read_bytes() == b'fictional image'

import pathlib

import pytest

try:
    from discogsxml2db import exporter
except ImportError:
    import sys

    sys.path.insert(1, str(pathlib.Path(__file__).absolute().parent.parent))
    from discogsxml2db import exporter

FIXTURE = pathlib.Path(__file__).absolute().parent / "fixtures" / "discogs_20260201_labels.xml"


class RecordingTqdm(exporter.tqdm):
    """tqdm that remembers where the bar stood when it was closed."""

    bars = []  # noqa: RUF012  - we're okay changing this class variable

    def close(self):
        if not getattr(self, "_recorded", False):  # tqdm can call close() more than once
            self._recorded = True
            RecordingTqdm.bars.append((self.n, self.total))
        super().close()


@pytest.mark.parametrize(
    ("max_hint", "limit"),
    [
        (2_400_000, None),  # the rough count for labels, far more than the file holds
        (10, None),  # an estimate that is too low
        (5, 5),  # --limit, which also sets the hint
    ],
)
def test_progress_bar_ends_at_total(monkeypatch, tmp_path, max_hint, limit):
    monkeypatch.setattr(exporter, "tqdm", RecordingTqdm)
    RecordingTqdm.bars.clear()

    label_exporter = exporter.LabelExporter(str(FIXTURE), str(tmp_path), limit=limit, max_hint=max_hint, dry_run=True)
    count = label_exporter.export()

    assert count == (limit or 147)  # the fixture has 147 labels
    assert RecordingTqdm.bars == [(count, count)]

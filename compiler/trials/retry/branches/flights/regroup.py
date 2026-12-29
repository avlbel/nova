"""Re-estimate measurements for a subset after checking the complete frozen run."""
from unittest.mock import patch

import measure


def regroup(folder, *, only):
    # The randomized order was determined with all participants present.
    # Filtering must preserve that order, including for the unchanged C controls.
    _, _, checks = measure.cells(folder)
    assert checks["builds"] and checks["rss"]
    keys = [(r["cc"],r["name"]) for r in measure.table(folder/f"builds-{measure.SEEDS[0]}.csv")]
    assert only and set(only) <= {n for cc,n in keys} - set(measure.MANUAL)
    kept = set(only).union(measure.MANUAL)
    table, schedule = measure.table, measure.schedule

    def rows(path):
        return [r for r in table(path) if r["name"] in kept]

    def original(builds, seed):
        assert list(builds) == [k for k in keys if k[1] in kept]
        return (entry for entry in schedule(keys,seed) if entry[5] in kept)

    with patch.multiple(measure, table=rows, schedule=original):
        return measure.cells(folder)

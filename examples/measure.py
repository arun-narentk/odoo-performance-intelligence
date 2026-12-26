"""Time and memory to load and group profiles. Usage: python examples/measure.py [queries]"""

import json
import resource
import statistics
import sys
import tempfile
import time
from pathlib import Path

from opit.aggregate import aggregate
from opit.ingestion import load_profile

LIMIT = 1024 * 1024 * 1024


def generated(folder: Path, count: int) -> list[Path]:
    """One large file made by repeating the queries of the test fixture."""
    fixture = Path(__file__).parents[1] / "tests/fixtures/odoo20_search_in_loop_10.json"
    document = json.loads(fixture.read_text())
    sample = document["collectors"]["sql"]
    document["collectors"]["sql"] = [sample[i % len(sample)] for i in range(count)]
    path = folder / "large.json"
    path.write_text(json.dumps(document, indent=4))
    return [path]


if __name__ == "__main__":
    count = int(sys.argv[1]) if len(sys.argv) > 1 else 0
    with tempfile.TemporaryDirectory() as folder:
        samples = Path(__file__).parents[1] / "proof/samples"
        paths = generated(Path(folder), count) if count else sorted(samples.glob("*.json"))
        loading, grouping = [], []
        for _ in range(10):
            start = time.perf_counter()
            runs = [load_profile(path, LIMIT) for path in paths]
            middle = time.perf_counter()
            aggregate(runs)
            loading.append(middle - start)
            grouping.append(time.perf_counter() - middle)
        size = sum(path.stat().st_size for path in paths) / 1e6
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    peak /= 1e6 if sys.platform == "darwin" else 1e3
    print(
        f"files={len(paths)} queries={sum(len(r.queries) for r in runs)} input_mb={size:.1f} "
        f"load_s={statistics.median(loading):.3f} group_s={statistics.median(grouping):.3f} "
        f"peak_rss_mb={peak:.0f}"
    )

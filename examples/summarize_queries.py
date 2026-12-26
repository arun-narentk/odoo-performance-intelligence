"""Print a query summary for profiler files.

Usage: python examples/summarize_queries.py run1.json run2.json
"""

import sys
from pathlib import Path

from opit.config import Config
from opit.ingestion import load_profile, size_from_name
from opit.summary import summarize, to_json

if __name__ == "__main__":
    config = Config()
    runs = [
        load_profile(
            Path(name), config.max_input_bytes, size_from_name(Path(name)), salt=b"example"
        )
        for name in sys.argv[1:]
    ]
    print(to_json(summarize(runs, config.min_repeats)))

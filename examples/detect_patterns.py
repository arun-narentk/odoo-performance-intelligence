"""Print findings for profiler files named <operation>_<size>_<run>.json.

Usage: python examples/detect_patterns.py FILE...
"""

import json
import sys
from pathlib import Path

from opit.config import Config
from opit.detect import detect
from opit.ingestion import load_profile, size_from_name
from opit.serialization import dumps

if __name__ == "__main__":
    config = Config()
    runs = [
        load_profile(
            Path(name), config.max_input_bytes, size_from_name(Path(name)), salt=b"example"
        )
        for name in sys.argv[1:]
    ]
    print(json.dumps([json.loads(dumps(f))["data"] for f in detect(runs, config)], indent=2))

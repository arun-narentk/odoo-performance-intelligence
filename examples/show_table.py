"""One line per finding. Usage: python examples/show_table.py findings.json"""

import json
import sys
from pathlib import Path

if __name__ == "__main__":
    for item in json.loads(Path(sys.argv[1]).read_text()):
        counts = "/".join(map(str, item["evidence"]["counts"]))
        place = item["location"]["function"] if item["location"] else "-"
        print(
            f"{item['verdict']:22} conf={item['confidence']:6} sev={item['severity']:6} "
            f"{item['description'].split(':')[0]:20} {place:20} {counts:12} "
            f"{item['fingerprint'][:45]}"
        )

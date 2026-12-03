"""Fetch pinned sources and build the transfer table.

python scripts/ingest.py            # uses caches, downloads only what is missing
python scripts/ingest.py --offline  # never touches the network after caching
"""

from __future__ import annotations

import argparse

from transfer_value import pipeline

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--offline", action="store_true", help="use cached inputs only")
    pipeline.run(offline=parser.parse_args().offline)

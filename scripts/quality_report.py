"""Fetch the Wyscout audit files if needed and write reports/data_quality.md.

The comparison with official figures needs a private input and stays local.
"""

import pandas as pd

from transfer_value import config, quality
from transfer_value.http import Manifest
from transfer_value.sources import wyscout

if __name__ == "__main__":
    manifest = Manifest(config.MANIFEST)
    wyscout.fetch(config.load_sources(), manifest)
    manifest.save()
    config.REPORTS.mkdir(exist_ok=True)
    path = config.REPORTS / "data_quality.md"
    path.write_text(quality.build(), encoding="utf-8", newline="\n")
    print(f"wrote {path}")
    private = quality.crosscheck_report(pd.read_csv(config.PROCESSED / "transfers.csv"))
    if private:
        folder = config.PROCESSED / "private"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "official_crosscheck.md").write_text(private, encoding="utf-8", newline="\n")
        print(f"wrote the private cross-check under {folder}")

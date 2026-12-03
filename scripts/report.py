"""Write reports/final_evaluation.md from the saved holdout results.

python scripts/report.py
"""

from __future__ import annotations

from transfer_value import report

if __name__ == "__main__":
    report.run()
    print(f"wrote {report.OUTPUT.name}")

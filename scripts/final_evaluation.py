"""Score the locked holdout once (evaluation protocol, section 8).

python scripts/final_evaluation.py --run-holdout

Refuses to run twice, with uncommitted code or configuration, or when the data
differ from the frozen fingerprints.
"""

from __future__ import annotations

import argparse

from transfer_value import final

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--run-holdout", action="store_true", help="required: this runs once")
    if not parser.parse_args().run_holdout:
        parser.error("pass --run-holdout to confirm the single locked evaluation")
    summary = final.run()
    print(f"holdout rows: {summary['counts']['holdout']}; wrote {final.RESULT}")

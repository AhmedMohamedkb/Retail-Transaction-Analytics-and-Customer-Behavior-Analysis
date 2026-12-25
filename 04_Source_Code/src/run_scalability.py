"""Run the scalability experiment (see src/evaluation/scalability.py).

Usage (from 04_Source_Code; normally run by 02_Notebooks/2_HM_Scalability_Kaggle.ipynb on Kaggle):
    python -m src.run_scalability                       # 25/50/100 % of customers x 1/2/4 workers + pandas baseline
    python -m src.run_scalability --fractions 5 10      # a quick local check on small fractions
"""

import argparse
import json
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
# Add the code folder to the places where Python looks for modules
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.evaluation.scalability import FRACTIONS, WORKERS, run_scalability_experiment, run_single  # noqa: E402
from src.utils.config import load_config  # noqa: E402


def main() -> None:
    """Run the whole experiment, or (internal option --single) one configuration."""
    # Read the options that the user typed
    parser = argparse.ArgumentParser(description="Scalability experiment: data size x number of Spark workers")
    # The data sizes to test
    parser.add_argument("--fractions", type=int, nargs="+", default=list(FRACTIONS))
    # The worker counts to test
    parser.add_argument("--workers", type=int, nargs="+", default=list(WORKERS))
    parser.add_argument("--no-pandas", action="store_true", help="skip the single-machine pandas baseline")
    parser.add_argument("--single", nargs=4, metavar=("ENGINE", "PCT", "WORKERS", "DATA_DIR"),
                        help=argparse.SUPPRESS)   # internal: one configuration in a fresh process
    args = parser.parse_args()

    # Run only one test if that is what was asked
    if args.single:
        engine, pct, workers, data_dir = args.single
        print("RESULT " + json.dumps(run_single(engine, int(pct), int(workers), data_dir)), flush=True)
        return

    # Otherwise run the whole experiment
    report = run_scalability_experiment(load_config(), fractions=args.fractions, workers=args.workers,
                                        include_pandas=not args.no_pandas,
                                        log=lambda m: print(m, flush=True))
    # Tell the user how many tests were done
    print(f"Done: {len(report['results'])} configurations.")


# Start here when the file is run
if __name__ == "__main__":
    main()

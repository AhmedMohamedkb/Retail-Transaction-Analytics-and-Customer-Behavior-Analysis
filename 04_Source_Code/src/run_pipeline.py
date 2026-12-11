"""Run the whole project pipeline from the command line.

Usage (from the 04_Source_Code folder; normally run by 02_Notebooks/1_Instacart_Full_Pipeline_Kaggle.ipynb on Kaggle):
    python -m src.run_pipeline --mode full      # main results: all customers
    python -m src.run_pipeline --mode sample    # quick check: 10% of customers

Modes are defined in config/settings.yaml.
"""

import argparse
import json
import sys
from pathlib import Path

# make "import src..." work when this file is run directly
ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.data_engineering.sources import discover_dataset_files
from src.pipeline import run_full_analytics_pipeline
from src.utils.config import get_active_mode_config, load_config
from src.utils.spark_session import get_spark_session


def main() -> None:
    """Read the --mode option, check the input files, start Spark and run the pipeline."""
    cfg = load_config()
    # command-line option --mode (full / sample)
    parser = argparse.ArgumentParser(description="Run the Instacart retail Big Data pipeline")
    parser.add_argument("--mode", type=str, default=None, choices=list(cfg["execution"]["modes"].keys()),
                        help="Which mode to run (defaults to active_mode in config/settings.yaml)")
    args = parser.parse_args()
    mode_cfg = get_active_mode_config(cfg, args.mode)

    # stop early with a clear message if the data is missing or incomplete
    files = discover_dataset_files(cfg)
    if not files:
        raise FileNotFoundError(
            "Instacart files not found. On Kaggle, add the dataset 'psparks/instacart-market-basket-analysis' "
            "as notebook input (or put the six CSV files in <project>/01_Dataset/raw)."
        )
    prior = next(f for f in files["order_products"] if "prior" in f["filename"])
    if prior["size_mb"] < 300:
        # The full order_products__prior.csv is about 550 MB; a small file means a partial copy was found by mistake.
        raise RuntimeError(f"{prior['path']} is too small to be the full order_products__prior.csv file.")

    spark = get_spark_session(cfg=cfg)
    # first log line: mode, Spark version and the size of every input file
    print(f"Mode: {mode_cfg['mode_name']} | Spark {spark.version} | "
          + ", ".join(f"{f['filename']} ({f['size_mb']:.0f} MB)" for fs in files.values() for f in fs))
    results = run_full_analytics_pipeline(spark=spark, cfg=cfg, mode_override=mode_cfg["mode_name"])
    print("Pipeline finished.")
    print(json.dumps(results["manifest"], indent=2, default=str))   # the run summary at the end of the log


if __name__ == "__main__":
    main()

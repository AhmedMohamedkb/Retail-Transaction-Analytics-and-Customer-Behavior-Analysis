"""Run the whole project pipeline from the command line.

Usage (from the 04_Source_Code folder; normally run by 02_Notebooks/1_HM_Full_Pipeline_Kaggle.ipynb on Kaggle):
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
# Add the code folder to the places where Python looks for modules
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.data_preparation.read_raw_data import discover_dataset_files
from src.pipeline import run_full_analytics_pipeline
from src.utils.config import get_active_mode_config, load_config
from src.spark_session import get_spark_session


def main() -> None:
    """Read the --mode option, check the input files, start Spark and run the pipeline."""
    # Read the settings file
    cfg = load_config()
    # command-line option --mode (full / sample)
    parser = argparse.ArgumentParser(description="Run the H&M retail Big Data pipeline")
    parser.add_argument("--mode", type=str, default=None, choices=list(cfg["execution"]["modes"].keys()),
                        help="Which mode to run (defaults to active_mode in config/settings.yaml)")
    # Read what the user typed in the command
    args = parser.parse_args()
    # Settings of the chosen mode (full or sample)
    mode_cfg = get_active_mode_config(cfg, args.mode)

    # stop early with a clear message if the data is missing or incomplete
    files = discover_dataset_files(cfg)
    # Stop if the data was not found
    if not files:
        raise FileNotFoundError(
            "H&M files not found. On Kaggle, add the competition data 'h-and-m-personalized-fashion-"
            "recommendations' as notebook input (or put the three CSV files in <project>/01_Dataset/raw)."
        )
    if files["transactions"]["size_mb"] < 3000:
        # The full transactions_train.csv is about 3.3 GB; a small file means a partial copy was found by mistake.
        raise RuntimeError(f"{files['transactions']['path']} is too small to be the full transactions file.")
    # Warn the user if there are no photos
    if not files["images"]["path"]:
        print("Warning: no images folder found next to the CSV files; the photo checks will be skipped.")

    # Start Spark
    spark = get_spark_session(cfg=cfg)
    # first log line: mode, Spark version and the size of every input file
    print(f"Mode: {mode_cfg['mode_name']} | Spark {spark.version} | "
          + ", ".join(f"{files[k]['filename']} ({files[k]['size_mb']:.0f} MB)"
                      for k in ("transactions", "articles", "customers"))
          + f" | images: {files['images']['path']}")
    # Run all the steps of the project
    results = run_full_analytics_pipeline(spark=spark, cfg=cfg, mode_override=mode_cfg["mode_name"])
    # Tell the user that everything is done
    print("Pipeline finished.")
    print(json.dumps(results["manifest"], indent=2, default=str))   # the run summary at the end of the log


# Start here when the file is run
if __name__ == "__main__":
    main()

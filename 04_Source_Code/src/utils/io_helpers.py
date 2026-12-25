"""Save results: small Gold tables (CSV + Parquet) and JSON metric files for the website and the report."""

from pathlib import Path
from typing import Any, Dict, List, Union
import json
import os
import pandas as pd

from src.utils.config import resolve_path
from src.utils.table_io import write_table


def ensure_dir(path: Union[str, Path]) -> Path:
    """Create the folder if it does not exist and return it."""
    # Turn a project path into a full path
    p = resolve_path(str(path))
    # Make the folder if it is missing
    p.mkdir(parents=True, exist_ok=True)
    return p


def save_json_metrics(data: Union[Dict[str, Any], List[Any]], filename: str, subdir: str = "03_Results/metrics") -> Path:
    """Save a dictionary or list of metrics as formatted JSON."""
    # Write the JSON into 03_Results/metrics
    out_dir = ensure_dir(subdir)
    # Full path of the file
    out_path = out_dir / filename
    # Write the file
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, default=str)             # default=str: dates etc. are written as text
    return out_path


def load_json_metrics(filename: str, subdir: str = "03_Results/metrics") -> Any:
    """Load a JSON metrics file if it exists, otherwise return None."""
    # Path of the JSON file
    target = resolve_path(subdir) / filename
    # There is no such file
    if not target.exists():
        return None
    # Read the file
    with open(target, "r", encoding="utf-8") as f:
        return json.load(f)


def export_gold_dataframe(
    spark_df,
    table_name: str,
    gold_dir: str = "01_Dataset/lakehouse/gold",
    tables_dir: str = "03_Results/tables",
    save_parquet_gold: bool = True,
    max_export_rows: int = 10000,
    write_csv: bool = True,
) -> pd.DataFrame:
    """Store a Spark table in the Gold layer (Delta/Parquet) and save a small copy (CSV + Parquet) to
    03_Results/tables for the website. At most max_export_rows rows are copied, so a huge table is never
    collected to the driver."""
    # Save the big table too, if needed
    if save_parquet_gold and os.environ.get("RESULTS_ONLY") != "1":
        gold_path = ensure_dir(gold_dir) / table_name
        write_table(spark_df, gold_path)                      # full table in the Lakehouse

    # Small copy for the website
    out_tables_dir = ensure_dir(tables_dir)
    limited_df = spark_df.limit(max_export_rows)              # safety cap on the number of rows
    rows = limited_df.collect()
    # Spark rows -> pandas table
    columns = spark_df.columns
    # Turn the rows into a pandas table
    pdf = pd.DataFrame([r.asDict(recursive=True) for r in rows], columns=columns)

    # Convert list/set columns to comma-separated strings for clean CSV/Parquet compatibility
    for col_name in pdf.columns:
        # Turn lists into text
        if pdf[col_name].apply(lambda x: isinstance(x, (list, tuple, set))).any():
            pdf[col_name] = pdf[col_name].apply(
                lambda x: ", ".join(str(i) for i in x) if isinstance(x, (list, tuple, set)) else x
            )

    # Save as CSV and Parquet
    csv_path = out_tables_dir / f"{table_name}.csv"
    # Save the table as Parquet
    pq_path = out_tables_dir / f"{table_name}.parquet"
    # Save it as CSV too, if asked
    if write_csv:
        pdf.to_csv(csv_path, index=False)                     # easy to open in Excel
    pdf.to_parquet(pq_path, index=False)                      # fast to load in the website
    return pdf

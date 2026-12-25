"""Record where and how a run happened (for the report's reproducibility checklist)."""

import os
import platform
import sys
from typing import Any, Dict


def describe_environment(spark, cfg: Dict[str, Any]) -> Dict[str, Any]:
    """Versions, CPU cores, memory and Spark settings of this run."""
    # The settings Spark was started with
    conf = spark.sparkContext.getConf()
    # Total memory of the machine (psutil may be missing)
    try:
        import psutil
        # Memory of the machine in GB
        ram_gb = round(psutil.virtual_memory().total / 1e9, 1)
    except ImportError:
        ram_gb = None
    # Installed Delta Lake version
    try:
        from importlib.metadata import version
        # Version of Delta Lake
        delta_version = version("delta-spark")
    except Exception:
        delta_version = None
    # Everything the report's reproducibility checklist asks for
    return {
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "cpu_cores": os.cpu_count(),
        "ram_gb": ram_gb,
        "spark_version": spark.version,
        "delta_lake_version": delta_version,
        "spark_master": conf.get("spark.master"),
        "default_parallelism": spark.sparkContext.defaultParallelism,
        "driver_memory": conf.get("spark.driver.memory", None),
        "shuffle_partitions": spark.conf.get("spark.sql.shuffle.partitions"),
        "adaptive_query_execution": spark.conf.get("spark.sql.adaptive.enabled"),
        "event_log_dir": conf.get("spark.eventLog.dir", None),
        "random_seed": cfg.get("project", {}).get("random_seed"),
        "workers_note": "Spark local mode: one machine, the number of worker threads = CPU cores used",
    }

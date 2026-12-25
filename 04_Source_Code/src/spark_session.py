"""SparkSession factory with automatic portable Java detection and Lakehouse settings."""

from typing import Any, Dict, Optional
import os
import sys
from pathlib import Path

from src.utils.config import load_config


def _ensure_java_home() -> None:
    """Ensure JAVA_HOME points to a valid JDK 17/21 installation, falling back to ~/.jdk or install-jdk."""
    # If Java is already set, there is nothing to do
    if os.environ.get("JAVA_HOME") and Path(os.environ["JAVA_HOME"]).exists():
        return

    # Check ~/.jdk for OpenJDK 17 or 21 installed via install-jdk
    jdk_root = Path.home() / ".jdk"
    # Look for Java in the user's folder
    if jdk_root.exists():
        # List the Java 17 and 21 folders, newest first
        candidates = sorted(list(jdk_root.glob("jdk-17*")) + list(jdk_root.glob("jdk-21*")), reverse=True)
        # Check them one by one
        for cand in candidates:
            # Is the Java program really there?
            if (cand / "bin" / "java.exe").exists() or (cand / "bin" / "java").exists():
                # Save the Java folder, so Spark can find it
                java_home = str(cand.resolve())
                os.environ["JAVA_HOME"] = java_home
                # Add Java to the list of programs
                java_bin = str(cand.resolve() / "bin")
                if java_bin not in os.environ.get("PATH", ""):
                    os.environ["PATH"] = java_bin + os.pathsep + os.environ.get("PATH", "")
                # Java was found, so stop here
                return

    # Otherwise try the Java that comes as a Python package
    try:
        import jdk4py  # type: ignore
        java_home = str(jdk4py.JAVA_HOME)
        # Save the Java folder
        os.environ["JAVA_HOME"] = java_home
        # Add Java to the list of programs
        java_bin = str(Path(java_home) / "bin")
        if java_bin not in os.environ.get("PATH", ""):
            os.environ["PATH"] = java_bin + os.pathsep + os.environ.get("PATH", "")
    except ImportError:
        # The package is not installed: go on without it
        pass


def _ensure_hadoop_home() -> None:
    """Ensure HADOOP_HOME is set on Windows so winutils.exe and hadoop.dll are available for Parquet writes."""
    # This is needed on Windows only
    if os.name != "nt":
        return
    # If Hadoop is already set, there is nothing to do
    if os.environ.get("HADOOP_HOME") and Path(os.environ["HADOOP_HOME"]).exists():
        return
    # Look for the Hadoop tools in the user's folder
    hadoop_root = Path.home() / ".hadoop"
    # If they are there, save the folder
    if (hadoop_root / "bin" / "winutils.exe").exists():
        h_str = str(hadoop_root.resolve())
        os.environ["HADOOP_HOME"] = h_str
        # Add them to the list of programs
        h_bin = str((hadoop_root / "bin").resolve())
        if h_bin not in os.environ.get("PATH", ""):
            os.environ["PATH"] = h_bin + os.pathsep + os.environ.get("PATH", "")


def _ensure_python_env() -> None:
    """Ensure PySpark worker processes use the real Python binary (resolving WindowsApps aliases)."""
    # The Python program that is running now
    exe = sys.executable
    if os.name == "nt":
        # abspath, not resolve(): resolve() would turn a temporary drive letter back into the long path, and Spark's
        # Windows scripts fail on paths with spaces or brackets
        real_candidate = Path(os.path.abspath(os.__file__)).parents[1] / "python.exe"
        # Microsoft Store Python lives in "C:\Program Files\WindowsApps", which other programs (Java/Spark)
        # are not allowed to execute; there the user-level alias in sys.executable is the one that works.
        if real_candidate.exists() and "\\Program Files\\WindowsApps\\" not in str(real_candidate):
            exe = str(real_candidate)
    # Tell Spark to use the same Python
    os.environ["PYSPARK_PYTHON"] = exe
    os.environ["PYSPARK_DRIVER_PYTHON"] = exe


def get_spark_session(
    app_name: Optional[str] = None,
    cfg: Optional[Dict[str, Any]] = None,
    shuffle_partitions: Optional[int] = None,
    adaptive_enabled: Optional[bool] = None,
):
    """Create or retrieve a configured SparkSession suitable for Kaggle, Colab, or local execution."""
    _ensure_java_home()                                       # Spark needs Java 17
    _ensure_hadoop_home()                                     # Windows only: winutils for writing files
    _ensure_python_env()                                      # Spark workers must use this same Python

    # Read the settings if they were not given
    if cfg is None:
        cfg = load_config()
    # Keep only the Spark settings
    spark_cfg = cfg.get("spark", {})

    from pyspark.sql import SparkSession

    # each setting: environment variable first (set by the Kaggle notebook), then settings.yaml
    name = app_name or spark_cfg.get("app_name", "HM-Retail-BigData-Analytics")
    master = os.environ.get("SPARK_MASTER") or spark_cfg.get("master", "local[*]")   # local[*] = all cores
    driver_memory = os.environ.get("SPARK_DRIVER_MEMORY") or spark_cfg.get("driver_memory", "4g")
    # Number of parts after a groupBy or a join
    shuf_parts = shuffle_partitions if shuffle_partitions is not None else int(
        os.environ.get("SPARK_SHUFFLE_PARTITIONS") or spark_cfg.get("shuffle_partitions_default", 16)
    )
    # Let Spark improve its plan while it runs (yes or no)
    aqe = adaptive_enabled if adaptive_enabled is not None else spark_cfg.get("adaptive_enabled", True)
    # Strict SQL rules (yes or no)
    ansi = spark_cfg.get("ansi_enabled", False)

    # Build the Spark session with all the settings
    builder = (
        SparkSession.builder
        .appName(name)
        .master(master)
        .config("spark.driver.memory", str(driver_memory))                     # memory of the Spark JVM
        .config("spark.sql.shuffle.partitions", str(shuf_parts))               # pieces after a groupBy / join
        .config("spark.sql.adaptive.enabled", "true" if aqe else "false")      # Adaptive Query Execution
        .config("spark.sql.ansi.enabled", "true" if ansi else "false")
        .config("spark.sql.session.timeZone", "UTC")
        .config("spark.sql.execution.arrow.pyspark.enabled", "true")           # fast Spark <-> pandas transfer
        .config("spark.ui.showConsoleProgress", "false")                       # no progress bars in the log
    )

    # Spark event log (opt-in): every job, stage and executor of the run, viewable later in the Spark History
    # Server (the same screens as the live Spark UI). The Kaggle notebook sets SPARK_EVENT_LOG_DIR.
    event_dir = os.environ.get("SPARK_EVENT_LOG_DIR")
    # Save a record of the run if a folder was given
    if event_dir:
        # Make the folder if it is missing
        Path(event_dir).mkdir(parents=True, exist_ok=True)
        builder = (builder.config("spark.eventLog.enabled", "true")
                   .config("spark.eventLog.dir", Path(event_dir).resolve().as_uri())
                   .config("spark.eventLog.compress", "true"))

    # Delta Lake (Lab 06): adds ACID writes, schema enforcement and time travel on top of Parquet.
    # configure_spark_with_delta_pip adds the matching delta-spark JAR (downloaded once from Maven).
    if str(cfg.get("storage", {}).get("format", "delta")).lower() == "delta":
        # Stop with a clear message if Delta Lake is not installed
        try:
            from delta import configure_spark_with_delta_pip
        except ImportError as exc:
            raise ImportError(
                "storage.format is 'delta' but the delta-spark package is missing. "
                "Run: pip install -r requirements.txt"
            ) from exc
        # Turn on Delta Lake inside Spark
        builder = (
            builder
            .config("spark.sql.extensions", "io.delta.sql.DeltaSparkSessionExtension")
            .config("spark.sql.catalog.spark_catalog", "org.apache.spark.sql.delta.catalog.DeltaCatalog")
        )
        jar_dir = os.environ.get("DELTA_JARS_DIR")            # set by the .bat files: jars in 08_Python_Environment
        jars = sorted(Path(jar_dir).glob("*.jar")) if jar_dir and Path(jar_dir).is_dir() else []
        if jars:                                              # use the bundled jars: no Internet needed
            builder = builder.config("spark.jars", ",".join(str(j) for j in jars))
        else:
            # Otherwise download the Delta Lake files
            builder = configure_spark_with_delta_pip(builder)

    spark = builder.getOrCreate()                             # start Spark (or reuse the running session)
    # apply the SQL settings again: a reused session keeps its old values otherwise
    spark.conf.set("spark.sql.shuffle.partitions", str(shuf_parts))
    spark.conf.set("spark.sql.adaptive.enabled", "true" if aqe else "false")
    spark.conf.set("spark.sql.ansi.enabled", "true" if ansi else "false")
    spark.conf.set("spark.sql.session.timeZone", "UTC")
    spark.conf.set("spark.sql.execution.arrow.pyspark.enabled", "true")
    # Give back the ready Spark session
    return spark

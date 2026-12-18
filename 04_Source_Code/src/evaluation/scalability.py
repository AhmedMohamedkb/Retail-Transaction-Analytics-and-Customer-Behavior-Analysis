"""Scalability experiment: how run time changes with the data size and the number of Spark workers.

The same four-stage workload is run for 25 %, 50 % and 100 % of the customers (whole customers, chosen by a hash of
the customer id, so every kept customer keeps all purchases; the files of each size are written once beforehand, so
a run only reads its own data) with 1, 2 and 4 Spark workers (local[1], local[2],
local[4]: one machine, one worker thread per CPU core). A single-machine pandas / scikit-learn version of the
same stages is the baseline.

Workload (each stage is timed separately):
    1. clean    - read the CSV files, type and validate every purchase row, merge repeated rows into a quantity,
                  join the articles
    2. analyse  - Spark SQL / pandas aggregations: pieces and revenue per section, baskets per month and day,
                  customer activity
    3. cluster  - taste features per customer (share of pieces per section) and K-Means with K = 6
    4. rules    - FP-Growth on product-type baskets (min support 2 %); not available in pandas, so Spark only

Every configuration runs in its own fresh Python process (and so its own Spark JVM), so one configuration's memory or
caches never affect the next. Peak memory = largest resident memory of that process plus its child processes (the
Spark JVM), sampled every 0.2 s while the workload runs.
"""

import json
import subprocess
import sys
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd

FRACTIONS = (25, 50, 100)
WORKERS = (1, 2, 4)
K = 6
MAX_ITER = 20
FP_MIN_SUPPORT = 0.02


# ---------------------------------------------------------------------------------------------------------------------
# Peak memory of this process and its children (Spark's JVM runs as a child process)
# ---------------------------------------------------------------------------------------------------------------------
class PeakMemory:
    """Measures the highest memory used by this process and its child processes while a block runs."""
    def __init__(self, interval: float = 0.2):
        """interval: how often (in seconds) the memory is read."""
        import psutil
        self._proc, self._interval = psutil.Process(), interval
        self.peak = 0
        self._stop = threading.Event()

    def _rss(self) -> int:
        """Current resident memory (bytes) of this process plus all its child processes."""
        total = 0
        for p in [self._proc] + self._proc.children(recursive=True):
            try:
                total += p.memory_info().rss
            except Exception:
                pass
        return total

    def _run(self) -> None:
        """Background loop: sample the memory every few tenths of a second and keep the highest value."""
        while not self._stop.is_set():
            self.peak = max(self.peak, self._rss())
            time.sleep(self._interval)

    def __enter__(self) -> "PeakMemory":
        """Start sampling the memory in a background thread."""
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        return self

    def __exit__(self, *exc) -> None:
        """Stop sampling and take one last measurement."""
        self._stop.set()
        self._thread.join()
        self.peak = max(self.peak, self._rss())

    @property
    def gb(self) -> float:
        """Peak memory in GB."""
        return round(self.peak / 1e9, 2)


@contextmanager
def _timer(out: Dict[str, float], name: str):
    """Measure how many seconds the code inside the `with` block takes and store it in out[name]."""
    t0 = time.perf_counter()
    yield
    out[name] = round(time.perf_counter() - t0, 2)


# ---------------------------------------------------------------------------------------------------------------------
# Spark version of the workload
# ---------------------------------------------------------------------------------------------------------------------
def _spark_workload(spark, cfg: Dict[str, Any], pct: int) -> Dict[str, Any]:
    """Run the four stages with Spark on the files found by discover_dataset_files; return the time of each."""
    from pyspark.ml.clustering import KMeans
    from pyspark.ml.feature import VectorAssembler
    from pyspark.ml.fpm import FPGrowth
    from pyspark.sql import functions as F

    from src.association_rules.basket_builder import build_baskets
    from src.data_engineering.sources import discover_dataset_files
    from src.segmentation.taste import compute_taste_features, feature_name

    files = discover_dataset_files(cfg)
    t: Dict[str, float] = {}
    # CSV -> Spark table. quote/escape/multiLine: a product description can hold commas, quotes and line breaks
    read = lambda f, **kw: spark.read.csv(f["path"], header=True, quote='"', escape='"', **kw)

    # The same steps as the pandas version, one after the other (like for like)
    with _timer(t, "clean"):                                  # 1. read, check, merge repeats, join
        tx = (read(files["transactions"])
              .withColumn("day", F.to_date("t_dat", "yyyy-MM-dd"))
              .withColumn("price", F.col("price").cast("double"))
              .withColumn("article_id", F.col("article_id").cast("long"))
              .filter(F.col("day").isNotNull() & (F.col("price") > 0) & F.col("sales_channel_id").isin("1", "2")
                      & F.col("article_id").isNotNull()))
        arts = (read(files["articles"], multiLine=True)
                .select(F.col("article_id").cast("long").alias("article_id"),
                        F.col("product_type_name").alias("aisle"), F.col("index_name").alias("department")))
        items = (tx.groupBy("customer_id", "day", "article_id")
                 .agg(F.count("*").alias("quantity"), F.sum("price").alias("spend"),
                      F.max("sales_channel_id").alias("channel"))
                 .join(F.broadcast(arts), "article_id")
                 .withColumn("basket_id", F.concat_ws("|", "customer_id", F.col("day").cast("string")))
                 .withColumn("order_number", F.lit(1))
                 .withColumn("product_id", F.col("article_id"))
                 .withColumn("add_to_cart_order", F.lit(1))
                 .cache())
        rows = items.count()                                  # forces Spark to do the work now

    with _timer(t, "analyse"):                                # 2. three aggregations
        items.groupBy("department").agg(F.sum("quantity").alias("units"), F.sum("spend")).collect()
        items.groupBy(F.date_format("day", "yyyy-MM"), F.dayofweek("day")).agg(F.countDistinct("basket_id")).collect()
        items.groupBy("customer_id").agg(F.countDistinct("basket_id").alias("baskets"),
                                          F.sum("quantity").alias("units")).agg(F.avg("baskets"), F.avg("units")).collect()

    with _timer(t, "cluster"):                                # 3. taste features + K-Means
        groups = [r["department"] for r in items.groupBy("department").count()
                  .orderBy(F.col("count").desc(), "department").collect()]
        cols = [feature_name(g) for g in groups]
        feats = VectorAssembler(inputCols=cols, outputCol="features").transform(
            compute_taste_features(items, groups)).cache()
        KMeans(featuresCol="features", k=K, seed=42, maxIter=MAX_ITER, initMode="k-means||").fit(feats)
        feats.unpersist()

    with _timer(t, "rules"):                                  # 4. FP-Growth on product-type baskets
        _, baskets, _ = build_baskets(items, "aisle", 2, save_outputs=False)
        model = FPGrowth(itemsCol="items", minSupport=FP_MIN_SUPPORT, minConfidence=0.1).fit(baskets.select("items"))
        itemsets = model.freqItemsets.count()

    items.unpersist()
    return {"rows": int(rows), "times": t, "itemsets": int(itemsets)}


# ---------------------------------------------------------------------------------------------------------------------
# pandas / scikit-learn version (single machine baseline)
# ---------------------------------------------------------------------------------------------------------------------
def _pandas_workload(files: Dict[str, Any]) -> Dict[str, Any]:
    """The same stages with pandas + scikit-learn on one CPU core (the baseline); return the time of each."""
    from sklearn.cluster import KMeans as SkKMeans

    t: Dict[str, float] = {}
    with _timer(t, "clean"):                                  # 1. read, check, merge repeats, join
        tx = pd.read_csv(files["transactions"]["path"], dtype={"customer_id": "category", "article_id": "int64"})
        tx["day"] = pd.to_datetime(tx["t_dat"], format="%Y-%m-%d", errors="coerce")
        tx = tx[tx["day"].notna() & (tx["price"] > 0) & tx["sales_channel_id"].isin([1, 2])]
        arts = pd.read_csv(files["articles"]["path"], usecols=["article_id", "product_type_name", "index_name"])
        arts = arts.rename(columns={"product_type_name": "aisle", "index_name": "department"})
        items = (tx.groupby(["customer_id", "day", "article_id"], observed=True)
                 .agg(quantity=("price", "size"), spend=("price", "sum"), channel=("sales_channel_id", "max"))
                 .reset_index())
        items = items.merge(arts, on="article_id")
        rows = len(items)

    with _timer(t, "analyse"):                                # 2. three aggregations
        items.groupby("department").agg(units=("quantity", "sum"), revenue=("spend", "sum"))
        items.groupby([items["day"].dt.strftime("%Y-%m"), items["day"].dt.dayofweek])["customer_id"].size()
        per_cust = items.groupby("customer_id", observed=True).agg(
            baskets=("day", "nunique"), units=("quantity", "sum"))
        per_cust[["baskets", "units"]].mean()

    with _timer(t, "cluster"):                                # 3. taste features + K-Means
        groups = items["department"].value_counts().index.tolist()
        dummies = pd.get_dummies(items["department"]).astype(float)[groups]   # one 0/1 column per section
        dummies["customer_id"] = items["customer_id"].to_numpy()
        X = dummies.groupby("customer_id", observed=True).mean().to_numpy()
        SkKMeans(n_clusters=K, n_init=1, max_iter=MAX_ITER, random_state=42).fit(X)

    t["rules"] = None   # no FP-Growth in pandas / scikit-learn
    del items
    return {"rows": int(rows), "times": t}


# ---------------------------------------------------------------------------------------------------------------------
# One configuration (runs inside its own process)
# ---------------------------------------------------------------------------------------------------------------------
def run_single(engine: str, pct: int, workers: int, data_dir: str) -> Dict[str, Any]:
    """One configuration. data_dir holds the three CSV files of this data size (prepared beforehand, not timed)."""
    import os
    os.environ["DATA_DIR"] = data_dir
    from src.data_engineering.sources import discover_dataset_files
    from src.utils.config import load_config

    cfg = load_config()
    files = discover_dataset_files(cfg)
    if not files:
        raise FileNotFoundError(f"The prepared files for {pct}% were not found in {data_dir}")
    if engine == "pandas":
        import sklearn.cluster  # noqa: F401  (library loading is not part of the measured time)
        with PeakMemory() as mem:
            t0 = time.perf_counter()
            res = _pandas_workload(files)
            total = time.perf_counter() - t0
        name = "pandas + scikit-learn (1 core)"
    else:
        os.environ["SPARK_MASTER"] = f"local[{workers}]"
        from src.utils.spark_session import get_spark_session
        spark = get_spark_session(app_name=f"HM-Scalability-{pct}pct-{workers}w", cfg=cfg,
                                  shuffle_partitions=max(8, 4 * workers))
        spark.range(1).count()   # start-up is not part of the measured time
        with PeakMemory() as mem:
            t0 = time.perf_counter()
            res = _spark_workload(spark, cfg, 100)   # the folder already holds only this data size
            total = time.perf_counter() - t0
        spark.stop()
        name = "Spark"
    return {"engine": name, "data_pct": pct, "workers": workers, "rows": res["rows"],
            **{f"{k}_sec": v for k, v in res["times"].items()}, "total_sec": round(total, 2),
            "peak_memory_gb": mem.gb}


# ---------------------------------------------------------------------------------------------------------------------
# The experiment
# ---------------------------------------------------------------------------------------------------------------------
def run_scalability_experiment(cfg: Dict[str, Any], fractions=FRACTIONS, workers=WORKERS,
                               include_pandas: bool = True, save_outputs: bool = True,
                               log=print) -> Dict[str, Any]:
    """Prepare the data of each size, run every configuration in a fresh process and save the results table."""
    import tempfile
    from pyspark.sql import functions as F

    from src.data_engineering.sources import discover_dataset_files, sample_bucket
    from src.utils.config import get_code_root
    from src.utils.spark_session import get_spark_session

    files = discover_dataset_files(cfg)
    if not files:
        raise FileNotFoundError("H&M CSV files not found.")

    # Prepare the CSV files of every data size once (not timed), so each run reads only its own data.
    # Which customers a fraction keeps: the same Spark hash as the pipeline's sample mode.
    import shutil
    full_dir = Path(files["transactions"]["path"]).parent
    work = Path(tempfile.gettempdir()) / "hm_scalability_data"
    spark = get_spark_session(cfg=cfg)
    tx = spark.read.csv(files["transactions"]["path"], header=True)
    data_dirs: Dict[int, str] = {}
    for pct in fractions:
        if pct >= 100:
            data_dirs[pct] = str(full_dir)
            continue
        out = work / f"pct_{pct}"
        part_dir = work / f"pct_{pct}_parts"
        out.mkdir(parents=True, exist_ok=True)
        # one CSV file with the kept customers' purchases (Spark writes parts; they are joined into one file)
        (tx.filter(sample_bucket("customer_id") < F.lit(int(pct))).coalesce(1)
         .write.mode("overwrite").option("header", "true").csv(str(part_dir)))
        shutil.move(str(next(part_dir.glob("part-*.csv"))), str(out / files["transactions"]["filename"]))
        shutil.rmtree(part_dir, ignore_errors=True)
        for k in ("articles", "customers"):                   # the small files are the same for every size
            shutil.copy(files[k]["path"], out / files[k]["filename"])
        data_dirs[pct] = str(out)
        log(f"prepared {pct}% of customers in {out}")
    spark.stop()

    plan = [(e, pct, w) for pct in fractions
            for e, w in ([("pandas", 1)] if include_pandas else []) + [("spark", w) for w in workers]]
    rows: List[Dict[str, Any]] = []
    for engine, pct, w in plan:
        cmd = [sys.executable, "-m", "src.run_scalability", "--single", engine, str(pct), str(w), data_dirs[pct]]
        for attempt in (1, 2):   # one retry: Spark can occasionally fail to start (port / temp-folder clash)
            proc = subprocess.run(cmd, cwd=str(get_code_root()), capture_output=True, text=True)
            line = next((ln for ln in reversed(proc.stdout.splitlines()) if ln.startswith("RESULT ")), None)
            if proc.returncode == 0 and line is not None:
                break
            log(f"attempt {attempt} failed for {engine} {pct}% {w} worker(s)")
        if proc.returncode != 0 or line is None:
            log(f"FAILED {engine} {pct}% {w}w:\n{proc.stderr[-3000:]}")
            continue
        row = json.loads(line[len("RESULT "):])
        rows.append(row)
        log(f"{row['engine']:32s} {pct:3d}% of customers, {w} worker(s): {row['total_sec']:8.1f} s, "
            f"peak memory {row['peak_memory_gb']} GB")

    df = pd.DataFrame(rows)
    if df.empty:
        raise RuntimeError("No scalability configuration finished; see the errors above.")
    spark_rows = df[df["engine"] == "Spark"]
    one = spark_rows[spark_rows["workers"] == 1].set_index("data_pct")["total_sec"]
    df["speedup_vs_1_worker"] = [round(one[r.data_pct] / r.total_sec, 2)
                                 if r.engine == "Spark" and r.data_pct in one.index and r.total_sec else None
                                 for r in df.itertuples()]
    pandas_t = df[df["engine"] != "Spark"].set_index("data_pct")["total_sec"]
    # Like for like: pandas has no FP-Growth, so compare it with Spark's first three stages only
    df["spark_3_stage_sec"] = df[["clean_sec", "analyse_sec", "cluster_sec"]].sum(axis=1).round(2)
    df["speedup_vs_pandas_3_stages"] = [
        round(pandas_t.get(r.data_pct) / r.spark_3_stage_sec, 2)
        if r.engine == "Spark" and r.data_pct in pandas_t.index and r.spark_3_stage_sec else None
        for r in df.itertuples()]

    report = {
        "workload": ["clean: read CSV, type, validate, merge repeated rows into a quantity, join the articles",
                     "analyse: aggregations by section, month/day and customer",
                     f"cluster: taste features (share per section) + K-Means (K={K}, {MAX_ITER} iterations)",
                     f"rules: FP-Growth on product-type baskets (min support {FP_MIN_SUPPORT}); Spark only"],
        "fractions_pct": list(fractions), "workers": list(workers),
        "note": "Kaggle notebook: one machine; workers = Spark worker threads (local[n]), each using one CPU core. "
                "Data fractions keep whole customers (hash of the customer id).",
        "results": df.to_dict("records"),
    }
    if save_outputs:
        from src.utils.config import resolve_path
        from src.utils.io_helpers import save_json_metrics
        out = resolve_path(cfg["paths"]["outputs_tables_dir"])
        out.mkdir(parents=True, exist_ok=True)
        df.to_csv(out / "scalability_results.csv", index=False)
        df.to_parquet(out / "scalability_results.parquet", index=False)
        save_json_metrics(report, "scalability_report.json")
    return report

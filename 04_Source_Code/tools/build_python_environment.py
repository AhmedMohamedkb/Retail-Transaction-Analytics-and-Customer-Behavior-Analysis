"""Build 08_Python_Environment: a self-contained Python + Java + Spark setup that runs the project on any Windows PC.

Nothing is downloaded. Everything is copied from this computer:
- python/      Python 3.13 (the same version as the installed one) with ONLY the packages the project needs,
               found from requirements.txt and their dependencies
- java/        the Java 17 runtime that Spark needs (from ~/.jdk, without the files only developers use)
- hadoop/bin/  winutils.exe and hadoop.dll, which Spark needs on Windows to write files
- spark_jars/  the Delta Lake jars, so Spark does not need the Internet to start

Run (from 04_Source_Code, with the normal Python):  python -m tools.build_python_environment PYTHON_BASE
PYTHON_BASE is a folder with python.exe, python313.dll, DLLs and Lib (a copy of the installed Python 3.13).
"""

import importlib.metadata as md
import re
import shutil
import sys
from pathlib import Path

from packaging.markers import Marker
from packaging.requirements import Requirement

ROOT = Path(__file__).resolve().parents[2]                 # project folder
ENV = ROOT / "08_Python_Environment"
EXTRA = ["pip", "pymupdf"]                                  # pip to add packages later; pymupdf is not needed (left out)


def needed_distributions() -> dict:
    """requirements.txt and everything it depends on (only what is really installed and used)."""
    todo = []
    for line in (ROOT / "04_Source_Code" / "requirements.txt").read_text(encoding="utf-8").splitlines():
        line = line.split("#")[0].strip()
        if line:
            todo.append(Requirement(line).name)
    todo.append("pip")
    found = {}
    while todo:
        name = todo.pop()
        key = re.sub(r"[-_.]+", "-", name).lower()
        if key in found:
            continue
        try:
            dist = md.distribution(name)
        except md.PackageNotFoundError:
            print("  not installed, skipped:", name)
            continue
        found[key] = dist
        for req in dist.requires or []:
            r = Requirement(req)
            if r.marker is None or r.marker.evaluate({"extra": ""}):   # skip optional extras
                todo.append(r.name)
    return found


def copy_distribution(dist, site: Path) -> int:
    """Copy the files of one installed package (as listed in its RECORD) into the new site-packages."""
    base = Path(dist.locate_file(""))
    n = 0
    for f in dist.files or []:
        rel = Path(str(f))
        if rel.parts and rel.parts[0] == "..":             # command-line launchers outside site-packages
            continue
        src = base / rel
        if src.suffix == ".pyc" or "__pycache__" in rel.parts or not src.is_file():
            continue
        dst = site / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        n += 1
    return n


def main() -> None:
    """Copy the base Python, the needed packages, Java, Hadoop and the Delta jars into 08_Python_Environment."""
    base = Path(sys.argv[1])
    if not (base / "python.exe").exists():
        raise SystemExit("Give the folder of a Python 3.13 copy (with python.exe, DLLs and Lib).")
    if ENV.exists():
        shutil.rmtree(ENV)

    # 1. Python itself, without any packages
    py = ENV / "python"
    shutil.copytree(base, py, ignore=shutil.ignore_patterns("site-packages", "__pycache__", "*.pyc", "Scripts"))
    site = py / "Lib" / "site-packages"
    site.mkdir(parents=True, exist_ok=True)

    # 2. Only the packages the project needs
    dists = needed_distributions()
    total = sum(copy_distribution(d, site) for d in dists.values())
    print(f"packages: {len(dists)} ({total} files)")
    for pth in Path(md.distribution("pip").locate_file("")).glob("*.pth"):   # e.g. distutils-precedence.pth
        if any(pth.name.lower().startswith(k.replace('-', '_')) for k in dists):
            shutil.copy2(pth, site)

    # 3. Java 17 (Spark runs on Java). jmods, sources and debug files are only for developers.
    jdk = sorted((Path.home() / ".jdk").glob("jdk-17*"))[-1]
    shutil.copytree(jdk, ENV / "java", ignore=shutil.ignore_patterns("jmods", "src.zip", "*.pdb", "demo", "sample"))

    # 4. Hadoop helpers for Windows
    shutil.copytree(Path.home() / ".hadoop" / "bin", ENV / "hadoop" / "bin")

    # 5. Delta Lake jars (otherwise Spark downloads them from Maven on the first run)
    jars = ENV / "spark_jars"
    jars.mkdir()
    for pattern in ("delta-spark_2.13-4.0.0.jar", "delta-storage-4.0.0.jar", "antlr4-runtime-4.13.1.jar"):
        hit = next(Path.home().glob(f".ivy2*/**/{pattern}"))
        shutil.copy2(hit, jars)

    size = sum(f.stat().st_size for f in ENV.rglob("*") if f.is_file()) / 1e6
    print(f"Written {ENV} ({size:,.0f} MB)")


if __name__ == "__main__":
    main()

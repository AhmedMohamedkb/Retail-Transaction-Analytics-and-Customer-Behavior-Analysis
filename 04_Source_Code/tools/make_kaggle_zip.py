"""Pack the source code into one zip to upload to Kaggle as a dataset.

Run with 2_Make_Kaggle_Code_Zip.bat (or: python 04_Source_Code/tools/make_kaggle_zip.py)
Output:
    07_Exports/retail_project_code.zip   (contains a top-level 04_Source_Code/ folder)
"""

import zipfile
from pathlib import Path

# Input folder and output zip
CODE_ROOT = Path(__file__).resolve().parents[1]          # 04_Source_Code
OUT_DIR = CODE_ROOT.parent / "07_Exports"
OUT_ZIP = OUT_DIR / "retail_project_code.zip"

# Only what the pipeline needs. No data, no results, no documents.
INCLUDE = ["config", "src", "website/components", "requirements.txt"]


def main() -> None:
    """Write 07_Exports/retail_project_code.zip with the code needed on Kaggle."""
    # Make sure 07_Exports exists
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    n = 0
    with zipfile.ZipFile(OUT_ZIP, "w", zipfile.ZIP_DEFLATED) as zf:
        # Add every file of each included folder
        for item in INCLUDE:
            path = CODE_ROOT / item
            # Skip anything that is missing
            if not path.exists():
                continue
            # A single file, or all files inside a folder
            files = [path] if path.is_file() else sorted(p for p in path.rglob("*") if p.is_file())
            for f in files:
                # Skip Python cache files
                if "__pycache__" in f.parts or f.suffix == ".pyc":
                    continue
                # Keep the 04_Source_Code/ prefix so the paths match on Kaggle
                zf.write(f, "04_Source_Code/" + f.relative_to(CODE_ROOT).as_posix())
                n += 1
    # Show the result and the next step
    print(f"Created {OUT_ZIP} ({n} files, {OUT_ZIP.stat().st_size / 1024:.0f} KB)")
    print("Next: upload this zip to Kaggle as a new dataset named 'retail-project-code'.")


if __name__ == "__main__":
    main()

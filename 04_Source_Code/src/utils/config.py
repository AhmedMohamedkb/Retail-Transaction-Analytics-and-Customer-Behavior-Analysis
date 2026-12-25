"""Configuration loader and path resolution utilities.

Project layout (paths in settings.yaml are relative to the project folder):
    01_Dataset/        dataset description, local copy of the raw files, Lakehouse tables (created by the pipeline)
    02_Notebooks/      Kaggle notebooks (full pipeline, scalability experiment)
    03_Results/        tables / metrics written by the pipeline (read by the website)
    04_Source_Code/    this code (config, src, website, tests)  = get_code_root()
    05_Documentation/  report and presentation
"""

from pathlib import Path
from typing import Any, Dict, Optional
import os
import yaml


def get_code_root() -> Path:
    """Return the absolute path of 04_Source_Code (the folder that contains src/ and config/)."""
    # Go up two folders from this file
    return Path(__file__).resolve().parents[2]


def get_project_root() -> Path:
    """Return the project folder (parent of 04_Source_Code)."""
    # One folder above the code
    return get_code_root().parent


def load_config(config_path: Optional[str] = None) -> Dict[str, Any]:
    """Load YAML configuration from 04_Source_Code/config/settings.yaml or a custom path."""
    # Use the given file, or config/settings.yaml
    target = Path(config_path) if config_path else get_code_root() / "config" / "settings.yaml"
    # Stop if the settings file is missing
    if not target.exists():
        raise FileNotFoundError(f"Configuration file not found: {target}")
    # Read the settings file
    with open(target, "r", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)                               # YAML text -> Python dictionary
    return cfg


def resolve_path(relative_or_abs: str) -> Path:
    """Resolve a path relative to the project folder (e.g. '03_Results/tables') if not already absolute."""
    # Absolute paths are used as they are
    p = Path(relative_or_abs)
    # It is already a full path
    if p.is_absolute():
        return p
    # OUTPUT_ROOT (optional, for test runs): everything the pipeline WRITES (03_Results, the Lakehouse tables) goes
    # under that folder instead, so a trial run can never overwrite the real results. Input files are not redirected.
    out_root = os.environ.get("OUTPUT_ROOT")
    # Use the other output folder if one was given
    if out_root and (p.parts[:1] == ("03_Results",) or p.parts[:2] == ("01_Dataset", "lakehouse")):
        return Path(out_root) / p
    # Otherwise the path starts from the project folder
    return get_project_root() / p


def get_active_mode_config(cfg: Optional[Dict[str, Any]] = None, mode_override: Optional[str] = None) -> Dict[str, Any]:
    """Return the settings of the execution mode to run ("full" or "sample"), plus its name."""
    # Read the settings if they were not given
    if cfg is None:
        cfg = load_config()
    # The 'execution' part of settings.yaml
    exec_cfg = cfg.get("execution", {})
    # priority: the mode passed in, then the EXECUTION_MODE environment variable, then settings.yaml
    mode_name = mode_override or os.environ.get("EXECUTION_MODE") or exec_cfg.get("active_mode", "full")
    # Stop with a clear message if the mode does not exist
    modes = exec_cfg.get("modes", {})
    # Stop if the mode does not exist
    if mode_name not in modes:
        raise ValueError(f"Unsupported execution mode '{mode_name}'. Available modes: {list(modes.keys())}")
    # Copy the mode settings and add the mode name
    result = dict(modes[mode_name])
    # Save the name of the mode
    result["mode_name"] = mode_name
    # Give back the settings of the mode
    return result

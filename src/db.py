"""DuckDB warehouse connection, .env configuration, and SQL execution helpers."""

from __future__ import annotations

import os
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, Iterator, Optional

import duckdb
import pandas as pd
import yaml
from dotenv import load_dotenv


def get_project_root() -> Path:
    """Return the root path of the otb-resilience-engine repository."""
    return Path(__file__).resolve().parent.parent


def load_env_config(project_root: Optional[Path] = None) -> Dict[str, str]:
    """Load .env if present and resolve warehouse and data directory paths."""
    root = project_root or get_project_root()
    env_path = root / ".env"
    if env_path.exists():
        load_dotenv(dotenv_path=env_path, override=False)

    raw_dir = Path(os.getenv("RAW_DATA_DIR", root / "data" / "raw"))
    processed_dir = Path(os.getenv("PROCESSED_DATA_DIR", root / "data" / "processed"))
    outputs_dir = Path(os.getenv("OUTPUTS_DATA_DIR", root / "data" / "outputs"))
    db_path = Path(os.getenv("DUCKDB_PATH", processed_dir / "otb_resilience.duckdb"))

    if not raw_dir.is_absolute():
        raw_dir = root / raw_dir
    if not processed_dir.is_absolute():
        processed_dir = root / processed_dir
    if not outputs_dir.is_absolute():
        outputs_dir = root / outputs_dir
    if not db_path.is_absolute():
        db_path = root / db_path

    raw_dir.mkdir(parents=True, exist_ok=True)
    processed_dir.mkdir(parents=True, exist_ok=True)
    outputs_dir.mkdir(parents=True, exist_ok=True)
    db_path.parent.mkdir(parents=True, exist_ok=True)

    return {
        "project_root": str(root),
        "raw_dir": str(raw_dir),
        "processed_dir": str(processed_dir),
        "outputs_dir": str(outputs_dir),
        "db_path": str(db_path),
    }


def load_yaml_config(config_name: str, project_root: Optional[Path] = None) -> Dict[str, Any]:
    """Load a YAML configuration file from config/."""
    root = project_root or get_project_root()
    cfg_path = root / "config" / config_name
    if not cfg_path.exists():
        raise FileNotFoundError(f"Missing configuration file: {cfg_path}")
    with cfg_path.open("r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    return data or {}


def load_all_configs(project_root: Optional[Path] = None) -> Dict[str, Dict[str, Any]]:
    """Load planning rules, Gulf localization, and geopolitical scenarios."""
    return {
        "planning_rules": load_yaml_config("planning_rules.yaml", project_root),
        "gulf_localization": load_yaml_config("gulf_localization.yaml", project_root),
        "geopolitical_scenarios": load_yaml_config("geopolitical_scenarios.yaml", project_root),
    }


@contextmanager
def duckdb_connection(
    db_path: Optional[Path | str] = None,
    read_only: bool = False,
) -> Iterator[duckdb.DuckDBPyConnection]:
    """Yield an open DuckDB connection and close it cleanly."""
    paths = load_env_config()
    target = str(db_path or paths["db_path"])
    conn = duckdb.connect(database=target, read_only=read_only)
    try:
        yield conn
    finally:
        conn.close()


def query_df(
    sql: str,
    params: Optional[list[Any] | tuple[Any, ...]] = None,
    db_path: Optional[Path | str] = None,
) -> pd.DataFrame:
    """Execute a SQL query in DuckDB and return a pandas DataFrame."""
    with duckdb_connection(db_path=db_path, read_only=False) as conn:
        if params:
            return conn.execute(sql, list(params)).df()
        return conn.execute(sql).df()


def execute_sql_file(
    sql_path: Path | str,
    db_path: Optional[Path | str] = None,
) -> None:
    """Execute a multi-statement SQL script file against the DuckDB warehouse."""
    path_obj = Path(sql_path)
    if not path_obj.exists():
        raise FileNotFoundError(f"SQL file not found: {path_obj}")
    sql_text = path_obj.read_text(encoding="utf-8")
    with duckdb_connection(db_path=db_path, read_only=False) as conn:
        conn.execute(sql_text)


def register_parquet_table(
    table_name: str,
    parquet_path: Path | str,
    db_path: Optional[Path | str] = None,
) -> int:
    """Create or replace a DuckDB table from a Parquet file and return row count."""
    p_path = Path(parquet_path)
    if not p_path.exists():
        raise FileNotFoundError(f"Parquet file not found: {p_path}")
    escaped = str(p_path).replace("'", "''")
    with duckdb_connection(db_path=db_path, read_only=False) as conn:
        conn.execute(
            f"CREATE OR REPLACE TABLE {table_name} AS SELECT * FROM read_parquet('{escaped}');"
        )
        count = conn.execute(f"SELECT COUNT(*) FROM {table_name}").fetchone()[0]
    return int(count)
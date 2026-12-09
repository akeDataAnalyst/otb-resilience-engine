"""Rolling 12-month Open-to-Buy (OTB), supply-constrained intake, and cover calculations."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Optional

import numpy as np
import pandas as pd

from src.db import duckdb_connection, get_project_root, load_all_configs, load_env_config


def compute_rolling_otb(
    df: pd.DataFrame,
    planning_rules: Optional[Dict[str, Any]] = None,
    gulf_localization: Optional[Dict[str, Any]] = None,
    project_root: Optional[Path] = None,
) -> pd.DataFrame:
    """Compute rolling 12-month OTB, supply-constrained intake, and inventory cover metrics."""
    if df.empty:
        return df.copy()

    root = project_root or get_project_root()
    cfgs = load_all_configs(root) if (planning_rules is None or gulf_localization is None) else {}
    rules = planning_rules or cfgs["planning_rules"]
    gulf = gulf_localization or cfgs["gulf_localization"]

    inv_targets = rules.get("inventory_targets", {})
    target_cover_map = inv_targets.get("target_forward_cover_weeks", {})
    supply_cfg = rules.get("supply_constraints", {})

    enforce_cap = bool(supply_cfg.get("enforce_production_capacity", True))
    enforce_mat = bool(supply_cfg.get("enforce_material_availability", True))
    enforce_lt = bool(supply_cfg.get("enforce_lead_time_shift", True))
    flex_reserve_pct = float(supply_cfg.get("otb_flexibility_reserve_pct", 0.12))

    tier_prot = gulf.get("tier_protection", {})
    hot_mult_map = gulf.get("seasonality_and_climate", {}).get("hot_weather_multiplier", {})

    work = df.copy()
    work["month_index"] = work["month_index"].astype(int)
    sort_cols = [c for c in ["scenario_name", "store_id", "sku_id", "month_index"] if c in work.columns]
    work = work.sort_values(sort_cols).reset_index(drop=True)

    group_cols = [c for c in ["scenario_name", "store_id", "sku_id"] if c in work.columns]

    opening_arr = work["opening_stock_units"].to_numpy(dtype=float).copy()
    sales_arr = work["forecast_sales_units"].to_numpy(dtype=float).copy()
    md_arr = work["planned_markdown_units"].to_numpy(dtype=float).copy()
    on_order_arr = work["on_order_units"].to_numpy(dtype=float).copy()
    closing_arr = work["planned_closing_stock_units"].to_numpy(dtype=float).copy()
    proposed_arr = work["proposed_buying_units"].to_numpy(dtype=float).copy()
    cap_arr = work["store_capacity_cap_units"].to_numpy(dtype=float).copy()
    mat_arr = work["material_available_units"].to_numpy(dtype=float).copy()
    base_lt_arr = np.maximum(1.0, work["supplier_lead_time_wks"].to_numpy(dtype=float))
    customs_days_arr = work.get("customs_clearance_days", pd.Series(0, index=work.index)).to_numpy(dtype=float)
    delay_wks_arr = work.get("delivery_delay_weeks", pd.Series(0.0, index=work.index)).to_numpy(dtype=float)
    unit_cost_arr = work["unit_cost_aed"].to_numpy(dtype=float)
    retail_price_arr = work["retail_price_aed"].to_numpy(dtype=float)

    n = len(work)
    eff_opening = np.zeros(n, dtype=float)
    otb_units = np.zeros(n, dtype=float)
    constrained_intake = np.zeros(n, dtype=float)
    receipts_units = np.zeros(n, dtype=float)
    proj_closing = np.zeros(n, dtype=float)
    eff_lead_time = np.zeros(n, dtype=float)
    intake_bottleneck = np.empty(n, dtype=object)

    # Chain rolling opening stock within each (scenario_name, store_id, sku_id) across months 1..12
    keys = list(zip(*(work[c].tolist() for c in group_cols))) if group_cols else ["ALL"] * n

    prev_key = None
    rolling_open = 0.0

    for i in range(n):
        key = keys[i]
        if key != prev_key:
            rolling_open = opening_arr[i]
            prev_key = key

        eff_opening[i] = rolling_open

        lt_wks = base_lt_arr[i] + (customs_days_arr[i] / 7.0)
        if enforce_lt:
            lt_wks += delay_wks_arr[i]
        eff_lead_time[i] = round(lt_wks, 2)

        raw_otb = closing_arr[i] + sales_arr[i] + md_arr[i] - rolling_open - on_order_arr[i]
        otb_val = max(0.0, raw_otb)
        otb_units[i] = round(otb_val, 1)

        req = max(0.0, proposed_arr[i])
        bottleneck = "Unconstrained"
        capped_req = req

        if enforce_cap and capped_req > cap_arr[i]:
            capped_req = cap_arr[i]
            bottleneck = "Store_Capacity"

        if enforce_mat and capped_req > mat_arr[i]:
            capped_req = mat_arr[i]
            bottleneck = "Material_Availability"

        if enforce_lt and lt_wks > base_lt_arr[i]:
            lt_factor = base_lt_arr[i] / lt_wks
            lt_capped = req * lt_factor
            if lt_capped < capped_req:
                capped_req = lt_capped
                bottleneck = "Lead_Time_Delay"

        intake_val = max(0.0, round(capped_req, 1))
        constrained_intake[i] = intake_val
        intake_bottleneck[i] = bottleneck

        on_time_mult = 0.72 if delay_wks_arr[i] >= 2.0 else (0.86 if delay_wks_arr[i] > 0.0 else 1.0)
        rec_val = round(on_order_arr[i] * on_time_mult, 1)
        receipts_units[i] = rec_val

        close_val = max(0.0, round(rolling_open + rec_val + intake_val - sales_arr[i] - md_arr[i], 1))
        proj_closing[i] = close_val
        rolling_open = close_val

    work["rolling_opening_stock_units"] = eff_opening
    work["effective_lead_time_wks"] = eff_lead_time
    work["open_to_buy_units"] = otb_units
    work["open_to_buy_cost_aed"] = np.round(otb_units * unit_cost_arr, 2)
    work["supply_constrained_intake_units"] = constrained_intake
    work["supply_constrained_intake_cost_aed"] = np.round(constrained_intake * unit_cost_arr, 2)
    work["intake_bottleneck"] = intake_bottleneck
    work["otb_variance_units"] = np.round(constrained_intake - otb_units, 1)
    work["otb_variance_cost_aed"] = np.round((constrained_intake - otb_units) * unit_cost_arr, 2)
    work["otb_flexibility_units"] = np.round(otb_units * flex_reserve_pct, 1)
    work["otb_flexibility_cost_aed"] = np.round(otb_units * flex_reserve_pct * unit_cost_arr, 2)
    work["incoming_receipts_units"] = receipts_units
    work["projected_closing_stock_units"] = proj_closing

    work["receipt_coverage"] = np.round(
        receipts_units / np.maximum(1.0, sales_arr),
        4,
    )
    work["forward_cover_weeks"] = np.round(
        (proj_closing / np.maximum(1.0, sales_arr)) * 4.33,
        2,
    )
    work["target_cover_weeks"] = (
        work["lifecycle_tier"].map(target_cover_map).fillna(8.0).astype(float)
    )
    work["cover_gap_weeks"] = np.round(work["forward_cover_weeks"] - work["target_cover_weeks"], 2)
    work["stock_to_sales_ratio"] = np.round(
        (proj_closing * retail_price_arr) / np.maximum(1.0, sales_arr * retail_price_arr),
        4,
    )

    # Flag climate/protection metadata for downstream scenario and memo layers
    work["protects_vip_stock"] = work["lifecycle_tier"].map(
        lambda t: bool((tier_prot.get(t) or {}).get("protect_vip_stock", False))
    )
    work["climate_hot_mult"] = work["metier"].map(hot_mult_map).fillna(1.0).astype(float)

    return work


def run_otb_pipeline(
    project_root: Optional[Path] = None,
    save_parquet: bool = True,
    load_duckdb: bool = True,
) -> pd.DataFrame:
    """Load scenario data from DuckDB or Parquet, compute rolling 12-month OTB, and persist outputs."""
    root = project_root or get_project_root()
    paths = load_env_config(root)
    cfgs = load_all_configs(root)

    proc_dir = Path(paths["processed_dir"])
    with duckdb_connection(db_path=paths["db_path"], read_only=False) as conn:
        tables = {row[0] for row in conn.execute("SHOW TABLES").fetchall()}
        if "fact_scenarios" in tables:
            src_df = conn.execute("SELECT * FROM fact_scenarios").df()
        elif (proc_dir / "fact_scenarios.parquet").exists():
            src_df = pd.read_parquet(proc_dir / "fact_scenarios.parquet")
        else:
            raise RuntimeError("fact_scenarios not found in DuckDB or data/processed/. Run data_generator.py first.")

        otb_df = compute_rolling_otb(
            src_df,
            planning_rules=cfgs["planning_rules"],
            gulf_localization=cfgs["gulf_localization"],
            project_root=root,
        )

        if save_parquet:
            otb_df.to_parquet(proc_dir / "rolling_12m_otb.parquet", index=False)

        if load_duckdb:
            conn.register("tmp_otb", otb_df)
            conn.execute("CREATE OR REPLACE TABLE fact_rolling_otb AS SELECT * FROM tmp_otb;")
            conn.unregister("tmp_otb")

    return otb_df


if __name__ == "__main__":
    out = run_otb_pipeline(save_parquet=True, load_duckdb=True)
    print(f"fact_rolling_otb: {len(out):,} rows x {len(out.columns)} cols")
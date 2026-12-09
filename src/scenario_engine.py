"""Four-scenario stress testing, margin/inventory risk, and recovery modeling."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Optional

import numpy as np
import pandas as pd

from src.db import duckdb_connection, get_project_root, load_all_configs, load_env_config
from src.otb_engine import compute_rolling_otb


def apply_four_scenarios(
    base_df: pd.DataFrame,
    scenarios_cfg: Optional[Dict[str, Any]] = None,
    planning_rules: Optional[Dict[str, Any]] = None,
    gulf_localization: Optional[Dict[str, Any]] = None,
    project_root: Optional[Path] = None,
) -> pd.DataFrame:
    """Expand baseline planning rows across Base, Sales Downside, Delivery/Cost, and Geopolitical shocks."""
    if base_df.empty:
        return base_df.copy()

    root = project_root or get_project_root()
    cfgs = (
        load_all_configs(root)
        if (scenarios_cfg is None or planning_rules is None or gulf_localization is None)
        else {}
    )
    sc_root = scenarios_cfg or cfgs["geopolitical_scenarios"]
    rules = planning_rules or cfgs["planning_rules"]
    gulf = gulf_localization or cfgs["gulf_localization"]

    scenarios_map = sc_root.get("scenarios", {})
    pb_mults = sc_root.get("playbook_multipliers", {})
    protect_mult = float(pb_mults.get("protect_core_vip_otb_mult", 1.05))
    reduce_mult = float(pb_mults.get("reduce_non_core_otb_mult", 0.65))
    pause_mult = float(pb_mults.get("pause_tourist_seasonal_otb_mult", 0.25))
    redirect_share = float(pb_mults.get("redirect_excess_stock_share", 0.35))

    comm_guard = rules.get("commercial_guardrails", {})
    carrying_rate = float(comm_guard.get("weekly_carrying_cost_rate", 0.0035))
    slow_days = float(comm_guard.get("slow_moving_age_days", 90))
    aged_days = float(comm_guard.get("aged_stock_age_days", 180))

    tier_prot = gulf.get("tier_protection", {})

    # Strip pre-existing scenario columns if a single-scenario DataFrame is passed
    drop_cols = [
        c
        for c in [
            "scenario_name",
            "sales_shock_pct",
            "tourism_change_pct",
            "mall_footfall_change_pct",
            "flight_disruption_pct",
            "freight_cost_change_pct",
            "insurance_cost_change_pct",
            "material_cost_change_pct",
            "delivery_delay_weeks",
            "store_closure_risk_pct",
            "recovery_rebound_pct",
        ]
        if c in base_df.columns
    ]
    clean_base = base_df.drop(columns=drop_cols).copy()

    frames = []
    for sc_name, sc_params in scenarios_map.items():
        w = clean_base.copy()
        w["scenario_name"] = sc_name
        w["sales_shock_pct"] = float(sc_params.get("sales_shock_pct", 0.0))
        w["tourism_change_pct"] = float(sc_params.get("tourism_change_pct", 0.0))
        w["mall_footfall_change_pct"] = float(sc_params.get("mall_footfall_change_pct", 0.0))
        w["flight_disruption_pct"] = float(sc_params.get("flight_disruption_pct", 0.0))
        w["freight_cost_change_pct"] = float(sc_params.get("freight_cost_change_pct", 0.0))
        w["insurance_cost_change_pct"] = float(sc_params.get("insurance_cost_change_pct", 0.0))
        w["material_cost_change_pct"] = float(sc_params.get("material_cost_change_pct", 0.0))
        w["delivery_delay_weeks"] = float(sc_params.get("delivery_delay_weeks", 0.0))
        w["store_closure_risk_pct"] = float(sc_params.get("store_closure_risk_pct", 0.0))
        w["recovery_rebound_pct"] = float(sc_params.get("recovery_rebound_pct", 0.0))

        tourist_share = w["tourist_demand_share"].to_numpy(dtype=float)
        vip_share = w["local_vip_share"].to_numpy(dtype=float)

        demand_mult = np.clip(
            1.0
            + w["sales_shock_pct"].to_numpy(dtype=float)
            + (w["tourism_change_pct"].to_numpy(dtype=float) * tourist_share * 0.65)
            + (w["mall_footfall_change_pct"].to_numpy(dtype=float) * vip_share * 0.45)
            - (w["store_closure_risk_pct"].to_numpy(dtype=float) * 0.50),
            0.20,
            1.35,
        )

        landed_mult = (
            1.0
            + (w["freight_cost_change_pct"].to_numpy(dtype=float) * 0.45)
            + (w["insurance_cost_change_pct"].to_numpy(dtype=float) * 0.20)
            + (w["material_cost_change_pct"].to_numpy(dtype=float) * 0.35)
        )

        w["scenario_demand_multiplier"] = np.round(demand_mult, 4)
        w["landed_cost_multiplier"] = np.round(landed_mult, 4)
        w["forecast_sales_units"] = np.maximum(
            1.0, np.round(w["forecast_sales_units"].to_numpy(dtype=float) * demand_mult)
        )
        w["unit_cost_aed"] = np.round(w["unit_cost_aed"].to_numpy(dtype=float) * landed_mult, 2)

        is_core_vip = w["lifecycle_tier"].isin(["Core_Permanent", "Scarce_Icon"]) & (vip_share >= 0.45)
        is_tourist_seasonal = (w["lifecycle_tier"] == "Seasonal") & (tourist_share >= 0.45)

        if sc_name == "base_case":
            buying_mult = np.ones(len(w), dtype=float)
            actions = np.array(["Execute_Baseline"] * len(w), dtype=object)
        else:
            buying_mult = np.where(
                is_core_vip,
                protect_mult,
                np.where(is_tourist_seasonal, pause_mult, reduce_mult),
            )
            actions = np.where(
                is_core_vip,
                "Protect_Core_VIP",
                np.where(
                    is_tourist_seasonal,
                    "Pause_Tourist_Seasonal",
                    np.where(
                        w["delivery_delay_weeks"].to_numpy(dtype=float) >= 2.0,
                        "Extend_Safety_And_Expedite",
                        "Reduce_NonCore_And_Redirect",
                    ),
                ),
            )

        w["proposed_buying_units"] = np.maximum(
            0.0, np.round(w["proposed_buying_units"].to_numpy(dtype=float) * buying_mult, 1)
        )
        w["resilience_action"] = actions

        # Re-run rolling 12-month OTB under each scenario's demand, cost, buying & delay settings
        w = compute_rolling_otb(
            w,
            planning_rules=rules,
            gulf_localization=gulf,
            project_root=root,
        )

        # Financial & risk impacts
        sales_u = w["forecast_sales_units"].to_numpy(dtype=float)
        unit_c = w["unit_cost_aed"].to_numpy(dtype=float)
        retail_p = w["retail_price_aed"].to_numpy(dtype=float)
        proj_close_u = w["projected_closing_stock_units"].to_numpy(dtype=float)
        target_close_u = w["planned_closing_stock_units"].to_numpy(dtype=float)
        rec_u = w["incoming_receipts_units"].to_numpy(dtype=float)
        intake_u = w["supply_constrained_intake_units"].to_numpy(dtype=float)
        age_d = w["inventory_age_days"].to_numpy(dtype=float)
        md_u = w["planned_markdown_units"].to_numpy(dtype=float)
        rebound_pct = w["recovery_rebound_pct"].to_numpy(dtype=float)

        net_sales_aed = sales_u * retail_p
        cogs_aed = sales_u * unit_c
        gross_margin_aed = net_sales_aed - cogs_aed
        avg_inv_cost_aed = ((w["rolling_opening_stock_units"].to_numpy(dtype=float) + proj_close_u) / 2.0) * unit_c

        allow_md = w["lifecycle_tier"].map(
            lambda t: bool((tier_prot.get(t) or {}).get("allow_markdown_in_shock", True))
        ).to_numpy(dtype=bool)

        excess_units = np.maximum(0.0, proj_close_u - target_close_u)
        unmet_demand_units = np.maximum(0.0, sales_u - rec_u)
        base_unit_cost = clean_base["unit_cost_aed"].to_numpy(dtype=float)

        w["net_sales_aed"] = np.round(net_sales_aed, 2)
        w["cogs_aed"] = np.round(cogs_aed, 2)
        w["gross_margin_aed"] = np.round(gross_margin_aed, 2)
        w["avg_inventory_cost_aed"] = np.round(avg_inv_cost_aed, 2)
        w["gmroi"] = np.round(gross_margin_aed / np.maximum(1.0, avg_inv_cost_aed), 4)
        w["inventory_turnover"] = np.round(cogs_aed / np.maximum(1.0, avg_inv_cost_aed), 4)

        w["inventory_value_at_risk_aed"] = np.round(excess_units * unit_c, 2)
        w["redirectable_stock_units"] = np.round(excess_units * redirect_share, 1)
        w["supply_delay_exposure_aed"] = np.round(unmet_demand_units * retail_p, 2)
        w["cost_inflation_impact_aed"] = np.round(
            np.maximum(0.0, unit_c - base_unit_cost) * np.maximum(1.0, intake_u),
            2,
        )

        md_rate_factor = np.where(
            ~allow_md,
            0.0,
            np.where(age_d >= aged_days, 0.25, np.where(age_d >= slow_days, 0.10, 0.03)),
        )
        w["markdown_exposure_aed"] = np.round(
            (proj_close_u * retail_p * md_rate_factor) + (md_u * retail_p * 0.50),
            2,
        )
        w["weekly_carrying_cost_aed"] = np.round(proj_close_u * unit_c * carrying_rate, 2)

        recovery_units = np.maximum(
            0.0,
            (target_close_u * (1.0 + rebound_pct)) - proj_close_u,
        )
        w["recovery_units_needed"] = np.round(recovery_units, 1)
        w["recovery_capital_aed"] = np.round(recovery_units * unit_c, 2)

        frames.append(w)

    combined = pd.concat(frames, ignore_index=True)

    # Compute scenario sales variance and margin-at-risk relative to base_case
    base_slice = combined[combined["scenario_name"] == "base_case"]
    base_sales_map = (
        base_slice.groupby(["month_index", "store_id", "sku_id"])["net_sales_aed"].sum().to_dict()
    )
    base_gm_map = (
        base_slice.groupby(["month_index", "store_id", "sku_id"])["gross_margin_aed"].sum().to_dict()
    )

    row_keys = list(
        zip(
            combined["month_index"].tolist(),
            combined["store_id"].tolist(),
            combined["sku_id"].tolist(),
        )
    )
    ref_sales = np.array([base_sales_map.get(k, 0.0) for k in row_keys], dtype=float)
    ref_gm = np.array([base_gm_map.get(k, 0.0) for k in row_keys], dtype=float)

    combined["scenario_sales_variance_aed"] = np.round(
        combined["net_sales_aed"].to_numpy(dtype=float) - ref_sales, 2
    )
    combined["margin_at_risk_aed"] = np.round(
        np.maximum(0.0, ref_gm - combined["gross_margin_aed"].to_numpy(dtype=float)), 2
    )

    return combined


def run_scenario_pipeline(
    project_root: Optional[Path] = None,
    save_parquet: bool = True,
    load_duckdb: bool = True,
) -> pd.DataFrame:
    """Load baseline planning table, simulate all 4 scenarios, and persist to Parquet/DuckDB."""
    root = project_root or get_project_root()
    paths = load_env_config(root)
    cfgs = load_all_configs(root)

    proc_dir = Path(paths["processed_dir"])
    with duckdb_connection(db_path=paths["db_path"], read_only=False) as conn:
        tables = {row[0] for row in conn.execute("SHOW TABLES").fetchall()}
        if "fact_planning" in tables:
            base_df = conn.execute("SELECT * FROM fact_planning").df()
        elif (proc_dir / "fact_planning.parquet").exists():
            base_df = pd.read_parquet(proc_dir / "fact_planning.parquet")
        else:
            raise RuntimeError("fact_planning not found. Run data_generator.py first.")

        scenario_df = apply_four_scenarios(
            base_df=base_df,
            scenarios_cfg=cfgs["geopolitical_scenarios"],
            planning_rules=cfgs["planning_rules"],
            gulf_localization=cfgs["gulf_localization"],
            project_root=root,
        )

        if save_parquet:
            scenario_df.to_parquet(proc_dir / "four_scenarios_otb.parquet", index=False)

        if load_duckdb:
            conn.register("tmp_scenarios", scenario_df)
            conn.execute("CREATE OR REPLACE TABLE fact_scenarios AS SELECT * FROM tmp_scenarios;")
            conn.unregister("tmp_scenarios")

    return scenario_df


if __name__ == "__main__":
    res = run_scenario_pipeline(save_parquet=True, load_duckdb=True)
    print(f"fact_scenarios: {len(res):,} rows across {res['scenario_name'].nunique()} scenarios")
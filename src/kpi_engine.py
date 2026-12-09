"""Calculation and aggregation of all 21 OTB, margin, inventory & resilience KPIs."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

import numpy as np
import pandas as pd

from src.db import duckdb_connection, get_project_root, load_all_configs, load_env_config

KPI_DEFINITIONS: List[Dict[str, str]] = [
    {"id": "KPI_01", "name": "OTB", "unit": "AED", "formula": "Planned closing stock + planned sales + planned markdowns - opening stock - on-order stock"},
    {"id": "KPI_02", "name": "OTB variance", "unit": "AED", "formula": "Actual / constrained buying minus available OTB"},
    {"id": "KPI_03", "name": "Planned closing stock", "unit": "AED", "formula": "Target inventory value at period end"},
    {"id": "KPI_04", "name": "Supply-constrained intake", "unit": "AED", "formula": "Buying plan limited by production capacity, materials, and lead time"},
    {"id": "KPI_05", "name": "Receipt coverage", "unit": "ratio", "formula": "Incoming receipts divided by forecast demand"},
    {"id": "KPI_06", "name": "Forward cover", "unit": "weeks", "formula": "Projected future inventory divided by forecast future demand (in weeks)"},
    {"id": "KPI_07", "name": "Stock-to-sales ratio", "unit": "ratio", "formula": "Inventory retail value divided by sales retail value"},
    {"id": "KPI_08", "name": "Inventory turnover", "unit": "turns", "formula": "Cost of goods sold divided by average inventory cost"},
    {"id": "KPI_09", "name": "Gross margin %", "unit": "pct", "formula": "Gross profit divided by net sales"},
    {"id": "KPI_10", "name": "GMROI", "unit": "ratio", "formula": "Gross margin divided by average inventory cost"},
    {"id": "KPI_11", "name": "Markdown rate", "unit": "pct", "formula": "Markdown retail value divided by original retail value"},
    {"id": "KPI_12", "name": "Sell-through rate", "unit": "pct", "formula": "Units sold divided by units received plus opening stock"},
    {"id": "KPI_13", "name": "Local assortment fit", "unit": "pct", "formula": "Sales-weighted share aligned with Gulf store demand and client profile"},
    {"id": "KPI_14", "name": "Scenario sales variance", "unit": "AED", "formula": "Scenario net sales minus Base Case net sales"},
    {"id": "KPI_15", "name": "Margin-at-risk", "unit": "AED", "formula": "Gross-margin loss vs. Base Case under downside or shock scenario"},
    {"id": "KPI_16", "name": "Inventory value at risk", "unit": "AED", "formula": "Excess inventory cost created by lower sales or over-intake"},
    {"id": "KPI_17", "name": "OTB flexibility", "unit": "AED", "formula": "Uncommitted buying capacity reserve available for reallocation"},
    {"id": "KPI_18", "name": "Supply-delay exposure", "unit": "AED", "formula": "Demand at retail value at risk from late or disrupted deliveries"},
    {"id": "KPI_19", "name": "Cost-inflation impact", "unit": "AED", "formula": "Freight, insurance, material, and FX cost increase on intake"},
    {"id": "KPI_20", "name": "Markdown exposure", "unit": "AED", "formula": "Potential markdown value if slow or aged stock cannot be sold"},
    {"id": "KPI_21", "name": "Recovery capital requirement", "unit": "AED", "formula": "Inventory and buying investment needed to restore availability and rebound"},
]


def _safe_div(num: float, den: float, default: float = 0.0) -> float:
    if den is None or np.isnan(den) or abs(float(den)) < 1e-9:
        return default
    return float(num) / float(den)


def _enrich_row_economics(
    df: pd.DataFrame,
    planning_rules: Optional[Dict[str, Any]] = None,
    gulf_localization: Optional[Dict[str, Any]] = None,
) -> pd.DataFrame:
    """Ensure required monetary, cover, variance, and risk columns exist on input rows."""
    w = df.copy()
    rules = planning_rules or {}
    gulf = gulf_localization or {}

    flex_pct = float(rules.get("supply_constraints", {}).get("otb_flexibility_reserve_pct", 0.12))
    slow_days = float(rules.get("commercial_guardrails", {}).get("slow_moving_age_days", 90))
    aged_days = float(rules.get("commercial_guardrails", {}).get("aged_stock_age_days", 180))
    tier_prot = gulf.get("tier_protection", {})

    sales_u = w.get("forecast_sales_units", pd.Series(0.0, index=w.index)).to_numpy(dtype=float)
    actual_u = w.get("actual_sales_units", pd.Series(sales_u, index=w.index)).to_numpy(dtype=float)
    open_u = w.get("rolling_opening_stock_units", w.get("opening_stock_units", pd.Series(0.0, index=w.index))).to_numpy(dtype=float)
    on_order_u = w.get("on_order_units", pd.Series(0.0, index=w.index)).to_numpy(dtype=float)
    md_u = w.get("planned_markdown_units", pd.Series(0.0, index=w.index)).to_numpy(dtype=float)
    target_close_u = w.get("planned_closing_stock_units", pd.Series(0.0, index=w.index)).to_numpy(dtype=float)
    proj_close_u = w.get("projected_closing_stock_units", pd.Series(target_close_u, index=w.index)).to_numpy(dtype=float)
    rec_u = w.get("incoming_receipts_units", pd.Series(on_order_u, index=w.index)).to_numpy(dtype=float)

    unit_c = w.get("unit_cost_aed", pd.Series(0.0, index=w.index)).to_numpy(dtype=float)
    retail_p = w.get("retail_price_aed", pd.Series(0.0, index=w.index)).to_numpy(dtype=float)

    if "open_to_buy_units" not in w.columns:
        w["open_to_buy_units"] = np.maximum(0.0, target_close_u + sales_u + md_u - open_u - on_order_u)
    otb_u = w["open_to_buy_units"].to_numpy(dtype=float)

    if "supply_constrained_intake_units" not in w.columns:
        cap_u = w.get("store_capacity_cap_units", pd.Series(otb_u, index=w.index)).to_numpy(dtype=float)
        mat_u = w.get("material_available_units", pd.Series(otb_u, index=w.index)).to_numpy(dtype=float)
        prop_u = w.get("proposed_buying_units", pd.Series(otb_u, index=w.index)).to_numpy(dtype=float)
        w["supply_constrained_intake_units"] = np.minimum(np.minimum(prop_u, cap_u), mat_u)
    intake_u = w["supply_constrained_intake_units"].to_numpy(dtype=float)

    if "otb_cost_aed" not in w.columns:
        w["otb_cost_aed"] = np.round(otb_u * unit_c, 2)
    if "supply_constrained_intake_cost_aed" not in w.columns:
        w["supply_constrained_intake_cost_aed"] = np.round(intake_u * unit_c, 2)
    if "planned_closing_stock_cost_aed" not in w.columns:
        w["planned_closing_stock_cost_aed"] = np.round(target_close_u * unit_c, 2)
    if "projected_closing_stock_retail_aed" not in w.columns:
        w["projected_closing_stock_retail_aed"] = np.round(proj_close_u * retail_p, 2)
    if "net_sales_aed" not in w.columns:
        w["net_sales_aed"] = np.round(sales_u * retail_p, 2)
    if "cogs_aed" not in w.columns:
        w["cogs_aed"] = np.round(sales_u * unit_c, 2)
    if "gross_margin_aed" not in w.columns:
        w["gross_margin_aed"] = np.round(w["net_sales_aed"].to_numpy(dtype=float) - w["cogs_aed"].to_numpy(dtype=float), 2)
    if "avg_inventory_cost_aed" not in w.columns:
        w["avg_inventory_cost_aed"] = np.round(((open_u + proj_close_u) / 2.0) * unit_c, 2)
    if "planned_markdown_retail_aed" not in w.columns:
        w["planned_markdown_retail_aed"] = np.round(md_u * retail_p, 2)
    if "original_retail_value_aed" not in w.columns:
        w["original_retail_value_aed"] = np.round((sales_u + md_u) * retail_p, 2)
    if "units_received_pool" not in w.columns:
        w["units_received_pool"] = np.round(open_u + rec_u, 2)
    if "actual_sold_units_for_st" not in w.columns:
        w["actual_sold_units_for_st"] = np.round(np.minimum(actual_u, np.maximum(1.0, open_u + rec_u)), 2)

    if "forward_cover_weeks" not in w.columns:
        w["forward_cover_weeks"] = np.round((proj_close_u / np.maximum(1.0, sales_u)) * 4.33, 2)
    if "otb_flexibility_cost_aed" not in w.columns:
        w["otb_flexibility_cost_aed"] = np.round(otb_u * flex_pct * unit_c, 2)
    if "inventory_value_at_risk_aed" not in w.columns:
        w["inventory_value_at_risk_aed"] = np.round(np.maximum(0.0, proj_close_u - target_close_u) * unit_c, 2)
    if "supply_delay_exposure_aed" not in w.columns:
        w["supply_delay_exposure_aed"] = np.round(np.maximum(0.0, sales_u - rec_u) * retail_p, 2)
    if "cost_inflation_impact_aed" not in w.columns:
        base_c = w.get("base_unit_cost_aed", pd.Series(unit_c, index=w.index)).to_numpy(dtype=float)
        w["cost_inflation_impact_aed"] = np.round(np.maximum(0.0, unit_c - base_c) * np.maximum(1.0, intake_u), 2)
    if "markdown_exposure_aed" not in w.columns:
        age_d = w.get("inventory_age_days", pd.Series(60.0, index=w.index)).to_numpy(dtype=float)
        allow_md = (
            w["lifecycle_tier"]
            .map(lambda t: bool((tier_prot.get(t) or {}).get("allow_markdown_in_shock", True)))
            .to_numpy(dtype=bool)
            if "lifecycle_tier" in w.columns
            else np.ones(len(w), dtype=bool)
        )
        md_factor = np.where(~allow_md, 0.0, np.where(age_d >= aged_days, 0.25, np.where(age_d >= slow_days, 0.10, 0.03)))
        w["markdown_exposure_aed"] = np.round((proj_close_u * retail_p * md_factor) + (md_u * retail_p * 0.50), 2)
    if "recovery_capital_aed" not in w.columns:
        rebound_pct = w.get("recovery_rebound_pct", pd.Series(0.0, index=w.index)).to_numpy(dtype=float)
        rec_units = np.maximum(0.0, (target_close_u * (1.0 + rebound_pct)) - proj_close_u)
        w["recovery_capital_aed"] = np.round(rec_units * unit_c, 2)

    if "local_assortment_fit_score" not in w.columns:
        w["local_assortment_fit_score"] = 0.88
    w["weighted_fit_numerator"] = w["local_assortment_fit_score"].to_numpy(dtype=float) * w["net_sales_aed"].to_numpy(dtype=float)

    return w


def _aggregate_group_kpis(
    grp_df: pd.DataFrame,
    base_sales_total: Optional[float] = None,
    base_gm_total: Optional[float] = None,
) -> Dict[str, Any]:
    """Compute the 21 KPI values for a single slice or scenario group."""
    otb_aed = float(grp_df["otb_cost_aed"].sum())
    constrained_aed = float(grp_df["supply_constrained_intake_cost_aed"].sum())
    closing_cost_aed = float(grp_df["planned_closing_stock_cost_aed"].sum())
    closing_retail_aed = float(grp_df["projected_closing_stock_retail_aed"].sum())
    sales_aed = float(grp_df["net_sales_aed"].sum())
    cogs_aed = float(grp_df["cogs_aed"].sum())
    gm_aed = float(grp_df["gross_margin_aed"].sum())
    avg_inv_cost_aed = float(grp_df["avg_inventory_cost_aed"].sum())
    md_retail_aed = float(grp_df["planned_markdown_retail_aed"].sum())
    orig_retail_aed = float(grp_df["original_retail_value_aed"].sum())

    receipts_u = float(grp_df["incoming_receipts_units"].sum())
    demand_u = float(grp_df["forecast_sales_units"].sum())
    sold_st_u = float(grp_df["actual_sold_units_for_st"].sum())
    rec_pool_u = float(grp_df["units_received_pool"].sum())
    fit_num = float(grp_df["weighted_fit_numerator"].sum())

    ref_sales = sales_aed if base_sales_total is None else float(base_sales_total)
    ref_gm = gm_aed if base_gm_total is None else float(base_gm_total)

    return {
        "kpi_01_otb_aed": round(otb_aed, 2),
        "kpi_02_otb_variance_aed": round(constrained_aed - otb_aed, 2),
        "kpi_03_planned_closing_stock_aed": round(closing_cost_aed, 2),
        "kpi_04_supply_constrained_intake_aed": round(constrained_aed, 2),
        "kpi_05_receipt_coverage": round(_safe_div(receipts_u, demand_u, 0.0), 4),
        "kpi_06_forward_cover_weeks": round(float(grp_df["forward_cover_weeks"].mean()), 2),
        "kpi_07_stock_to_sales_ratio": round(_safe_div(closing_retail_aed, sales_aed, 0.0), 4),
        "kpi_08_inventory_turnover": round(_safe_div(cogs_aed, avg_inv_cost_aed, 0.0), 4),
        "kpi_09_gross_margin_pct": round(_safe_div(gm_aed, sales_aed, 0.0), 4),
        "kpi_10_gmroi": round(_safe_div(gm_aed, avg_inv_cost_aed, 0.0), 4),
        "kpi_11_markdown_rate": round(_safe_div(md_retail_aed, orig_retail_aed, 0.0), 4),
        "kpi_12_sell_through_rate": round(_safe_div(sold_st_u, rec_pool_u, 0.0), 4),
        "kpi_13_local_assortment_fit": round(_safe_div(fit_num, sales_aed, 0.0), 4),
        "kpi_14_scenario_sales_variance_aed": round(sales_aed - ref_sales, 2),
        "kpi_15_margin_at_risk_aed": round(max(0.0, ref_gm - gm_aed), 2),
        "kpi_16_inventory_value_at_risk_aed": round(float(grp_df["inventory_value_at_risk_aed"].sum()), 2),
        "kpi_17_otb_flexibility_aed": round(float(grp_df["otb_flexibility_cost_aed"].sum()), 2),
        "kpi_18_supply_delay_exposure_aed": round(float(grp_df["supply_delay_exposure_aed"].sum()), 2),
        "kpi_19_cost_inflation_impact_aed": round(float(grp_df["cost_inflation_impact_aed"].sum()), 2),
        "kpi_20_markdown_exposure_aed": round(float(grp_df["markdown_exposure_aed"].sum()), 2),
        "kpi_21_recovery_capital_requirement_aed": round(float(grp_df["recovery_capital_aed"].sum()), 2),
    }


def compute_kpis_by_dimensions(
    df: pd.DataFrame,
    group_cols: Optional[Sequence[str]] = None,
    planning_rules: Optional[Dict[str, Any]] = None,
    gulf_localization: Optional[Dict[str, Any]] = None,
    project_root: Optional[Path] = None,
) -> pd.DataFrame:
    """Compute all 21 KPIs grouped by specified dimensions (defaults to scenario_name)."""
    if df.empty:
        return pd.DataFrame()

    root = project_root or get_project_root()
    cfgs = load_all_configs(root) if (planning_rules is None or gulf_localization is None) else {}
    rules = planning_rules or cfgs["planning_rules"]
    gulf = gulf_localization or cfgs["gulf_localization"]

    enriched = _enrich_row_economics(df, planning_rules=rules, gulf_localization=gulf)

    dims = [c for c in (group_cols or ["scenario_name"]) if c in enriched.columns]
    if not dims:
        enriched["_all"] = "ALL"
        dims = ["_all"]

    base_sales_total: Optional[float] = None
    base_gm_total: Optional[float] = None
    if "scenario_name" in enriched.columns and (enriched["scenario_name"] == "base_case").any():
        base_slice = enriched[enriched["scenario_name"] == "base_case"]
        base_sales_total = float(base_slice["net_sales_aed"].sum())
        base_gm_total = float(base_slice["gross_margin_aed"].sum())

    records: List[Dict[str, Any]] = []
    for keys, sub_df in enriched.groupby(dims, dropna=False, sort=False):
        key_tuple = keys if isinstance(keys, tuple) else (keys,)
        row_dict: Dict[str, Any] = {col: val for col, val in zip(dims, key_tuple)}

        sc_val = row_dict.get("scenario_name")
        if sc_val and "scenario_name" in enriched.columns and (enriched["scenario_name"] == "base_case").any():
            sc_base = enriched[enriched["scenario_name"] == "base_case"]
            match_cols = [c for c in dims if c != "scenario_name" and c in sc_base.columns]
            if match_cols:
                mask = pd.Series(True, index=sc_base.index)
                for mc in match_cols:
                    mask &= sc_base[mc].astype(str) == str(row_dict[mc])
                sub_base = sc_base[mask]
                s_ref = float(sub_base["net_sales_aed"].sum()) if not sub_base.empty else base_sales_total
                g_ref = float(sub_base["gross_margin_aed"].sum()) if not sub_base.empty else base_gm_total
            else:
                s_ref, g_ref = base_sales_total, base_gm_total
        else:
            s_ref, g_ref = base_sales_total, base_gm_total

        row_dict.update(_aggregate_group_kpis(sub_df, base_sales_total=s_ref, base_gm_total=g_ref))
        records.append(row_dict)

    out = pd.DataFrame(records)
    if "_all" in out.columns:
        out = out.drop(columns=["_all"])
    return out


def get_kpi_catalog_df() -> pd.DataFrame:
    """Return a clean reference table of all 21 KPIs, units, and formulas."""
    return pd.DataFrame(KPI_DEFINITIONS)


def run_kpi_pipeline(
    project_root: Optional[Path] = None,
    save_parquet: bool = True,
    load_duckdb: bool = True,
) -> Dict[str, pd.DataFrame]:
    """Compute scenario KPIs and monthly/category/store-group KPIs, saving to Parquet & DuckDB."""
    root = project_root or get_project_root()
    paths = load_env_config(root)
    cfgs = load_all_configs(root)

    proc_dir = Path(paths["processed_dir"])
    with duckdb_connection(db_path=paths["db_path"], read_only=False) as conn:
        tables = {row[0] for row in conn.execute("SHOW TABLES").fetchall()}
        if "fact_scenarios" in tables:
            src_df = conn.execute("SELECT * FROM fact_scenarios").df()
        elif (proc_dir / "four_scenarios_otb.parquet").exists():
            src_df = pd.read_parquet(proc_dir / "four_scenarios_otb.parquet")
        elif (proc_dir / "fact_scenarios.parquet").exists():
            src_df = pd.read_parquet(proc_dir / "fact_scenarios.parquet")
        else:
            raise RuntimeError("No scenario dataset found. Run data_generator.py and scenario_engine.py first.")

        scenario_kpis = compute_kpis_by_dimensions(
            src_df,
            group_cols=["scenario_name"],
            planning_rules=cfgs["planning_rules"],
            gulf_localization=cfgs["gulf_localization"],
            project_root=root,
        )
        monthly_category_kpis = compute_kpis_by_dimensions(
            src_df,
            group_cols=["scenario_name", "month_index", "period_month", "store_group", "metier", "lifecycle_tier"],
            planning_rules=cfgs["planning_rules"],
            gulf_localization=cfgs["gulf_localization"],
            project_root=root,
        )

        marts: Dict[str, pd.DataFrame] = {
            "kpi_scenario_summary_21": scenario_kpis,
            "kpi_monthly_category_21": monthly_category_kpis,
        }

        if save_parquet:
            for name, df_mart in marts.items():
                df_mart.to_parquet(proc_dir / f"{name}.parquet", index=False)

        if load_duckdb:
            for name, df_mart in marts.items():
                conn.register("tmp_kpi", df_mart)
                conn.execute(f"CREATE OR REPLACE TABLE {name} AS SELECT * FROM tmp_kpi;")
                conn.unregister("tmp_kpi")

    return marts


if __name__ == "__main__":
    results = run_kpi_pipeline(save_parquet=True, load_duckdb=True)
    for k_name, k_df in results.items():
        print(f"{k_name}: {len(k_df):,} rows x {len(k_df.columns)} cols")
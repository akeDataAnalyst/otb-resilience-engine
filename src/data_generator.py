"""Deterministic synthetic generator for GCC luxury OTB, supply & geopolitical shocks."""

from __future__ import annotations

from pathlib import Path
from typing import Dict, Optional

import numpy as np
import pandas as pd

from src.db import duckdb_connection, get_project_root, load_all_configs, load_env_config


def _build_calendar(start_month: str = "2026-01-01", months: int = 12) -> pd.DataFrame:
    """Create a 12-month planning calendar with Gulf Ramadan/Eid and climate flags."""
    dates = pd.date_range(start=start_month, periods=months, freq="MS")
    rows = []
    for idx, dt in enumerate(dates, start=1):
        m = int(dt.month)
        # Simulated Ramadan/Eid peak window in Q1/Q2 of the planning horizon
        is_ramadan_eid = m in (2, 3)
        is_peak_tourism = m in (11, 12, 1, 2)
        is_hot_season = m in (5, 6, 7, 8, 9)
        rows.append(
            {
                "month_index": idx,
                "period_month": dt.strftime("%Y-%m"),
                "month_start": dt.date(),
                "calendar_month": m,
                "quarter": f"Q{(m - 1) // 3 + 1}",
                "is_ramadan_eid": is_ramadan_eid,
                "is_peak_tourism": is_peak_tourism,
                "is_hot_season": is_hot_season,
            }
        )
    return pd.DataFrame(rows)


def _build_stores(gulf_cfg: Dict) -> pd.DataFrame:
    """Build store master rows from gulf_localization.yaml."""
    store_groups = gulf_cfg.get("store_groups", {})
    rows = []
    for group_name, grp in store_groups.items():
        customs_days = int(grp.get("cross_border_customs_days", 0))
        tourist_share = float(grp.get("tourist_demand_share", 0.35))
        vip_share = float(grp.get("local_vip_share", 0.65))
        fit_target = float(grp.get("local_assortment_fit_target", 0.90))
        for store_name in grp.get("stores", []):
            is_uae = store_name in ("Dubai Mall", "Mall of the Emirates", "Abu Dhabi")
            country = "UAE" if is_uae else store_name
            store_tier = "Flagship_Tier1" if store_name in ("Dubai Mall", "Mall of the Emirates") else "Tier2_Boutique"
            capacity_units = 2400 if store_tier == "Flagship_Tier1" else 1400
            rows.append(
                {
                    "store_id": store_name.upper().replace(" ", "_"),
                    "store_name": store_name,
                    "country": country,
                    "store_group": group_name,
                    "store_tier": store_tier,
                    "is_cross_border": not is_uae,
                    "customs_clearance_days": customs_days,
                    "tourist_demand_share": tourist_share,
                    "local_vip_share": vip_share,
                    "local_assortment_fit_target": fit_target,
                    "stockroom_capacity_units": capacity_units,
                }
            )
    return pd.DataFrame(rows)


def _build_products() -> pd.DataFrame:
    """Build product catalog across core metiers, families, and lifecycle tiers."""
    catalog = [
        ("LG-BIR-01", "Leather_Goods", "Signature_Totes", "Scarce_Icon", 14500.0, 29500.0, 14, 180.0),
        ("LG-SLG-02", "Leather_Goods", "Small_Leather", "Core_Permanent", 2400.0, 5600.0, 10, 420.0),
        ("SLK-CAR-03", "Silk_Textiles", "Carre_Scarves", "Seasonal", 1150.0, 2850.0, 8, 600.0),
        ("SLK-SHW-04", "Silk_Textiles", "Cashmere_Shawls", "Core_Permanent", 2900.0, 6800.0, 9, 320.0),
        ("RTW-JCK-05", "RTW_Fashion", "Outerwear_Jackets", "Seasonal", 5200.0, 12400.0, 11, 220.0),
        ("RTW-TRS-06", "RTW_Fashion", "Resort_Separates", "Seasonal", 2600.0, 6200.0, 8, 380.0),
        ("WTC-MEC-07", "Watches_Jewelry", "Fine_Timepieces", "Scarce_Icon", 22000.0, 46000.0, 16, 110.0),
        ("PRF-EAU-08", "Perfume_Beauty", "Haute_Parfumerie", "Core_Permanent", 680.0, 1680.0, 6, 750.0),
    ]
    cols = [
        "sku_id",
        "metier",
        "product_family",
        "lifecycle_tier",
        "base_unit_cost_aed",
        "base_retail_price_aed",
        "supplier_lead_time_wks",
        "monthly_capacity_units",
    ]
    return pd.DataFrame(catalog, columns=cols)


def generate_all_domains(
    project_root: Optional[Path] = None,
    seed: int = 42,
    save_parquet: bool = True,
    load_duckdb: bool = True,
) -> Dict[str, pd.DataFrame]:
    """Generate raw/processed planning domain tables, save Parquet, and load DuckDB."""
    rng = np.random.default_rng(seed)
    root = project_root or get_project_root()
    paths = load_env_config(root)
    cfgs = load_all_configs(root)

    rules = cfgs["planning_rules"]
    gulf = cfgs["gulf_localization"]
    scenarios_cfg = cfgs["geopolitical_scenarios"].get("scenarios", {})

    horizon_months = int(rules.get("planning_horizon", {}).get("rolling_months", 12))
    fx_ref = rules.get("planning_horizon", {}).get("fx_reference_pairs", {})
    eur_aed = float(fx_ref.get("EUR_AED", 4.02))
    usd_aed = float(fx_ref.get("USD_AED", 3.6725))

    dim_calendar = _build_calendar(start_month="2026-01-01", months=horizon_months)
    dim_store = _build_stores(gulf)
    dim_product = _build_products()

    ramadan_map = gulf.get("seasonality_and_climate", {}).get("ramadan_eid_uplift", {})
    hot_map = gulf.get("seasonality_and_climate", {}).get("hot_weather_multiplier", {})
    peak_tourism_mult = float(
        gulf.get("seasonality_and_climate", {}).get("peak_tourism_multiplier", 1.18)
    )

    grid = (
        dim_calendar.assign(_k=1)
        .merge(dim_store.assign(_k=1), on="_k")
        .merge(dim_product.assign(_k=1), on="_k")
        .drop(columns=["_k"])
    )

    n = len(grid)
    metiers = grid["metier"].to_numpy()
    tiers = grid["lifecycle_tier"].to_numpy()
    is_ramadan = grid["is_ramadan_eid"].to_numpy()
    is_tourism = grid["is_peak_tourism"].to_numpy()
    is_hot = grid["is_hot_season"].to_numpy()
    tourist_share = grid["tourist_demand_share"].to_numpy()
    vip_share = grid["local_vip_share"].to_numpy()

    seasonal_mult = np.ones(n, dtype=float)
    for i in range(n):
        m_name = metiers[i]
        if is_ramadan[i]:
            seasonal_mult[i] *= float(ramadan_map.get(m_name, 1.10))
        if is_tourism[i]:
            seasonal_mult[i] *= 1.0 + tourist_share[i] * (peak_tourism_mult - 1.0)
        if is_hot[i]:
            seasonal_mult[i] *= float(hot_map.get(m_name, 1.0))

    base_monthly_units = np.where(
        tiers == "Scarce_Icon",
        rng.integers(12, 32, size=n),
        np.where(tiers == "Core_Permanent", rng.integers(45, 110, size=n), rng.integers(30, 85, size=n)),
    )
    forecast_sales_units = np.maximum(4, np.round(base_monthly_units * seasonal_mult)).astype(int)
    actual_sales_units = np.maximum(
        2, np.round(forecast_sales_units * rng.normal(loc=0.98, scale=0.07, size=n))
    ).astype(int)

    unit_cost = grid["base_unit_cost_aed"].to_numpy(dtype=float)
    retail_price = grid["base_retail_price_aed"].to_numpy(dtype=float)

    opening_stock_units = np.maximum(
        5, np.round(forecast_sales_units * rng.uniform(1.4, 2.8, size=n))
    ).astype(int)
    on_order_units = np.maximum(
        0, np.round(forecast_sales_units * rng.uniform(0.5, 1.5, size=n))
    ).astype(int)
    planned_markdown_units = np.where(
        tiers == "Seasonal",
        np.round(forecast_sales_units * rng.uniform(0.04, 0.12, size=n)),
        np.round(forecast_sales_units * rng.uniform(0.00, 0.02, size=n)),
    ).astype(int)
    planned_closing_stock_units = np.maximum(
        5, np.round(forecast_sales_units * rng.uniform(1.5, 2.5, size=n))
    ).astype(int)
    proposed_buying_units = np.maximum(
        0,
        planned_closing_stock_units
        + forecast_sales_units
        + planned_markdown_units
        - opening_stock_units
        - on_order_units,
    ).astype(int)

    cap_cap = float(rules.get("supply_constraints", {}).get("default_capacity_utilization_cap", 0.90))
    monthly_cap_per_store = np.maximum(
        5, np.round((grid["monthly_capacity_units"].to_numpy(dtype=float) * cap_cap) / len(dim_store))
    ).astype(int)
    material_avail_units = np.maximum(
        proposed_buying_units,
        np.round(proposed_buying_units * rng.uniform(0.85, 1.15, size=n)),
    ).astype(int)

    fact_planning = grid[
        [
            "month_index",
            "period_month",
            "month_start",
            "calendar_month",
            "quarter",
            "is_ramadan_eid",
            "is_peak_tourism",
            "is_hot_season",
            "store_id",
            "store_name",
            "country",
            "store_group",
            "store_tier",
            "is_cross_border",
            "customs_clearance_days",
            "tourist_demand_share",
            "local_vip_share",
            "local_assortment_fit_target",
            "stockroom_capacity_units",
            "sku_id",
            "metier",
            "product_family",
            "lifecycle_tier",
            "supplier_lead_time_wks",
            "monthly_capacity_units",
        ]
    ].copy()

    fact_planning["eur_aed_rate"] = np.round(eur_aed * rng.normal(1.0, 0.012, size=n), 4)
    fact_planning["usd_aed_rate"] = np.round(usd_aed * rng.normal(1.0, 0.005, size=n), 4)
    fact_planning["unit_cost_aed"] = np.round(unit_cost, 2)
    fact_planning["retail_price_aed"] = np.round(retail_price, 2)
    fact_planning["forecast_sales_units"] = forecast_sales_units
    fact_planning["actual_sales_units"] = actual_sales_units
    fact_planning["tourist_sales_units"] = np.round(actual_sales_units * tourist_share).astype(int)
    fact_planning["local_vip_sales_units"] = np.maximum(
        0, actual_sales_units - np.round(actual_sales_units * tourist_share).astype(int)
    )
    fact_planning["opening_stock_units"] = opening_stock_units
    fact_planning["on_order_units"] = on_order_units
    fact_planning["planned_markdown_units"] = planned_markdown_units
    fact_planning["planned_closing_stock_units"] = planned_closing_stock_units
    fact_planning["proposed_buying_units"] = proposed_buying_units
    fact_planning["store_capacity_cap_units"] = monthly_cap_per_store
    fact_planning["material_available_units"] = material_avail_units
    fact_planning["inventory_age_days"] = rng.integers(15, 310, size=n)
    fact_planning["local_assortment_fit_score"] = np.round(
        np.clip(vip_share * 0.6 + tourist_share * 0.4 + rng.normal(0.32, 0.05, size=n), 0.65, 0.99),
        3,
    )

    scenario_rows = []
    for sc_name, sc_params in scenarios_cfg.items():
        sc_copy = fact_planning.copy()
        sc_copy["scenario_name"] = sc_name
        for k, v in sc_params.items():
            if k != "description":
                sc_copy[k] = v
        scenario_rows.append(sc_copy)

    fact_scenarios = pd.concat(scenario_rows, ignore_index=True) if scenario_rows else fact_planning.copy()

    tables: Dict[str, pd.DataFrame] = {
        "dim_calendar": dim_calendar,
        "dim_store": dim_store,
        "dim_product": dim_product,
        "fact_planning": fact_planning,
        "fact_scenarios": fact_scenarios,
    }

    raw_dir = Path(paths["raw_dir"])
    proc_dir = Path(paths["processed_dir"])

    if save_parquet:
        for name, df in tables.items():
            target_dir = raw_dir if name.startswith("dim_") else proc_dir
            df.to_parquet(target_dir / f"{name}.parquet", index=False)

    if load_duckdb:
        with duckdb_connection(db_path=paths["db_path"], read_only=False) as conn:
            for name, df in tables.items():
                conn.register("tmp_df", df)
                conn.execute(f"CREATE OR REPLACE TABLE {name} AS SELECT * FROM tmp_df;")
                conn.unregister("tmp_df")

    return tables


if __name__ == "__main__":
    created = generate_all_domains(save_parquet=True, load_duckdb=True)
    for tbl_name, tbl_df in created.items():
        print(f"{tbl_name}: {len(tbl_df):,} rows x {len(tbl_df.columns)} cols")
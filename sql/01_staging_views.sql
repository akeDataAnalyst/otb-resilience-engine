-- Staged domain views for Project 3: OTB & Geopolitical Resilience Engine

CREATE OR REPLACE VIEW stg_calendar AS
SELECT
    CAST(month_index AS INTEGER) AS month_index,
    CAST(period_month AS VARCHAR) AS period_month,
    CAST(month_start AS DATE) AS month_start,
    CAST(calendar_month AS INTEGER) AS calendar_month,
    CAST(quarter AS VARCHAR) AS quarter,
    COALESCE(CAST(is_ramadan_eid AS BOOLEAN), FALSE) AS is_ramadan_eid,
    COALESCE(CAST(is_peak_tourism AS BOOLEAN), FALSE) AS is_peak_tourism,
    COALESCE(CAST(is_hot_season AS BOOLEAN), FALSE) AS is_hot_season
FROM dim_calendar;

CREATE OR REPLACE VIEW stg_stores AS
SELECT
    CAST(store_id AS VARCHAR) AS store_id,
    CAST(store_name AS VARCHAR) AS store_name,
    CAST(country AS VARCHAR) AS country,
    CAST(store_group AS VARCHAR) AS store_group,
    CAST(store_tier AS VARCHAR) AS store_tier,
    COALESCE(CAST(is_cross_border AS BOOLEAN), FALSE) AS is_cross_border,
    COALESCE(CAST(customs_clearance_days AS INTEGER), 0) AS customs_clearance_days,
    COALESCE(CAST(tourist_demand_share AS DOUBLE), 0.0) AS tourist_demand_share,
    COALESCE(CAST(local_vip_share AS DOUBLE), 0.0) AS local_vip_share,
    COALESCE(CAST(local_assortment_fit_target AS DOUBLE), 0.90) AS local_assortment_fit_target,
    GREATEST(COALESCE(CAST(stockroom_capacity_units AS DOUBLE), 0.0), 0.0) AS stockroom_capacity_units
FROM dim_store;

CREATE OR REPLACE VIEW stg_products AS
SELECT
    CAST(sku_id AS VARCHAR) AS sku_id,
    CAST(metier AS VARCHAR) AS metier,
    CAST(product_family AS VARCHAR) AS product_family,
    CAST(lifecycle_tier AS VARCHAR) AS lifecycle_tier,
    GREATEST(COALESCE(CAST(base_unit_cost_aed AS DOUBLE), 0.0), 0.0) AS base_unit_cost_aed,
    GREATEST(COALESCE(CAST(base_retail_price_aed AS DOUBLE), 0.0), 0.0) AS base_retail_price_aed,
    GREATEST(COALESCE(CAST(supplier_lead_time_wks AS DOUBLE), 0.0), 0.0) AS supplier_lead_time_wks,
    GREATEST(COALESCE(CAST(monthly_capacity_units AS DOUBLE), 0.0), 0.0) AS monthly_capacity_units
FROM dim_product;

CREATE OR REPLACE VIEW stg_fact_scenarios AS
SELECT
    CAST(scenario_name AS VARCHAR) AS scenario_name,
    CAST(month_index AS INTEGER) AS month_index,
    CAST(period_month AS VARCHAR) AS period_month,
    CAST(month_start AS DATE) AS month_start,
    CAST(calendar_month AS INTEGER) AS calendar_month,
    CAST(quarter AS VARCHAR) AS quarter,
    COALESCE(CAST(is_ramadan_eid AS BOOLEAN), FALSE) AS is_ramadan_eid,
    COALESCE(CAST(is_peak_tourism AS BOOLEAN), FALSE) AS is_peak_tourism,
    COALESCE(CAST(is_hot_season AS BOOLEAN), FALSE) AS is_hot_season,
    CAST(store_id AS VARCHAR) AS store_id,
    CAST(store_name AS VARCHAR) AS store_name,
    CAST(country AS VARCHAR) AS country,
    CAST(store_group AS VARCHAR) AS store_group,
    CAST(store_tier AS VARCHAR) AS store_tier,
    COALESCE(CAST(is_cross_border AS BOOLEAN), FALSE) AS is_cross_border,
    COALESCE(CAST(customs_clearance_days AS INTEGER), 0) AS customs_clearance_days,
    COALESCE(CAST(tourist_demand_share AS DOUBLE), 0.0) AS tourist_demand_share,
    COALESCE(CAST(local_vip_share AS DOUBLE), 0.0) AS local_vip_share,
    COALESCE(CAST(local_assortment_fit_target AS DOUBLE), 0.90) AS local_assortment_fit_target,
    GREATEST(COALESCE(CAST(stockroom_capacity_units AS DOUBLE), 0.0), 0.0) AS stockroom_capacity_units,
    CAST(sku_id AS VARCHAR) AS sku_id,
    CAST(metier AS VARCHAR) AS metier,
    CAST(product_family AS VARCHAR) AS product_family,
    CAST(lifecycle_tier AS VARCHAR) AS lifecycle_tier,
    GREATEST(COALESCE(CAST(supplier_lead_time_wks AS DOUBLE), 0.0), 0.0) AS supplier_lead_time_wks,
    GREATEST(COALESCE(CAST(monthly_capacity_units AS DOUBLE), 0.0), 0.0) AS monthly_capacity_units,
    GREATEST(COALESCE(CAST(eur_aed_rate AS DOUBLE), 4.02), 0.01) AS eur_aed_rate,
    GREATEST(COALESCE(CAST(usd_aed_rate AS DOUBLE), 3.6725), 0.01) AS usd_aed_rate,
    GREATEST(COALESCE(CAST(unit_cost_aed AS DOUBLE), 0.0), 0.0) AS unit_cost_aed,
    GREATEST(COALESCE(CAST(retail_price_aed AS DOUBLE), 0.0), 0.0) AS retail_price_aed,
    GREATEST(COALESCE(CAST(forecast_sales_units AS DOUBLE), 0.0), 0.0) AS forecast_sales_units,
    GREATEST(COALESCE(CAST(actual_sales_units AS DOUBLE), 0.0), 0.0) AS actual_sales_units,
    GREATEST(COALESCE(CAST(tourist_sales_units AS DOUBLE), 0.0), 0.0) AS tourist_sales_units,
    GREATEST(COALESCE(CAST(local_vip_sales_units AS DOUBLE), 0.0), 0.0) AS local_vip_sales_units,
    GREATEST(COALESCE(CAST(opening_stock_units AS DOUBLE), 0.0), 0.0) AS opening_stock_units,
    GREATEST(COALESCE(CAST(on_order_units AS DOUBLE), 0.0), 0.0) AS on_order_units,
    GREATEST(COALESCE(CAST(planned_markdown_units AS DOUBLE), 0.0), 0.0) AS planned_markdown_units,
    GREATEST(COALESCE(CAST(planned_closing_stock_units AS DOUBLE), 0.0), 0.0) AS planned_closing_stock_units,
    GREATEST(COALESCE(CAST(proposed_buying_units AS DOUBLE), 0.0), 0.0) AS proposed_buying_units,
    GREATEST(COALESCE(CAST(store_capacity_cap_units AS DOUBLE), 0.0), 0.0) AS store_capacity_cap_units,
    GREATEST(COALESCE(CAST(material_available_units AS DOUBLE), 0.0), 0.0) AS material_available_units,
    GREATEST(COALESCE(CAST(inventory_age_days AS DOUBLE), 0.0), 0.0) AS inventory_age_days,
    COALESCE(CAST(local_assortment_fit_score AS DOUBLE), 0.85) AS local_assortment_fit_score,
    COALESCE(CAST(sales_shock_pct AS DOUBLE), 0.0) AS sales_shock_pct,
    COALESCE(CAST(tourism_change_pct AS DOUBLE), 0.0) AS tourism_change_pct,
    COALESCE(CAST(mall_footfall_change_pct AS DOUBLE), 0.0) AS mall_footfall_change_pct,
    COALESCE(CAST(flight_disruption_pct AS DOUBLE), 0.0) AS flight_disruption_pct,
    COALESCE(CAST(freight_cost_change_pct AS DOUBLE), 0.0) AS freight_cost_change_pct,
    COALESCE(CAST(insurance_cost_change_pct AS DOUBLE), 0.0) AS insurance_cost_change_pct,
    COALESCE(CAST(material_cost_change_pct AS DOUBLE), 0.0) AS material_cost_change_pct,
    COALESCE(CAST(delivery_delay_weeks AS DOUBLE), 0.0) AS delivery_delay_weeks,
    COALESCE(CAST(store_closure_risk_pct AS DOUBLE), 0.0) AS store_closure_risk_pct,
    COALESCE(CAST(recovery_rebound_pct AS DOUBLE), 0.0) AS recovery_rebound_pct
FROM fact_scenarios;
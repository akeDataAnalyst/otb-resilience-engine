-- Marts exposing all 21 OTB, margin, inventory, and geopolitical resilience KPIs

CREATE OR REPLACE VIEW mart_scenario_kpis_21 AS
WITH base_ref AS (
    SELECT
        scenario_name,
        SUM(scenario_net_sales_aed) AS total_sales_aed,
        SUM(scenario_gross_margin_aed) AS total_gm_aed
    FROM int_scenario_otb_facts
    GROUP BY scenario_name
),
base_case_totals AS (
    SELECT
        total_sales_aed AS base_sales_aed,
        total_gm_aed AS base_gm_aed
    FROM base_ref
    WHERE scenario_name = 'base_case'
)
SELECT
    f.scenario_name,
    COUNT(*) AS planning_rows,
    -- 1. OTB (AED & Units)
    ROUND(SUM(f.open_to_buy_units * f.scenario_unit_cost_aed), 2) AS kpi_01_otb_cost_aed,
    ROUND(SUM(f.open_to_buy_units), 1) AS kpi_01_otb_units,
    -- 2. OTB variance (Actual/Constrained Buying Cost minus Available OTB Cost)
    ROUND(SUM((f.supply_constrained_intake_units - f.open_to_buy_units) * f.scenario_unit_cost_aed), 2) AS kpi_02_otb_variance_aed,
    -- 3. Planned closing stock (AED)
    ROUND(SUM(f.scenario_closing_stock_units * f.scenario_unit_cost_aed), 2) AS kpi_03_planned_closing_stock_aed,
    -- 4. Supply-constrained intake (AED)
    ROUND(SUM(f.supply_constrained_intake_units * f.scenario_unit_cost_aed), 2) AS kpi_04_supply_constrained_intake_aed,
    -- 5. Receipt coverage (Incoming Receipts / Forecast Demand)
    ROUND(
        SUM(f.incoming_receipts_units) / NULLIF(SUM(f.scenario_sales_units), 0),
        4
    ) AS kpi_05_receipt_coverage,
    -- 6. Forward cover (Weeks)
    ROUND(AVG(f.forward_cover_weeks), 2) AS kpi_06_forward_cover_weeks,
    -- 7. Stock-to-sales ratio
    ROUND(
        SUM(f.projected_closing_stock_units * f.scenario_retail_price_aed)
        / NULLIF(SUM(f.scenario_sales_units * f.scenario_retail_price_aed), 0),
        4
    ) AS kpi_07_stock_to_sales_ratio,
    -- 8. Inventory turnover (COGS / Avg Inventory Cost)
    ROUND(
        SUM(f.scenario_cogs_aed) / NULLIF(SUM(f.avg_inventory_cost_aed), 0),
        4
    ) AS kpi_08_inventory_turnover,
    -- 9. Gross margin % (Gross Profit / Net Sales)
    ROUND(
        SUM(f.scenario_gross_margin_aed) / NULLIF(SUM(f.scenario_net_sales_aed), 0),
        4
    ) AS kpi_09_gross_margin_pct,
    -- 10. GMROI (Gross Margin / Avg Inventory Cost)
    ROUND(
        SUM(f.scenario_gross_margin_aed) / NULLIF(SUM(f.avg_inventory_cost_aed), 0),
        4
    ) AS kpi_10_gmroi,
    -- 11. Markdown rate (Markdown Value / Original Retail Value)
    ROUND(
        SUM(f.planned_markdown_retail_aed)
        / NULLIF(SUM((f.scenario_sales_units + f.planned_markdown_units) * f.scenario_retail_price_aed), 0),
        4
    ) AS kpi_11_markdown_rate,
    -- 12. Sell-through rate (Units Sold / Units Received)
    ROUND(
        SUM(f.actual_sales_units)
        / NULLIF(SUM(f.opening_stock_units + f.incoming_receipts_units), 0),
        4
    ) AS kpi_12_sell_through_rate,
    -- 13. Local assortment fit (Weighted share aligned with Gulf store profile)
    ROUND(
        SUM(f.local_assortment_fit_score * f.scenario_net_sales_aed)
        / NULLIF(SUM(f.scenario_net_sales_aed), 0),
        4
    ) AS kpi_13_local_assortment_fit,
    -- 14. Scenario sales variance vs Base Case (AED)
    ROUND(SUM(f.scenario_net_sales_aed) - MAX(b.base_sales_aed), 2) AS kpi_14_scenario_sales_variance_aed,
    -- 15. Margin-at-risk vs Base Case (AED)
    ROUND(GREATEST(0.0, MAX(b.base_gm_aed) - SUM(f.scenario_gross_margin_aed)), 2) AS kpi_15_margin_at_risk_aed,
    -- 16. Inventory value at risk (AED)
    ROUND(SUM(f.inventory_value_at_risk_aed), 2) AS kpi_16_inventory_value_at_risk_aed,
    -- 17. OTB flexibility (Uncommitted buying capacity in AED)
    ROUND(SUM(f.otb_flexibility_units * f.scenario_unit_cost_aed), 2) AS kpi_17_otb_flexibility_aed,
    -- 18. Supply-delay exposure (Demand at risk in AED)
    ROUND(SUM(f.supply_delay_exposure_aed), 2) AS kpi_18_supply_delay_exposure_aed,
    -- 19. Cost-inflation impact (Freight, insurance, material increase in AED)
    ROUND(SUM(f.cost_inflation_impact_aed), 2) AS kpi_19_cost_inflation_impact_aed,
    -- 20. Markdown exposure (Potential markdown value on slow/unsold stock in AED)
    ROUND(SUM(f.markdown_exposure_aed), 2) AS kpi_20_markdown_exposure_aed,
    -- 21. Recovery capital requirement (AED)
    ROUND(SUM(f.recovery_capital_aed), 2) AS kpi_21_recovery_capital_requirement_aed
FROM int_scenario_otb_facts f
CROSS JOIN base_case_totals b
GROUP BY f.scenario_name
ORDER BY
    CASE f.scenario_name
        WHEN 'base_case' THEN 1
        WHEN 'sales_downside' THEN 2
        WHEN 'delivery_cost_shock' THEN 3
        WHEN 'geopolitical_shock' THEN 4
        ELSE 5
    END;

CREATE OR REPLACE VIEW mart_rolling_12m_otb_by_category AS
SELECT
    scenario_name,
    month_index,
    period_month,
    quarter,
    store_group,
    metier,
    product_family,
    lifecycle_tier,
    ROUND(SUM(open_to_buy_units), 1) AS otb_units,
    ROUND(SUM(open_to_buy_units * scenario_unit_cost_aed), 2) AS otb_cost_aed,
    ROUND(SUM(supply_constrained_intake_units), 1) AS constrained_intake_units,
    ROUND(SUM(supply_constrained_intake_units * scenario_unit_cost_aed), 2) AS constrained_intake_cost_aed,
    ROUND(SUM(scenario_net_sales_aed), 2) AS net_sales_aed,
    ROUND(SUM(scenario_gross_margin_aed), 2) AS gross_margin_aed,
    ROUND(AVG(forward_cover_weeks), 2) AS avg_forward_cover_weeks,
    ROUND(SUM(inventory_value_at_risk_aed), 2) AS inventory_value_at_risk_aed,
    ROUND(SUM(supply_delay_exposure_aed), 2) AS supply_delay_exposure_aed
FROM int_scenario_otb_facts
GROUP BY
    scenario_name,
    month_index,
    period_month,
    quarter,
    store_group,
    metier,
    product_family,
    lifecycle_tier
ORDER BY
    scenario_name,
    month_index,
    store_group,
    metier,
    product_family;
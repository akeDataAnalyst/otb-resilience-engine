-- Integrated OTB, supply-constrained intake, FX/freight cost, and scenario fact table

CREATE OR REPLACE TABLE int_scenario_otb_facts AS
WITH base_calc AS (
    SELECT
        s.*,
        -- Demand shock combining scenario sales shock, tourist drop, mall traffic, and store closure risk
        GREATEST(
            0.20,
            1.0
            + s.sales_shock_pct
            + (s.tourism_change_pct * s.tourist_demand_share * 0.65)
            + (s.mall_footfall_change_pct * (1.0 - s.tourist_demand_share) * 0.45)
            - (s.store_closure_risk_pct * 0.50)
        ) AS demand_shock_mult,
        -- Effective lead time including shock delay and cross-border customs lag
        s.supplier_lead_time_wks
            + s.delivery_delay_weeks
            + (CAST(s.customs_clearance_days AS DOUBLE) / 7.0) AS effective_lead_time_wks,
        -- Landed cost inflation factor from freight, insurance, and raw material shocks
        1.0
            + (s.freight_cost_change_pct * 0.45)
            + (s.insurance_cost_change_pct * 0.20)
            + (s.material_cost_change_pct * 0.35) AS landed_cost_mult,
        -- Scenario-adjusted sales and closing stock targets
        GREATEST(
            1.0,
            ROUND(
                s.forecast_sales_units * GREATEST(
                    0.20,
                    1.0
                    + s.sales_shock_pct
                    + (s.tourism_change_pct * s.tourist_demand_share * 0.65)
                    + (s.mall_footfall_change_pct * (1.0 - s.tourist_demand_share) * 0.45)
                    - (s.store_closure_risk_pct * 0.50)
                )
            )
        ) AS scenario_sales_units,
        GREATEST(
            2.0,
            ROUND(
                s.planned_closing_stock_units * GREATEST(
                    0.50,
                    1.0 + (s.sales_shock_pct * 0.50) + (s.delivery_delay_weeks * 0.04)
                )
            )
        ) AS scenario_closing_stock_units,
        -- Delayed receipt arrival factor when deliveries slip by 2+ weeks
        CASE
            WHEN s.delivery_delay_weeks >= 2.0 THEN 0.72
            WHEN s.delivery_delay_weeks > 0.0 THEN 0.86
            ELSE 1.00
        END AS on_time_receipt_factor
    FROM stg_fact_scenarios s
),
otb_calc AS (
    SELECT
        b.*,
        -- Open-to-Buy (units) = Planned Closing Stock + Planned Sales + Planned Markdowns - Opening Stock - On-Order Stock
        GREATEST(
            0.0,
            b.scenario_closing_stock_units
            + b.scenario_sales_units
            + b.planned_markdown_units
            - b.opening_stock_units
            - b.on_order_units
        ) AS open_to_buy_units,
        -- Scenario-adjusted buying request (protecting Core_Permanent / Scarce_Icon VIP demand, trimming tourist shock)
        GREATEST(
            0.0,
            ROUND(
                b.proposed_buying_units * CASE
                    WHEN b.lifecycle_tier IN ('Core_Permanent', 'Scarce_Icon') AND b.scenario_name <> 'base_case'
                        THEN GREATEST(0.85, 1.0 + (b.sales_shock_pct * 0.25))
                    ELSE GREATEST(0.35, 1.0 + b.sales_shock_pct + (b.tourism_change_pct * b.tourist_demand_share * 0.50))
                END
            )
        ) AS scenario_proposed_buying_units,
        -- Adjusted unit cost and retail price in AED
        ROUND(b.unit_cost_aed * b.landed_cost_mult, 2) AS scenario_unit_cost_aed,
        ROUND(b.retail_price_aed * (1.0 + GREATEST(0.0, (b.eur_aed_rate - 4.02) / 4.02 * 0.25)), 2) AS scenario_retail_price_aed,
        -- Effective incoming receipts this period
        ROUND(b.on_order_units * b.on_time_receipt_factor, 1) AS incoming_receipts_units
    FROM base_calc b
),
constrained_calc AS (
    SELECT
        o.*,
        -- Supply-constrained intake capped by capacity, material availability, and lead-time friction
        LEAST(
            o.scenario_proposed_buying_units,
            o.store_capacity_cap_units,
            o.material_available_units,
            ROUND(
                o.scenario_proposed_buying_units / GREATEST(1.0, o.effective_lead_time_wks / GREATEST(1.0, o.supplier_lead_time_wks))
            )
        ) AS supply_constrained_intake_units,
        -- OTB flexibility reserve (12% uncommitted buffer)
        ROUND(o.open_to_buy_units * 0.12, 1) AS otb_flexibility_units,
        -- Projected closing stock & next-period forward demand proxy
        GREATEST(
            0.0,
            o.opening_stock_units
            + ROUND(o.on_order_units * o.on_time_receipt_factor, 1)
            + LEAST(
                o.scenario_proposed_buying_units,
                o.store_capacity_cap_units,
                o.material_available_units,
                ROUND(
                    o.scenario_proposed_buying_units / GREATEST(1.0, o.effective_lead_time_wks / GREATEST(1.0, o.supplier_lead_time_wks))
                )
            )
            - o.scenario_sales_units
            - o.planned_markdown_units
        ) AS projected_closing_stock_units,
        GREATEST(1.0, o.scenario_sales_units * 1.02) AS forward_demand_units,
        -- Recovery capital requirement (units needed to restore target closing stock + rebound buffer)
        GREATEST(
            0.0,
            ROUND(
                (o.scenario_closing_stock_units * (1.0 + o.recovery_rebound_pct) - o.opening_stock_units)
                * o.scenario_unit_cost_aed
            )
        ) AS recovery_capital_aed
    FROM otb_calc o
)
SELECT
    *,
    ROUND(supply_constrained_intake_units - open_to_buy_units, 1) AS otb_variance_units,
    ROUND((supply_constrained_intake_units - open_to_buy_units) * scenario_unit_cost_aed, 2) AS otb_variance_cost_aed,
    ROUND(incoming_receipts_units / GREATEST(1.0, scenario_sales_units), 4) AS receipt_coverage,
    ROUND((projected_closing_stock_units / GREATEST(1.0, forward_demand_units)) * 4.33, 2) AS forward_cover_weeks,
    ROUND(
        (projected_closing_stock_units * scenario_retail_price_aed)
        / GREATEST(1.0, scenario_sales_units * scenario_retail_price_aed),
        4
    ) AS stock_to_sales_ratio,
    ROUND(scenario_sales_units * scenario_unit_cost_aed, 2) AS scenario_cogs_aed,
    ROUND(scenario_sales_units * scenario_retail_price_aed, 2) AS scenario_net_sales_aed,
    ROUND(
        (scenario_sales_units * scenario_retail_price_aed) - (scenario_sales_units * scenario_unit_cost_aed),
        2
    ) AS scenario_gross_margin_aed,
    ROUND(
        ((opening_stock_units + projected_closing_stock_units) / 2.0) * scenario_unit_cost_aed,
        2
    ) AS avg_inventory_cost_aed,
    ROUND(
        ((opening_stock_units + projected_closing_stock_units) / 2.0) * scenario_retail_price_aed,
        2
    ) AS avg_inventory_retail_aed,
    ROUND(planned_markdown_units * scenario_retail_price_aed, 2) AS planned_markdown_retail_aed,
    ROUND(
        GREATEST(0.0, projected_closing_stock_units - scenario_closing_stock_units) * scenario_unit_cost_aed,
        2
    ) AS inventory_value_at_risk_aed,
    ROUND(
        GREATEST(0.0, scenario_sales_units - incoming_receipts_units) * scenario_retail_price_aed,
        2
    ) AS supply_delay_exposure_aed,
    ROUND(
        (scenario_unit_cost_aed - unit_cost_aed) * GREATEST(1.0, supply_constrained_intake_units),
        2
    ) AS cost_inflation_impact_aed,
    ROUND(
        CASE
            WHEN inventory_age_days >= 180 THEN projected_closing_stock_units * scenario_retail_price_aed * 0.25
            WHEN inventory_age_days >= 90 THEN projected_closing_stock_units * scenario_retail_price_aed * 0.10
            ELSE planned_markdown_units * scenario_retail_price_aed * 0.50
        END,
        2
    ) AS markdown_exposure_aed,
    CASE
        WHEN lifecycle_tier IN ('Core_Permanent', 'Scarce_Icon') AND scenario_name = 'geopolitical_shock' THEN 'Protect_Core_VIP'
        WHEN scenario_name = 'geopolitical_shock' AND tourist_demand_share >= 0.45 AND lifecycle_tier = 'Seasonal' THEN 'Pause_Tourist_Seasonal'
        WHEN projected_closing_stock_units > scenario_closing_stock_units * 1.25 THEN 'Redirect_And_Destock_Watch'
        WHEN delivery_delay_weeks >= 2.0 THEN 'Expedite_And_Rebalance'
        ELSE 'Execute_Plan'
    END AS resilience_action
FROM constrained_calc;
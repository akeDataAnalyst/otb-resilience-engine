# **Geopolitical Scenario Open-to-Buy, Margin & Supply-Resilience Planning Engine**

---

## **Description**

* **Engine Scope:** A Python, Jupyter Notebook, and DuckDB analytical planning engine (`otb-resilience-engine`) for rolling 12-month Gulf/GCC luxury retail Open-to-Buy (`AED`), supplied via regional hub `DXB_LDC` across `UAE_Flagships` (`Dubai Mall`, `Mall of the Emirates`, `Abu Dhabi`) and `GCC_CrossBorder` (`Kuwait`, `Qatar`, `Bahrain`).
* **Integrated Domains:** Unifies sales actuals and forecasts, opening/closing/DC/store inventory, purchase orders, receipts, delivery delays, supplier lead times, artisanal production capacity, FX rates, markdowns, gross margin, Ramadan/Eid and climate seasonality, tourist vs. local VIP demand weights, and geopolitical shock parameters.
* **Decision Outputs:** Evaluates financial viability, operational feasibility, and brand desirability across four scenarios (`base_case`, `sales_downside`, `delivery_cost_shock`, and `geopolitical_shock`), tracking 21 KPIs and exporting executive deliverables to `data/outputs/`.

---

## **Problem**

* **Financially Affordable vs. Operationally Feasible:** A buying plan can fit within a nominal budget while breaking store stockroom limits, artisanal production capacity, material availability, or delivery lead times.
* **Commercial & Brand Misalignment:** Middle East shocks - such as sharp drops in tourism (`-40%`) and mall footfall (`-30%`), two-week delivery delays (`+2 wks`), and freight/insurance spikes (`+15%`) - can leave slow-moving tourist stock stranded while starving high-priority local VIP demand.
* **Core Planning Question:** Given constrained artisanal supply, long lead times, global planning rules, Gulf demand patterns, and geopolitical shocks, which rolling 12-month intake and reallocation plan best balances net sales, gross margin, inventory productivity, and brand exclusivity?

---

## **Solution**

* **Local Analytical Warehouse:** Uses `DuckDB` (`data/processed/otb_resilience.duckdb`) and `PyArrow` Parquet files to stage raw/processed tables and run reproducible SQL transformations (`sql/01_staging_views.sql`, `sql/02_fact_integrator.sql`, `sql/03_kpi_marts.sql`).
* **YAML-Governed Rules:** Centralizes planning thresholds, Gulf localization assumptions, and scenario multipliers in `config/planning_rules.yaml`, `config/gulf_localization.yaml`, and `config/geopolitical_scenarios.yaml`.
* **Modular Python & Notebooks:** Implements data generation (`src/data_generator.py`), warehouse utilities (`src/db.py`), rolling 12-month OTB and supply-constrained intake (`src/otb_engine.py`), four-scenario stress testing (`src/scenario_engine.py`), and all 21 KPIs (`src/kpi_engine.py`), paired with four numbered Jupyter notebooks (`01_data_model_and_warehouse.ipynb` through `04_executive_decision_memo.ipynb`).

---

## **Tech Stack**

* **Languages & Core Libraries:** `Python`, `pandas`, `NumPy`, `PyArrow`, `PyYAML`, `python-dotenv`
* **Warehouse & SQL:** `DuckDB`, parameterized SQL staging views, fact integrators, and KPI marts
* **Visualization & Notebooks:** `Jupyter Notebook`, `Matplotlib`, `Plotly`
* **Environment & Version Control:** `Windows Command Prompt (cmd)`, `venv`/`.venv`, `.env` with `python-dotenv`, `Git` / `GitHub`

---

## **Recommendation**

* **Adopt a Supply-Constrained Rolling 12-Month OTB:** Cap baseline intake at `AED 23,047,069.00` against `AED 29,839,781.00` available OTB (`base_case`), preserving `AED 3,580,773.72` (`12%`) as an uncommitted reallocation reserve.
* **Enforce Tiered Geopolitical Shock Governance:** Under a Regional Geopolitical Shock (`-40%` tourism, `-30%` mall footfall, `+2 wks` delivery delay, `+15%` freight and insurance), cut tourist-exposed `Seasonal` OTB by `75%`, protect `Core_Permanent` and `Scarce_Icon` VIP allocations without blanket markdowns, and redirect up to `35%` of excess stock toward local-VIP resilient boutiques (`Kuwait`, `Qatar`, `Bahrain`, `Abu Dhabi`).
* **Ring-Fence Recovery Capital & Execute Cross-Functional Approvals:** Reserve `AED 18,680,149.32` in recovery capital for post-shock normalization, with sign-off across Merchandising & Buying, Supply Chain & Customs (`DXB_LDC`), and Finance & FP&A.

---

### **Executive Decision Memo Snapshot**

* **Base Case (`AED`):** Available OTB `29,839,781.00`, supply-constrained intake `23,047,069.00`, gross margin `55.33%`, GMROI `0.43x`, inventory value at risk `152,390,013.00`, supply-delay exposure `36,170,220.00`, cost-inflation impact `10,465,846.00`, and recovery capital needed `21,167,056.00`.
* **Delivery / Cost Shock (`AED`):** Available OTB `101,346,728.73`, supply-constrained intake `19,832,929.58`, gross margin `50.03%`, GMROI `0.64x`, margin-at-risk vs. base `26,980,910.74`, inventory value at risk `24,191,504.62`, supply-delay exposure `65,870,752.00`, cost-inflation impact `10,938,199.62`, and recovery capital needed `124,506,740.51`.
* **Geopolitical Shock (`AED`):** Available OTB `9,214,734.48`, supply-constrained intake `20,081,173.69`, gross margin `49.40%`, GMROI `0.15x`, margin-at-risk vs. base `83,426,310.83`, inventory value at risk `284,536,514.53`, supply-delay exposure `7,748,179.00`, cost-inflation impact `11,161,342.70`, and recovery capital needed `18,680,149.32`.
* **Key Assumptions & Risks:** Models Ramadan/Eid uplifts (`+20%` to `+30%` by metier), summer climate mix shifts (`May–Sep`), and `4-day` cross-border customs clearance from `DXB_LDC` to `KWT`, `QAT`, and `BHR`; guards against slow-moving stock (`>90 days`) from over-buying seasonal items and stockouts during rebound from over-cutting permanent VIP lines.

---
    
### **Repository Structure**

```text
otb-resilience-engine/
├── .env.example
├── .gitignore
├── README.md
├── requirements.txt
├── config/
│   ├── planning_rules.yaml
│   ├── gulf_localization.yaml
│   └── geopolitical_scenarios.yaml
├── data/
│   ├── raw/
│   ├── processed/
│   └── outputs/
├── sql/
│   ├── 01_staging_views.sql
│   ├── 02_fact_integrator.sql
│   └── 03_kpi_marts.sql
├── src/
│   ├── __init__.py
│   ├── db.py
│   ├── data_generator.py
│   ├── otb_engine.py
│   ├── scenario_engine.py
│   └── kpi_engine.py
└── notebooks/
    ├── 01_data_model_and_warehouse.ipynb
    ├── 02_rolling_otb_and_supply_feasibility.ipynb
    ├── 03_four_scenario_stress_test.ipynb
    └── 04_executive_decision_memo.ipynb
```
---

## **Developed by Aklilu Abera | Supply chain Data Analyst | Retail planner**   

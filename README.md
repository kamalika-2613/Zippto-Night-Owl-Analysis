# Zippto – Night Owl Business Impact Analysis

An end-to-end **Data Analytics & Data Engineering** portfolio project evaluating whether Zippto's midnight-to-4 AM grocery delivery service (*Night Owl*) is profitable and whether waiving the ₹25 delivery fee causally increases customer activity.

---

## Key Executive Findings

| Metric | Result |
|---|---|
| **Raw Rows (`orders.csv`)** | 340,249 |
| **Raw UTC Timestamp Rows (`legacy_pos`)** | 102,224 (30.04%) |
| **Duplicate Order Rows Removed** | 3,702 (3,685 non-test + 17 test) |
| **Unique QA Test Rows Removed** | 900 (`C_TEST_QA`) |
| **Clean Delivered Orders (All 16 Weeks)** | **316,981** (173,726 since launch) |
| **Night Order Share (Since Launch)** | **16.89%** (29,343 orders) |
| **AOV (GMV, Since Launch)** | Night **₹475.08** vs Day **₹575.30** (-17.4%) |
| **On-Time Delivery % (Since Launch)** | Night **80.31%** (15-min SLA) vs Day **66.58%** (10-min SLA) |
| **Contribution Margin / Order** | Night **-₹21.52** vs Day **+₹97.17** |
| **Most Negative City (Night CM/Order)** | **Hyderabad (-₹52.14)**, followed by Gurugram (-₹50.65) |
| **Night Repeat Rate (2+ Orders)** | **85.72%** (7,687 / 8,968 night customers) |
| **Refund Rate (% of GMV)** | Night **2.72%** vs Day **1.81%** (~1.5× higher) |
| **Free-Delivery Experiment Lift** | **+14.85%** (0.7467 vs 0.6501 orders/user, *p* = 1.66 × 10⁻¹⁰) |

**Strategic Takeaway:** Do **not** shut down Night Owl globally—**Bengaluru (+₹10.58/order)** and **Mumbai (+₹4.31/order)** are *already profitable* under the ₹25 delivery fee! Discontinue blanket free delivery (which lifts repeat frequency rather than new adoption) and consolidate Hyderabad & Gurugram from 4 → 2 night dark stores/city.

---

## Project Structure

```text
Zippto_Night_Owl_Analysis/
├── data/
│   ├── raw/                        # Original untouched dataset (v1.1)
│   └── cleaned/                    # Cleaned CSVs, audit log, metadata & DuckDB DB
├── notebooks/
│   └── zippto_analysis.ipynb       # Executed end-to-end Jupyter Notebook
├── sql/
│   └── business_analysis.sql       # Complete DuckDB SQL queries for all 12 questions
├── src/
│   ├── data_cleaning.py            # Audited cleaning pipeline & DuckDB loader
│   ├── analysis.py                 # Python analysis, SQL cross-check & Excel export
│   └── visualizations.py           # 11 publication-quality charts (300 DPI)
├── outputs/
│   ├── charts/                     # 9 required + 2 strategic PNG charts
│   ├── final_answers.csv           # 12-question answer table
│   ├── analysis_summary.json       # Structured metrics JSON
│   └── analysis_summary.xlsx       # Formatted multi-sheet Excel workbook
├── reports/
│   └── Zippto_Business_Analysis_Report.pdf  # Executive PDF report
├── README.md
└── requirements.txt
```

---

## How to Run (Reproducible Pipeline)

1. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```
2. **Run the data cleaning & DuckDB loading pipeline:**
   ```bash
   python3 src/data_cleaning.py
   ```
3. **Run SQL + Python analysis, verify all 24 cross-checks, and export CSV/Excel:**
   ```bash
   python3 src/analysis.py
   ```
4. **Generate all 11 charts:**
   ```bash
   python3 src/visualizations.py
   ```
5. **Re-execute the Jupyter Notebook (optional):**
   ```bash
   jupyter nbconvert --to notebook --execute --inplace notebooks/zippto_analysis.ipynb
   ```

---

## Critical Data Engineering Gotchas Handled
1. **Mixed UTC & IST Timestamps:** All `102,224` `legacy_pos` rows end in `'Z'` (UTC) while `238,025` `app` rows are IST. Converting UTC → `Asia/Kolkata` (+05:30) is mandatory before night/day bucketing.
2. **City Spelling Variants:** Collapsed 13 raw spellings (`Bombay`, `mumbai`, `BLR`, `Bangalore`, `bengaluru `, `Hyd`, `hyderabad `, `Gurgaon`, `gurugram`, etc.) into 4 canonical cities.
3. **Duplicates Across Systems:** All `3,702` duplicate `order_id` rows represent identical orders once city & timezone are standardized (1,133 exact raw duplicates + 2,569 differing only by city spelling or `source_system`/timestamp format).
4. **Refund Timestamp Shift (+6h):** Every `REFUNDED` (`-R`) row is stamped **exactly 6 hours** after its parent `DELIVERED` order. Linking refunds via `parent_order_id` prevents misclassifying night refunds as day refunds.
5. **Fixed Night Store Cost Spine:** Used a `CROSS JOIN` spine of all 16 night-enabled stores × 56 nights (896 store-nights × ₹2,300 = ₹20,60,800) so zero-order store-nights are never omitted or double-counted.
6. **Experiment Denominator:** Computed rates over all `42,000` assigned users (including zero-order users), verified no Sample Ratio Mismatch (*p* = 0.339), pre-launch balance (*p* = 0.826), and no daytime cannibalization (*p* = 0.275).

---

## Live Dashboard

URL:https://zippto-night-owl-analysis-k9tqc9frudq9czjscirbmw.streamlit.app/

`app.py` is a Streamlit dashboard that reads the finished results in `analysis_summary.xlsx`.

Run locally:

```bash
pip install -r requirements.txt
streamlit run app.py
```

The full analysis pipeline uses `requirements-analysis.txt`.

### Filters and unavailable metrics
- City and Night/Day filters update the KPIs and charts that have data at that level.
- The date (week) filter applies to the weekly trend only, which covers all cities.
- For a city selection, day contribution margin, day on-time % and experiment lift are not available.
- Day orders, day AOV and day refund rate by city are derived as city total minus night.

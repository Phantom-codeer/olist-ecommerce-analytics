# Olist E-Commerce Analytics: an end-to-end SQL + Python project

An analytics project on **~100,000 real orders** from Olist, a Brazilian online marketplace (2016–2018).
It goes from raw CSV files to a cleaned **star-schema warehouse in SQL**, **19 automated data-quality checks**,
**12 business analyses**, and a **public interactive dashboard** that anyone can open in a browser.

<!-- After deploying (see "Deploy it for free" below), replace the link on the next line with your app's address. -->
**Live dashboard:** `https://YOUR-APP-NAME.streamlit.app` · **Findings report:** [reports/findings.md](reports/findings.md)

![Executive overview](docs/screenshots/overview.jpg)

**Tech:** SQL (DuckDB) · Python (pandas) · Streamlit · Plotly · pytest · Parquet · Git

---

## Contents

1. [The business problem](#1-the-business-problem)
2. [Key findings](#2-key-findings)
3. [What the dashboard does](#3-what-the-dashboard-does)
4. [How it works (architecture)](#4-how-it-works-architecture)
5. [Project structure: what every file does](#5-project-structure-what-every-file-does)
6. [Data cleaning and modelling decisions](#6-data-cleaning-and-modelling-decisions)
7. [Run it on your computer](#7-run-it-on-your-computer)
8. [Deploy it for free (public link)](#8-deploy-it-for-free-public-link)
9. [How the project was built, step by step](#9-how-the-project-was-built-step-by-step)
10. [Explaining it in an interview](#10-explaining-it-in-an-interview)
11. [Resume bullets](#11-resume-bullets)
12. [Glossary](#12-glossary)
13. [Limitations and next steps](#13-limitations-and-next-steps)
14. [Credits and license](#14-credits-and-license)

---

## 1. The business problem

Olist connects thousands of small Brazilian sellers to large online marketplaces. Imagine its leadership team
asking a data analyst:

1. **How big is the business and is it growing?** Revenue, orders, customers and order value over time.
2. **What drives revenue?** Which categories, regions, sellers and payment habits matter most.
3. **Why do some customers leave bad reviews?** And what can operations change?
4. **Do customers come back?** Who should marketing target, and with what message?
5. **Which sellers help or hurt the customer experience?**

This project answers all five with SQL and turns the answers into a dashboard the team can use themselves.

## 2. Key findings

Scope: 97,905 valid orders, 94,703 customers, Jan 2017 – Aug 2018. Full details and caveats are in
[reports/findings.md](reports/findings.md).

| # | Finding | Number |
|---|---|---|
| 1 | **Late deliveries wreck reviews.** Late orders average 2.27 ★ against 4.29 ★ on time. | Late orders are **6.8%** of deliveries but cause **32.6%** of all 1–2 ★ reviews |
| 2 | **Distance drives lateness.** Same-state orders arrive in 7.9 days, interstate in 15.1. | Late rate **4.5% vs 8.1%** |
| 3 | **Almost nobody buys twice.** | Repeat rate **3.03%**; cohort retention < 1% per month |
| 4 | **Two RFM segments hold most of the value.** "High-value newcomers" + "At risk (big spenders)". | **25.6%** of customers, **56.3%** of revenue |
| 5 | **Sellers follow the 80/20 rule.** | Top 10% of sellers earn **66.5%** of revenue, top 20% earn **81.9%** |
| 6 | **Revenue is concentrated in the Southeast.** | **64.6%** of revenue; São Paulo alone **37.4%** |
| 7 | **Fast growth, then a plateau.** Black Friday 2017 was the best month (+53% vs October). | Jan–Aug 2018 revenue **+140%** vs Jan–Aug 2017 |
| 8 | **Instalments mean bigger baskets.** | 7+ instalments: **R$ 334.67** per order vs R$ 100.81 paid in full |

**Recommendations:** set delivery estimates per route and warn customers before a delay; recruit sellers outside
São Paulo; run a 30-day second-purchase campaign for high-value newcomers and a win-back for at-risk big spenders;
coach the 35 high-volume sellers rated under 3.5 ★; promote interest-free instalments on high-ticket categories.

![Delivery and reviews](docs/screenshots/delivery.jpg)

## 3. What the dashboard does

Seven pages, all driven by one filter bar (purchase months, customer state, product category) that stays
applied as you move between pages:

| Page | What it shows |
|---|---|
| **Executive overview** | 6 KPIs with change vs the previous period, monthly trend, auto-written insights, top categories, revenue map of Brazil |
| **Sales & products** | Revenue per month and month-over-month growth, category Pareto (80/20) curve and table, weekday × hour heatmap, payment methods and instalments |
| **Customers & RFM** | Repeat rate, RFM segments with recommended actions, **CSV export of any segment for a campaign**, returning-customer trend, cohort retention heatmap |
| **Delivery & reviews** | Review score by days early/late, star mix for late vs on-time orders, same-state vs interstate, late rate by state and by month |
| **Sellers** | Revenue concentration curve, volume vs rating scatter (flags sellers to coach), searchable leaderboard with CSV download |
| **SQL playground** | Visitors write their own SQL against the same data (read-only and sandboxed) with six example queries |
| **About & methodology** | Data flow, data model, metric definitions, cleaning decisions, latest data quality results |

Every chart has a "View data" table and a CSV download, so no number is hidden behind a tooltip.

![Customers and RFM](docs/screenshots/customers.jpg)

## 4. How it works (architecture)

```mermaid
flowchart LR
    A["Kaggle<br/>9 raw CSV files<br/>1.55M rows"] --> B["DuckDB staging<br/>typed + cleaned<br/>sql/01_staging.sql"]
    B --> C["Star schema<br/>facts + dimensions<br/>sql/02_core_model.sql"]
    C --> D["19 quality checks<br/>sql/03_quality_checks.sql"]
    C --> E["12 analyses<br/>sql/analysis/*.sql<br/>→ reports/results/*.csv"]
    C --> F["Parquet export<br/>data/app/ (~5 MB)"]
    F --> G["Streamlit app<br/>DuckDB in memory<br/>Plotly charts"]
    G --> H["Streamlit Community Cloud<br/>public URL"]
```

One command (`python -m pipeline.run_all`) runs the whole left side in about 5 seconds.

**Data model (star schema):**

```mermaid
erDiagram
    dim_customers ||--o{ fact_orders : places
    dim_states ||--o{ fact_orders : "ships to"
    fact_orders ||--|{ fact_order_items : contains
    dim_products ||--o{ fact_order_items : "is sold as"
    dim_sellers ||--o{ fact_order_items : sells
    fact_orders {
        int order_key PK
        string customer_unique_id FK
        string customer_state FK
        timestamp purchase_ts
        double order_value
        double freight_value
        int review_score
        double delivery_days
        int delay_days
        bool is_late
    }
    fact_order_items {
        int order_key FK
        int order_item_id
        string product_id FK
        string seller_id FK
        string category
        double price
        double freight_value
    }
```

**Why these tools?**

| Tool | Why |
|---|---|
| **DuckDB** | A fast analytical SQL database that runs inside Python: no server to install, reads CSV and Parquet directly, and its SQL is close to PostgreSQL. The same queries run on Postgres, BigQuery or Snowflake with small changes. |
| **Parquet** | Compressed column format: the app's data is ~5 MB instead of ~120 MB of CSV, so it fits in the GitHub repo and loads in about a second. |
| **Streamlit** | Turns a Python script into a web app, and Streamlit Community Cloud hosts it for free from a GitHub repo. |
| **Plotly** | Interactive charts with hover details, zoom and PNG export. |
| **pytest** | 34 automated tests check the data, that the app agrees with the SQL reports, and that every page loads. |

## 5. Project structure: what every file does

```
olist-ecommerce-analytics/
├── README.md                     ← you are here
├── requirements.txt              ← packages the web app needs (used by Streamlit Cloud)
├── requirements-dev.txt          ← + pytest, for development
├── pyproject.toml                ← project info + pytest settings
├── .streamlit/config.toml        ← app theme (colours, light mode)
│
├── scripts/
│   ├── download_data.py          ← step 1: downloads the dataset from Kaggle into data/raw/
│   └── run_dashboard.py          ← starts the dashboard from any folder
│
├── sql/
│   ├── 01_staging.sql            ← raw CSV → typed, cleaned tables (schema "staging")
│   ├── 02_core_model.sql         ← staging → star schema (schema "core") + analysis-scope views
│   ├── 03_quality_checks.sql     ← 19 data tests (11 critical, 8 warnings)
│   └── analysis/                 ← one business question per file
│       ├── 01_kpi_summary.sql
│       ├── 02_monthly_trends.sql            (LAG, moving average)
│       ├── 03_category_pareto.sql           (running total, RANK)
│       ├── 04_delivery_vs_reviews.sql       (CASE buckets)
│       ├── 05_state_performance.sql
│       ├── 06_rfm_segments.sql              (NTILE, segmentation rules)
│       ├── 07_cohort_retention.sql
│       ├── 08_repeat_purchase.sql
│       ├── 09_seller_performance.sql        (deciles)
│       ├── 10_payment_behaviour.sql
│       ├── 11_ordering_patterns.sql
│       └── 12_same_state_vs_interstate.sql
│
├── pipeline/                     ← Python that runs the SQL in order
│   ├── config.py                 ← all paths + the analysis date window
│   ├── sql_runner.py             ← runs .sql files, fills in {placeholders}
│   ├── build_warehouse.py        ← step 2: runs 01 + 02 → data/warehouse/olist.duckdb
│   ├── quality_checks.py         ← step 3: runs 03, stops the pipeline on a critical failure
│   ├── run_analysis.py           ← step 4: runs sql/analysis/*.sql → reports/results/*.csv
│   ├── export_app_data.py        ← step 5: writes data/app/*.parquet for the dashboard
│   └── run_all.py                ← runs steps 1–5 in order
│
├── app/                          ← the Streamlit dashboard
│   ├── streamlit_app.py          ← entry point: navigation, sidebar, filter bar
│   ├── lib/
│   │   ├── db.py                 ← loads Parquet into DuckDB; sandbox for the SQL playground
│   │   ├── filters.py            ← filter bar + the SQL that applies filters to every query
│   │   ├── queries.py            ← every SQL query behind the charts (cached per filter)
│   │   ├── theme.py              ← colour-blind-safe palette, chart style, number formatting
│   │   └── ui.py                 ← KPI tiles, chart wrapper, "View data" tables
│   └── views/                    ← one file per page
│       ├── overview.py  sales.py  customers.py  delivery.py
│       └── sellers.py   sql_playground.py  about.py
│
├── data/
│   ├── raw/                      ← original CSVs (downloaded, not in git)
│   ├── warehouse/                ← olist.duckdb (built locally, not in git)
│   └── app/                      ← Parquet files the deployed app reads (in git)
│
├── reports/
│   ├── findings.md               ← the written analysis for stakeholders
│   └── results/                  ← CSV output of every analysis + data_quality_report.csv
│
├── tests/
│   ├── test_pipeline.py          ← warehouse grain, reconciliation, scope, RFM coverage
│   ├── test_app_queries.py       ← filters, app vs pipeline consistency, SQL sandbox safety
│   └── test_app_pages.py         ← every page renders; filters persist across pages
│
└── docs/screenshots/             ← images used in this README
```

## 6. Data cleaning and modelling decisions

These are the judgement calls an interviewer is most likely to ask about.

| Problem found in the data | What I did | Why |
|---|---|---|
| `customer_id` is different on every order, even for the same person | Used `customer_unique_id` for every customer metric | Otherwise every customer looks like a one-time buyer and repeat rate is always 0% |
| 2016 has only ~330 orders (none in Nov 2016) and data stops in early Sep 2018 | Analysis window **Jan 2017 – Aug 2018** (set once in `pipeline/config.py`) | Partial months would make trends and growth rates misleading |
| Canceled and unavailable orders | Excluded from revenue ("valid orders") | They were never paid for |
| 547 orders have more than one review | Kept the most recent answer (`QUALIFY ROW_NUMBER() ...`) | Avoids counting an order twice in review averages |
| Orders paid with several methods (voucher + card) | Summed payments; "main method" = the one that paid the most (`arg_max`) | One row per order, no double counting |
| 610 products have no category; 2 categories missing from the translation file | "Unknown"; translated the 2 missing ones by hand | Keep their revenue instead of dropping it |
| Column names misspelled in the source (`product_name_lenght`) | Renamed in staging | Clean names for everyone downstream |
| Zip codes stored as numbers lose leading zeros | Read every column as text, re-padded to 5 digits | Correct joins to geolocation |
| 42 GPS points fall outside Brazil | Dropped before computing state map positions | Outliers would drag the map points into the ocean |
| 8 "delivered" orders have no delivery date | Kept for revenue, left out of delivery metrics | Can't measure delivery time without a date |
| Late = ? | Delivered on a later **calendar day** than the estimated date | Matches what the customer sees at checkout |
| Category filter in the app | Counts only the matching items' revenue, not the whole basket | Prevents double counting when a basket spans categories |
| RFM with 97% one-time buyers | Recency and Monetary quintiles + one-time vs repeat flag | Splitting Frequency into 5 equal groups is meaningless when almost everyone has 1 order |

**Data quality checks** (`sql/03_quality_checks.sql`, results in `reports/results/data_quality_report.csv`):
11 critical checks (unique keys, no rows lost in joins, revenue reconciles to the raw file to the cent, valid
review scores, known states...) stop the pipeline if they fail. 8 warnings document known issues (duplicate
reviews, missing dates, GPS outliers) and how they are handled. All 11 critical checks pass.

## 7. Run it on your computer

You need **Python 3.12 or newer** and **Git**. Commands are for Windows PowerShell; on Mac/Linux use the
alternatives shown.

**1. Get the code and create a virtual environment**

```powershell
git clone https://github.com/YOUR-USERNAME/olist-ecommerce-analytics.git
cd olist-ecommerce-analytics
python -m venv .venv
.venv\Scripts\Activate.ps1          # Mac/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt
```

If PowerShell refuses to run `Activate.ps1`, run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once.

**2. Build everything (download → warehouse → checks → analyses → app data)**

```powershell
python -m pipeline.run_all
```

This downloads the dataset from Kaggle (~43 MB, no account needed) and finishes in a few seconds after that.
If the download is blocked, download the zip from
[Kaggle](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce), unzip the 9 CSVs into `data/raw/`
and run the command again. You can also run one step at a time:
`python -m pipeline.build_warehouse`, `python -m pipeline.quality_checks`, `python -m pipeline.run_analysis`,
`python -m pipeline.export_app_data`.

**3. Start the dashboard**

```powershell
streamlit run app/streamlit_app.py
```

It opens at http://localhost:8501. (`python scripts/run_dashboard.py` does the same from any folder.)

**4. Run the tests**

```powershell
pytest
```

Expected: `34 passed`.

**5. Explore the warehouse with SQL yourself** (optional)

```powershell
python -c "import duckdb; con = duckdb.connect('data/warehouse/olist.duckdb', read_only=True); print(con.sql('SELECT * FROM core.orders_in_scope LIMIT 5'))"
```

Or open `data/warehouse/olist.duckdb` in [DBeaver](https://dbeaver.io/) (it supports DuckDB) to browse tables visually.

## 8. Deploy it for free (public link)

The app is ready for **Streamlit Community Cloud** (free). The repository already contains everything it needs:
`requirements.txt`, the app in `app/streamlit_app.py`, and the small data files in `data/app/`.

**Step 1: put the project on GitHub**

1. Create a free account at [github.com](https://github.com) if you don't have one.
2. Click **New repository**, name it `olist-ecommerce-analytics`, choose **Public**, and do **not** add a README
   (this project has one).
3. In the project folder, run (replace `YOUR-USERNAME`):

```powershell
git remote add origin https://github.com/YOUR-USERNAME/olist-ecommerce-analytics.git
git branch -M main
git push -u origin main
```

(If you're starting from a copy without git history, run `git init`, `git add .` and
`git commit -m "Olist analytics project"` first.)

**Step 2: deploy on Streamlit Community Cloud**

1. Go to [share.streamlit.io](https://share.streamlit.io) and sign in with your GitHub account.
2. Click **Create app** → **Deploy a public app from GitHub**.
3. Fill in:
   - **Repository:** `YOUR-USERNAME/olist-ecommerce-analytics`
   - **Branch:** `main`
   - **Main file path:** `app/streamlit_app.py`
   - **App URL:** pick a name, e.g. `olist-analytics-yourname`
4. Open **Advanced settings** and choose **Python 3.12** (or newer).
5. Click **Deploy**. The first build takes 2–4 minutes. You get a link like
   `https://olist-analytics-yourname.streamlit.app`.

**Step 3: finish the links**

- Put your app link at the top of this README (the "Live dashboard" line).
- Put your GitHub link in `GITHUB_URL` at the top of `app/views/about.py`.
- Commit and push: Streamlit Cloud redeploys automatically on every push.

```powershell
git add .
git commit -m "Add live demo links"
git push
```

**Good to know:** free apps go to sleep when nobody has visited for a while; the next visitor clicks the button
to wake it and waits under a minute. Open your app yourself shortly before an interview.

**Refreshing the data:** run `python -m pipeline.run_all` locally, then commit and push `data/app/` and
`reports/`.

## 9. How the project was built, step by step

If you want to rebuild it from scratch (the best way to really own it), follow the same order:

1. **Frame the questions** (section 1) before touching data. Each became one SQL file in `sql/analysis/`.
2. **Profile the raw data.** Load each CSV in DuckDB, count rows, check keys, look at date ranges and order
   statuses (`SELECT order_status, count(*) ... GROUP BY 1`). This is where the customer_id trap, duplicate
   reviews and partial months showed up.
3. **Staging layer** (`01_staging.sql`): read everything as text, cast types explicitly with `TRY_CAST`, fix
   names, casing and zip codes. No business logic yet.
4. **Model layer** (`02_core_model.sql`): decide the *grain* of each table (one row per order; one row per item),
   aggregate payments and reviews to the order grain *before* joining (otherwise joins multiply rows), compute
   delivery metrics, and add views that apply the analysis window.
5. **Quality checks** (`03_quality_checks.sql`): write a test for every assumption: keys are unique, joins lose
   nothing, revenue reconciles to the source. Make the pipeline stop if one fails.
6. **Analyses** (`sql/analysis/`): one question per file, results saved to CSV so they can be reviewed.
7. **Findings** (`reports/findings.md`): turn numbers into statements, recommendations and caveats.
8. **Dashboard** (`app/`): export small Parquet files, load them into DuckDB in the app, write each chart as a
   parameterised SQL query, add filters, tables and downloads.
9. **Tests** (`tests/`): check that the app's numbers match the SQL reports, that the SQL sandbox is safe, and
   that every page loads.
10. **Deploy** on Streamlit Community Cloud and link it from the resume.

## 10. Explaining it in an interview

### 30-second pitch

> "I built an end-to-end analytics project on 100,000 real orders from Olist, a Brazilian marketplace. I modelled
> the raw data into a star schema in SQL with 19 automated quality checks, answered 12 business questions, and
> published an interactive dashboard. The headline finding: late deliveries are only 7% of orders but cause a third
> of all 1–2 star reviews, and they're mostly caused by shipping between states. I also segmented customers with RFM
> and found that only 3% buy twice, so I recommended a second-purchase programme aimed at the two segments that
> hold 56% of revenue."

### 2-minute walkthrough (situation → task → action → result)

- **Situation:** Olist's data comes as 9 separate CSV files (1.55M rows) with traps: per-order customer IDs,
  duplicate reviews, partial months, split payments.
- **Task:** give leadership a trustworthy view of growth, customer satisfaction, retention and seller quality.
- **Action:** built a 3-layer SQL pipeline (staging → star schema → analysis) in DuckDB, wrote data quality tests
  that reconcile revenue to the cent, answered each business question in its own SQL file using CTEs and window
  functions, then built a 7-page Streamlit dashboard with filters, segment exports and a SQL playground, covered by
  34 tests and deployed publicly.
- **Result:** clear, quantified recommendations: fix the delivery promise (late → 2.27 ★ vs 4.29 ★), recruit
  sellers outside São Paulo (same-state orders are twice as fast), target the "High-value newcomers" and "At risk"
  segments (56% of revenue), and coach 35 low-rated high-volume sellers.

### Live demo script (3 minutes)

1. **Executive overview:** read the KPIs, point at the Black Friday peak, read the "What the data says" box.
2. Pick **RJ** in the state filter: "Rio is 13% of revenue, but 12% of its deliveries are late, almost three
   times São Paulo's rate." Then **Reset**.
3. **Delivery & reviews:** the bar chart that drops off a cliff once orders are late. "This is the key chart."
4. **Customers & RFM:** the segment chart (customers vs revenue), then download the "At risk" list: "Marketing
   could load this straight into an email tool."
5. **SQL playground:** run the "Best seller in each state" example: "Everything in the dashboard is SQL; you can
   check any number yourself."

### Questions you will probably get, with answers

**Q: Why DuckDB and not MySQL or PostgreSQL?**
A: This is analytical work (big scans and aggregations), which column-oriented databases like DuckDB are built for.
It runs inside Python with nothing to install and reads CSV/Parquet directly. The SQL is PostgreSQL-style, so it
moves to Postgres, BigQuery or Snowflake with small changes: a few DuckDB conveniences (`QUALIFY`, `arg_max`,
`GROUP BY ALL`, `median`, `date_diff`) have direct equivalents there (a `ROW_NUMBER()` subquery, `DISTINCT ON`,
explicit `GROUP BY` columns, `percentile_cont`, date arithmetic).

**Q: How do you know your numbers are right?**
A: Three layers. (1) 19 data-quality checks: unique keys, no rows lost in joins, and total revenue in the model
reconciles to the raw file to the cent; the pipeline stops if any critical check fails. (2) Tests that recompute
KPIs a second way and compare. (3) Tests that the dashboard's numbers equal the SQL reports' numbers.

**Q: What was the trickiest data issue?**
A: `customer_id`. Olist creates a new one for every order, so if you count it, every customer looks brand new and
repeat rate is 0%. The real person is `customer_unique_id`. Close second: reviews and payments have several rows per
order, so I aggregated them to one row per order *before* joining, otherwise joins multiply rows and inflate revenue.

**Q: How did you define revenue?**
A: GMV = item price + freight, for valid orders only (not canceled or unavailable, and at least one item). Payments
differ slightly from GMV in 247 orders because of instalment interest and vouchers, which I documented as a warning.

**Q: Why only Jan 2017 – Aug 2018?**
A: 2016 has a few hundred orders and a month with none; the export stops in early Sep 2018. Including partial
months would create fake growth and fake drops. The window is set in one place (`pipeline/config.py`).

**Q: Late deliveries correlate with bad reviews. Is it causation?**
A: It's observational data, so strictly it's an association. But the evidence is strong: a dose-response pattern
(the later, the worse), the monthly review score dips exactly when lateness spikes, and the gap (1.6–2.3 ★) shows up
in every state with at least 50 late orders. To
prove it, I'd run an experiment, for example more realistic delivery estimates on some routes, and compare reviews.

**Q: Explain your RFM segmentation.**
A: R = days since last order, F = number of orders, M = total spend. I scored R and M into quintiles with
`NTILE(5)`. Since 97% of customers have exactly one order, splitting F into quintiles is meaningless, so F is
one-time vs repeat. Rules then map scores to 7 segments, each with a recommended action. I adapted the textbook
method to the data instead of applying it blindly.

**Q: Which SQL features did you use?**
A: CTEs for readable steps; window functions: `LAG` for month-over-month growth, running `SUM() OVER` for the
Pareto curve, `NTILE` for RFM and seller deciles, `ROW_NUMBER` with `QUALIFY` to de-duplicate reviews, `RANK`;
`CASE` for bucketing; conditional aggregation with `FILTER (WHERE ...)`; and parameterised queries in the app to
prevent SQL injection.

**Q: How is the dashboard fast?**
A: The pipeline pre-cleans the data and exports compressed Parquet (~5 MB). The app loads it into an in-memory
DuckDB once, answers each chart with SQL, and caches results per filter combination.

**Q: Isn't a public SQL box dangerous?**
A: It runs on a separate locked-down connection: one `SELECT` at a time (checked by DuckDB's own parser), no file or
network access, settings frozen, limited memory and threads, a 15-second timeout and a 1,000-row cap. Tests try
`DROP`, `COPY`, `SET` and file reads and confirm they're blocked.

**Q: What would you do next?**
A: Analyse the Portuguese review text (what do 1-star reviews complain about?), build a model that predicts which
orders will be late at the time of purchase, estimate customer lifetime value, and move the pipeline to dbt with a
scheduler for daily refreshes.

**Q: What would you do with 100× more data?**
A: The same SQL runs on a cloud warehouse (BigQuery, Snowflake, MotherDuck). I'd partition by month, load
incrementally instead of rebuilding, and keep the dashboard on pre-aggregated tables.

## 11. Resume bullets

Pick 2–3, and put the live link next to the project title.

- Built an end-to-end analytics pipeline in **SQL (DuckDB) and Python** that models **1.5M+ raw rows** from 9 tables
  into a star schema, guarded by **19 automated data-quality checks** and **34 pytest tests**.
- Found that late deliveries (**6.8% of orders**) cause **33% of 1–2★ reviews** (2.27★ vs 4.29★ on time) and that
  interstate shipping doubles delivery time (15.1 vs 7.9 days); recommended route-level delivery estimates and
  regional seller recruitment.
- Segmented **94.7K customers** with RFM and cohort analysis, revealing a **3% repeat rate** and two segments
  holding **56% of revenue**; built a CSV export so marketing can target them directly.
- Designed and **deployed a 7-page interactive Streamlit dashboard** (filters, Pareto and cohort analyses,
  sandboxed SQL playground) on Streamlit Community Cloud.

## 12. Glossary

| Term | Meaning |
|---|---|
| **GMV** | Gross merchandise value: the total customers paid for items + shipping |
| **AOV** | Average order value = revenue ÷ orders |
| **Star schema** | Data model with central *fact* tables (events: orders, items) linked to *dimension* tables (who, what, where) |
| **Grain** | What one row of a table represents (here: one order, or one item) |
| **Staging layer** | Cleaned copy of the raw data, before business rules |
| **CTE** | `WITH name AS (...)`: a named sub-query that makes long SQL readable |
| **Window function** | A calculation across related rows without collapsing them, e.g. `LAG()`, `SUM() OVER (...)`, `NTILE()` |
| **RFM** | Recency, Frequency, Monetary: a classic customer segmentation method |
| **Cohort** | Customers grouped by the month of their first purchase, to track how many come back |
| **Pareto / 80-20** | When a small share of items (categories, sellers) makes most of the result |
| **Parquet** | A compressed, column-oriented file format for analytics |
| **Boleto** | A Brazilian bank-slip payment method |

## 13. Limitations and next steps

- The data is an anonymised 2016–2018 sample released by Olist, not the whole marketplace.
- There is no cost, marketing or web-traffic data, so profit, acquisition cost and conversion can't be measured.
- The delivery/review relationship is observational (see section 10).
- Next: review-text analysis, a late-delivery prediction model, customer lifetime value, dbt + scheduling.

## 14. Credits and license

- **Data:** [Brazilian E-Commerce Public Dataset by Olist](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce)
  on Kaggle, licensed **CC BY-NC-SA 4.0** (non-commercial, share-alike). The derived files in `data/app/` and
  `reports/results/` are shared under the same license.
- **Code:** MIT License (see [LICENSE](LICENSE)).

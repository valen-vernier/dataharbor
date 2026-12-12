# DataHarbor — Data model

This document is the source of truth for the star schema. Every fact declares
its **grain** explicitly. If code and this document disagree, the document wins
until an ADR changes it.

## 1. Layer overview

| Layer | Schema | Materialization | Contract |
|-------|--------|-----------------|----------|
| Raw | `raw` | append-only tables | technical columns only, no business logic |
| Staging | `staging` | views/tables | typed, normalized, deduplicated |
| Core | `core` | tables + snapshots | Kimball star schema |
| Marts | `marts` | dbt tables | business metrics |
| Meta | `meta` | tables | runs, rejected rows, drift, DQ |

Every raw table carries the technical columns:

| Column | Type | Meaning |
|--------|------|---------|
| `_batch_id` | text | deterministic batch identity (source + file/watermark) |
| `_loaded_at` | timestamptz | load timestamp |
| `_source` | text | logical source name (e.g. `files.customers`) |
| `_row_hash` | text | sha256 over business columns, for idempotency |

A unique constraint on `(_source, _batch_id, _row_hash)` makes reloads a no-op.

## 2. Source systems

| Source | Type | Entities |
|--------|------|----------|
| `files` | Drop folder (CSV/XLSX) | `customers`, `products`, `orders`, `payments` |
| `erp` | PostgreSQL (mock ERP schema) | `stores`, `inventory_snapshot` |
| `api` | Bundled mock REST API | `product_catalog` (versioned category snapshots) |

## 3. Dimensions

### `core.dim_date`

- **Grain**: one row per calendar day.
- **Key**: `date_sk` = `YYYYMMDD` integer (e.g. `20250131`).
- Attributes: `date`, `year`, `quarter`, `month`, `month_name_es`, `day`,
  `day_of_week`, `day_name_es`, `is_weekend`, `is_holiday`, `holiday_name`.
- Generated from `generate_series`; Argentine holidays come from the
  `arg_holidays` seed.

### `core.dim_customer` (SCD Type 2)

- **Grain**: one row per customer *version*.
- **Natural key**: `customer_id`. **Surrogate key**: `customer_sk`.
- Tracked attributes: `name`, `email`, `segment`, `city`, `province`.
- SCD columns: `valid_from` (date), `valid_to` (date, exclusive), `is_current`.
- Inferred member: `customer_sk = -1`, name `Unknown / Desconocido`, current.
- Source: `staging.stg_files__customers`, snapshot
  `snap_customers` strategy `timestamp` on `updated_at`.

### `core.dim_product` (SCD Type 2)

- **Grain**: one row per product *version*.
- **Natural key**: `product_id`. **Surrogate key**: `product_sk`.
- Tracked attributes: `sku`, `name`, `category`, `base_price`.
- SCD columns: `valid_from`, `valid_to`, `is_current`.
- Inferred member: `product_sk = -1`, category `Unknown`.
- Source: `staging.stg_files__products` plus the API catalog
  (`staging.stg_api__product_catalog`) for historical versions. Snapshot
  `snap_products`.

### `core.dim_store`

- **Grain**: one row per store.
- **Key**: `store_sk`. Natural key: `store_id`.
- Attributes: `name`, `city`, `province`, `opened_at`, `is_active`.
- Inferred member: `store_sk = -1`.

### `core.dim_currency`

- **Grain**: one row per ISO currency.
- **Key**: `currency_sk`. Natural key: `currency_code` (`ARS`, `USD`).
- Attributes: `currency_name`, `symbol`.

## 4. Facts

### `core.fact_sales`

- **Grain**: one row per **order line** (`order_id`, `line_number`).
- Partitioned monthly by `order_date` (range partition).
- Foreign keys: `date_sk`, `customer_sk`, `product_sk`, `store_sk`,
  `currency_sk`.
- Business key: `order_line_id = order_id || ':' || line_number`.
- Measures and their currency:
  | Column | Currency | Definition |
  |--------|----------|------------|
  | `quantity` | units | Ordered units (can be negative for returns). |
  | `unit_price` | transaction currency | Price per unit in `currency_code`. |
  | `discount_pct` | percent | Line discount, `0`-`100`. |
  | `gross_amount` | transaction currency | `quantity * unit_price`. |
  | `net_amount` | transaction currency | `gross_amount * (1 - discount_pct / 100)`. |
  | `cost_amount` | ARS | `quantity * dim_product.cost_price`; product cost is stored in ARS. |
  | `margin_amount` | ARS | `amount_ars - cost_amount`. |
  | `fx_rate_to_ars` | ARS per transaction-currency unit | ARS units per one unit of `currency_code` on `order_date`. |
  | `amount_ars` | ARS | `net_amount * fx_rate_to_ars`; canonical revenue measure. |
  | `amount_usd` | USD-equivalent | `amount_ars / USD rate_to_ars` for the same date. This is populated for **every** line, including ARS-denominated lines. |
- **Do not add `gross_amount` or `net_amount` across currencies.** They are
  transaction-currency measures; use `amount_ars` for the canonical total.
- `sum(amount_usd)` is a **USD-equivalent total across all lines**, not only
  revenue originally denominated in USD. For USD-denominated revenue, use
  `mart_sales_currency.revenue_usd_denominated_ars` or filter
  `fact_sales.currency_code = 'USD'` before converting to USD.
- Quality flags: `is_negative_quantity`, `is_price_outlier` (unit price,
  normalized to ARS, deviates more than 50% from the product base price at
  `order_date`), `is_missing_customer`, `is_missing_product`,
  `is_missing_fx_rate`.
- Late-arriving dimensions resolve to the inferred member (`-1`); the order
  line is still loaded and flagged with `is_missing_customer` /
  `is_missing_product` (warning, not drop).
- SCD2: the customer/product version is chosen by the version valid at
  `order_date`.

### `core.fact_payments`

- **Grain**: one row per **payment** (`payment_id`).
- Partitioned monthly by `payment_date`.
- Foreign keys: `date_sk`, `customer_sk`, `currency_sk`.
- Attributes: `order_id`, `payment_method`, `status`.
- Measures and their currency:
  | Column | Currency | Definition |
  |--------|----------|------------|
  | `amount` | transaction currency | Payment amount in `currency_code`. |
  | `fx_rate_to_ars` | ARS per transaction-currency unit | ARS units per one unit of `currency_code` on `payment_date`. |
  | `amount_ars` | ARS | `amount * fx_rate_to_ars`; canonical payment total. |
  | `amount_usd` | USD-equivalent | `amount_ars / USD rate_to_ars` on `payment_date`; populated for every payment. |

### `core.fact_inventory_snapshot`

- **Grain**: one row per **product × store × snapshot_date** (periodic
  snapshot).
- Partitioned monthly by `snapshot_date`.
- Foreign keys: `date_sk`, `product_sk`, `store_sk`.
- Measures and their currency:
  | Column | Currency | Definition |
  |--------|----------|------------|
  | `quantity_on_hand` | units | Snapshot stock quantity. |
  | `unit_cost` | ARS/unit | Product cost at the snapshot date; costs are stored in ARS. |
  | `inventory_value` | ARS | `quantity_on_hand * unit_cost`. |

## 5. Currency conversion

- `dbt/seeds/exchange_rates.csv` (`seed_exchange_rates`) contains **USD-only**
  monthly observations: `date`, `currency_code = 'USD'`, `rate_to_ars`, where
  the rate is ARS units per one USD.
- `staging.stg_seed__exchange_rates_daily` expands the seed to one row per
  calendar day between `date_start` and `date_end`: ARS rows are generated with
  `rate_to_ars = 1.0`; USD rows carry forward the most recent seed observation
  on or before that day.
- `fact_sales.amount_ars = net_amount * fx_rate_to_ars`.
- `fact_sales.amount_usd = amount_ars / rate_usd_ars` using the same date's USD
  rate. A USD sale therefore has `amount_usd` equal to its transaction-currency
  `net_amount`; an ARS sale also has a USD-equivalent `amount_usd`.
- Facts join the staging table on the exact event date. If the date is outside
  the generated calendar, or no prior USD seed rate exists, `fx_rate_to_ars`
  defaults to `1.0`, the row is flagged with `is_missing_fx_rate`, and a DQ
  alert is raised (no silent data loss).
- The standard and performance datasets were cross-checked directly: ARS- and
  USD-denominated revenue was reconciled separately and the totals are recorded
  in `docs/PROJECT_FACTS.md`.

### 5.1 Canonical revenue rule

`core.fact_sales` has **no `revenue` column**. Its revenue measures are
`amount_ars` (canonical ARS total) and `amount_usd` (USD-equivalent total across
all lines). The transaction-currency `net_amount` must not be summed across ARS
and USD rows. USD-denominated revenue is exposed separately through
`mart_sales_currency.revenue_usd_denominated_ars`.

In `marts`, every unqualified revenue or margin metric is in **ARS**:

- `revenue` = `sum(amount_ars)` (ARS).
- `gross_revenue` = `sum(gross_amount * fx_rate_to_ars)` (ARS).
- `cost` = `sum(cost_amount)` (ARS).
- `margin` = `sum(margin_amount)` = `revenue - cost` (ARS).
- `avg_ticket` and `avg_unit_cost` are ARS.
- `revenue_ars` is the explicit alias of `revenue`; both are ARS.
- `revenue_usd` is USD. `revenue_ars_denominated` and
  `revenue_usd_denominated_ars` are ARS conversions of lines originally
  denominated in ARS and USD respectively.

## 6. Marts

All unqualified money metrics below are ARS unless the column name says
otherwise. `revenue` and `revenue_ars` are the same ARS value; the explicit
suffix is preferred in new SQL. Shares and percentages are unitless ratios.

| Model | Metric | Unit | Definition |
|-------|--------|------|------------|
| `mart_sales_daily` | `gross_revenue` | ARS | `sum(gross_amount * fx_rate_to_ars)` |
| `mart_sales_daily` | `revenue` | ARS | `sum(amount_ars)` |
| `mart_sales_daily` | `margin` | ARS | `sum(margin_amount)` |
| `mart_sales_daily` | `margin_pct` | ratio | `margin / revenue` |
| `mart_sales_daily` | `revenue_ars` | ARS | `sum(amount_ars)`; explicit alias of `revenue` |
| `mart_sales_daily` | `revenue_usd` | USD-equivalent | `sum(amount_usd)` across all lines |
| `mart_sales_monthly` | `revenue` | ARS | `sum(amount_ars)` |
| `mart_sales_monthly` | `margin` | ARS | `sum(margin_amount)` |
| `mart_sales_monthly` | `margin_pct` | ratio | `margin / revenue` |
| `mart_sales_monthly` | `avg_ticket` | ARS | `revenue / order_count` |
| `mart_sales_monthly` | `revenue_ars` | ARS | `sum(amount_ars)`; explicit alias of `revenue` |
| `mart_sales_monthly` | `revenue_usd` | USD-equivalent | `sum(amount_usd)` across all lines |
| `mart_product_margin` | `revenue` | ARS | `sum(amount_ars)` |
| `mart_product_margin` | `cost` | ARS | `sum(cost_amount)` |
| `mart_product_margin` | `margin` | ARS | `sum(margin_amount)` |
| `mart_product_margin` | `margin_pct` | ratio | `margin / revenue` |
| `mart_product_margin` | `avg_unit_cost` | ARS/unit | `cost / units` |
| `mart_product_abc` | `revenue` | ARS | `sum(amount_ars)` per product |
| `mart_product_abc` | `total_revenue` | ARS | total product revenue in the ranking |
| `mart_product_abc` | `revenue_share` | ratio | `revenue / total_revenue` |
| `mart_product_abc` | `cumulative_share` | ratio | cumulative revenue share, clamped to `[0, 1]` |
| `mart_customer_rfm` | `monetary` | ARS | `sum(amount_ars)` per customer |
| `mart_sales_currency` | `revenue_ars_denominated` | ARS | ARS-converted revenue from rows whose transaction currency is ARS |
| `mart_sales_currency` | `revenue_usd_denominated_ars` | ARS | ARS-converted revenue from rows whose transaction currency is USD |
| `mart_sales_currency` | `revenue_ars` | ARS | `sum(amount_ars)` across both currencies |
| `mart_sales_currency` | `revenue_usd` | USD-equivalent | `sum(amount_usd)` across both currencies |
| `mart_sales_currency` | `usd_share` | ratio | `revenue_usd_denominated_ars / revenue_ars` |
| `mart_inventory` | `unit_cost` | ARS/unit | Latest snapshot unit cost |
| `mart_inventory` | `inventory_value` | ARS | `quantity_on_hand * unit_cost` |

Grain and purpose:

| Model | Grain | Purpose |
|-------|-------|---------|
| `mart_sales_daily` | day + store | revenue, orders, units, margin |
| `mart_sales_monthly` | month + store | monthly trend, ARS + USD |
| `mart_product_margin` | product + month | revenue, cost, margin %, ABC |
| `mart_product_abc` | product | ABC classification by cumulative revenue |
| `mart_customer_rfm` | customer | recency, frequency, monetary + segment |
| `mart_cohort_retention` | cohort month + month offset | retention matrix |
| `mart_sales_currency` | month | ARS vs USD revenue |
| `mart_inventory` | product + store (latest) | current stock, reorder flag |

ABC rule: sort products by ARS revenue desc, cumulative share <= 80% -> A,
<= 95% -> B, else C. RFM: quintile scores 1-5 per dimension; segment labels in
Spanish. Cohort retention: cohort = first purchase month, retention by month
offset.

## 7. Data quality model

- `meta.pipeline_runs(run_id, stage, status, rows_read, rows_written,
  rows_rejected, started_at, finished_at, duration_ms, details jsonb)`.
- `meta.rejected_rows(run_id, source, batch_id, row_hash, reason, payload
  jsonb, created_at)`.
- `meta.schema_drift(run_id, source, column_name, drift_type, expected,
  observed, severity, created_at)`.
- `meta.dq_results(run_id, check_name, layer, status, observed, expected,
  details jsonb, created_at)`.

## 8. Keys and conventions

- Surrogate keys are deterministic integers assigned with `row_number()` over
  the natural key (and `valid_from` for SCD2). Inferred members are `-1`.
- Natural keys are preserved on every dimension for lineage and tests.
- All facts reference dimensions by surrogate key; no natural keys in facts.
- Date keys are `YYYYMMDD` integers; the FX seed joins on the real `date`.

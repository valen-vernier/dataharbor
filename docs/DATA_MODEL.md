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
| Marts | `marts` | tables + materialized views | business metrics |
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
- Measures: `quantity`, `unit_price`, `discount_pct`, `gross_amount`,
  `net_amount`, `cost_amount`, `margin_amount`, `fx_rate_to_ars`,
  `amount_ars`, `amount_usd`.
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
- Measures: `amount`, `fx_rate_to_ars`, `amount_ars`, `amount_usd`.
- Attributes: `order_id`, `payment_method`, `status`.

### `core.fact_inventory_snapshot`

- **Grain**: one row per **product × store × snapshot_date** (periodic
  snapshot).
- Partitioned monthly by `snapshot_date`.
- Foreign keys: `date_sk`, `product_sk`, `store_sk`.
- Measures: `quantity_on_hand`, `unit_cost`, `inventory_value`.

## 5. Currency conversion

- `seed_exchange_rates(date, currency_code, rate_to_ars)`.
- `fact_sales.amount_ars = net_amount * fx_rate_to_ars` when the sale currency
  is ARS and rate is 1; when USD, the USD→ARS rate for the order date applies.
- `amount_usd = amount_ars / rate_usd_ars` using the same date's USD rate.
- Missing rate falls back to the most recent prior rate; if none exists,
  `fx_rate_to_ars` defaults to `1.0`, the row is flagged with
  `is_missing_fx_rate`, and a DQ alert is raised (no silent data loss).

## 6. Marts

| Model | Grain | Purpose |
|-------|-------|---------|
| `mart_sales_daily` | day × store | revenue, orders, units, margin |
| `mart_sales_monthly` | month × store | monthly trend, ARS + USD |
| `mart_product_margin` | product × month | revenue, cost, margin %, ABC |
| `mart_product_abc` | product | ABC classification by cumulative revenue |
| `mart_customer_rfm` | customer | recency, frequency, monetary + segment |
| `mart_cohort_retention` | cohort month × month offset | retention matrix |
| `mart_sales_currency` | month | ARS vs USD revenue |
| `mart_inventory` | product × store (latest) | current stock, reorder flag |

ABC rule: sort products by revenue desc, cumulative share ≤ 80% → A, ≤ 95% → B,
else C. RFM: quintile scores 1–5 per dimension; segment labels in Spanish.
Cohort retention: cohort = first purchase month, retention by month offset.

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

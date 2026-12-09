\echo === Q1 fact_sales: one year, partition pruning + aggregate
EXPLAIN (ANALYZE, BUFFERS)
SELECT
    date_trunc('month', order_date) AS month,
    round(sum(amount_ars), 2) AS revenue_ars
FROM core.fact_sales
WHERE order_date >= DATE '2026-01-01' AND order_date < DATE '2027-01-01'
GROUP BY 1
ORDER BY 1;

\echo === Q2 fact_sales: selective product_sk lookup
EXPLAIN (ANALYZE, BUFFERS)
SELECT
    count(*) AS lines,
    round(sum(amount_ars), 2) AS revenue_ars
FROM core.fact_sales
WHERE product_sk = 202872479643300484;

\echo === Q3 fact_sales: order_id lookup
EXPLAIN (ANALYZE, BUFFERS)
SELECT
    order_id,
    count(*) AS lines,
    round(sum(amount_ars), 2) AS revenue_ars
FROM core.fact_sales
WHERE order_id = 'ORD000000035'
GROUP BY order_id;

\echo === Q4 fact_sales: store + one month
EXPLAIN (ANALYZE, BUFFERS)
SELECT
    order_date,
    round(sum(amount_ars), 2) AS revenue_ars
FROM core.fact_sales
WHERE
    store_sk = 578677625874587664
    AND order_date >= DATE '2026-11-01'
    AND order_date < DATE '2026-12-01'
GROUP BY order_date
ORDER BY order_date;

\echo === Q5 fact_payments: order_id lookup
EXPLAIN (ANALYZE, BUFFERS)
SELECT
    count(*) AS payments,
    round(sum(amount_ars), 2) AS paid_ars
FROM core.fact_payments
WHERE order_id = 'ORD000000035';

\echo === Q6 fact_inventory_snapshot: product + store latest
EXPLAIN (ANALYZE, BUFFERS)
SELECT
    snapshot_date,
    quantity_on_hand,
    inventory_value
FROM core.fact_inventory_snapshot
WHERE product_sk = 155716119501020455 AND store_sk = 416221417832341740
ORDER BY snapshot_date DESC
LIMIT 1;

\echo === Q7 mart_sales_daily: store + one month dashboard range
EXPLAIN (ANALYZE, BUFFERS)
SELECT *
FROM marts.mart_sales_daily
WHERE store_id = 'ST001'
    AND order_date >= DATE '2026-11-01'
    AND order_date < DATE '2026-12-01'
ORDER BY order_date;

\echo === Q8 mart_sales_monthly: store + year dashboard filter
EXPLAIN (ANALYZE, BUFFERS)
SELECT *
FROM marts.mart_sales_monthly
WHERE store_id = 'ST001' AND month_yyyymm >= '2026-01' AND month_yyyymm <= '2026-12'
ORDER BY month_sort;

\echo === Q9 mart_product_margin: product dashboard filter
EXPLAIN (ANALYZE, BUFFERS)
SELECT *
FROM marts.mart_product_margin
WHERE product_id = 'PROD0470' AND month_yyyymm >= '2026-01'
ORDER BY month_yyyymm;

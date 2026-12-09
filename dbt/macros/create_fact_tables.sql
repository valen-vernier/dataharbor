{% macro create_fact_tables() %}
    {% set start = var('fact_start', '2020-01-01') %}
    {% set end = var('fact_end', '2029-12-01') %}
    {% set schema_prefix = var('schema_prefix', '') %}
    {% set core = schema_prefix ~ 'core' %}

    {% set create_partition_function %}
        CREATE OR REPLACE FUNCTION {{ core }}.ensure_monthly_partitions(
            parent regclass, start_date date, end_date date, prefix text
        ) RETURNS void AS $$
        DECLARE
            m date;
            child text;
        BEGIN
            FOR m IN
                SELECT generate_series(
                    date_trunc('month', start_date),
                    date_trunc('month', end_date),
                    interval '1 month'
                )::date
            LOOP
                child := prefix || to_char(m, 'YYYYMM');
                IF to_regclass(child) IS NULL THEN
                    EXECUTE format(
                        'CREATE TABLE %s PARTITION OF %s FOR VALUES FROM (%L) TO (%L)',
                        child, parent, m, m + interval '1 month'
                    );
                END IF;
            END LOOP;
        END;
        $$ LANGUAGE plpgsql;
    {% endset %}
    {% do run_query(create_partition_function) %}

    {% set create_sales %}
        CREATE TABLE IF NOT EXISTS {{ core }}.fact_sales (
            order_line_id text NOT NULL,
            order_id text NOT NULL,
            line_number integer NOT NULL,
            order_date date NOT NULL,
            date_sk integer NOT NULL,
            customer_sk bigint NOT NULL,
            product_sk bigint NOT NULL,
            store_sk bigint NOT NULL,
            currency_sk bigint NOT NULL,
            currency_code text NOT NULL,
            quantity integer NOT NULL,
            unit_price numeric(14, 2) NOT NULL,
            discount_pct numeric(5, 2) NOT NULL,
            gross_amount numeric(16, 2) NOT NULL,
            net_amount numeric(16, 2) NOT NULL,
            cost_amount numeric(16, 2) NOT NULL,
            margin_amount numeric(16, 2) NOT NULL,
            fx_rate_to_ars numeric(18, 6) NOT NULL,
            amount_ars numeric(18, 2) NOT NULL,
            amount_usd numeric(18, 2) NOT NULL,
            is_negative_quantity boolean NOT NULL DEFAULT false,
            is_price_outlier boolean NOT NULL DEFAULT false,
            is_missing_customer boolean NOT NULL DEFAULT false,
            is_missing_product boolean NOT NULL DEFAULT false,
            is_missing_fx_rate boolean NOT NULL DEFAULT false,
            _loaded_at timestamptz NOT NULL DEFAULT now()
        ) PARTITION BY RANGE (order_date);
    {% endset %}
    {% do run_query(create_sales) %}
    {% set ensure_sales_partitions %}
        SELECT {{ core }}.ensure_monthly_partitions(
            '{{ core }}.fact_sales'::regclass,
            '{{ start }}'::date,
            '{{ end }}'::date,
            '{{ core }}.fact_sales_'
        )
    {% endset %}
    {% do run_query(ensure_sales_partitions) %}
    {% do run_query("CREATE TABLE IF NOT EXISTS " ~ core ~ ".fact_sales_default PARTITION OF " ~ core ~ ".fact_sales DEFAULT") %}

    {% set create_payments %}
        CREATE TABLE IF NOT EXISTS {{ core }}.fact_payments (
            payment_id text NOT NULL,
            order_id text NOT NULL,
            payment_date date NOT NULL,
            date_sk integer NOT NULL,
            customer_sk bigint NOT NULL,
            currency_sk bigint NOT NULL,
            currency_code text NOT NULL,
            payment_method text,
            status text,
            amount numeric(14, 2) NOT NULL,
            fx_rate_to_ars numeric(18, 6) NOT NULL,
            amount_ars numeric(18, 2) NOT NULL,
            amount_usd numeric(18, 2) NOT NULL,
            is_missing_customer boolean NOT NULL DEFAULT false,
            is_missing_fx_rate boolean NOT NULL DEFAULT false,
            _loaded_at timestamptz NOT NULL DEFAULT now()
        ) PARTITION BY RANGE (payment_date);
    {% endset %}
    {% do run_query(create_payments) %}
    {% set ensure_payment_partitions %}
        SELECT {{ core }}.ensure_monthly_partitions(
            '{{ core }}.fact_payments'::regclass,
            '{{ start }}'::date,
            '{{ end }}'::date,
            '{{ core }}.fact_payments_'
        )
    {% endset %}
    {% do run_query(ensure_payment_partitions) %}
    {% do run_query("CREATE TABLE IF NOT EXISTS " ~ core ~ ".fact_payments_default PARTITION OF " ~ core ~ ".fact_payments DEFAULT") %}

    {% set create_inventory %}
        CREATE TABLE IF NOT EXISTS {{ core }}.fact_inventory_snapshot (
            snapshot_date date NOT NULL,
            date_sk integer NOT NULL,
            product_sk bigint NOT NULL,
            store_sk bigint NOT NULL,
            quantity_on_hand integer NOT NULL,
            unit_cost numeric(14, 2) NOT NULL,
            inventory_value numeric(18, 2) NOT NULL,
            is_missing_product boolean NOT NULL DEFAULT false,
            is_missing_store boolean NOT NULL DEFAULT false,
            _loaded_at timestamptz NOT NULL DEFAULT now()
        ) PARTITION BY RANGE (snapshot_date);
    {% endset %}
    {% do run_query(create_inventory) %}
    {% set ensure_inventory_partitions %}
        SELECT {{ core }}.ensure_monthly_partitions(
            '{{ core }}.fact_inventory_snapshot'::regclass,
            '{{ start }}'::date,
            '{{ end }}'::date,
            '{{ core }}.fact_inventory_snapshot_'
        )
    {% endset %}
    {% do run_query(ensure_inventory_partitions) %}
    {% do run_query("CREATE TABLE IF NOT EXISTS " ~ core ~ ".fact_inventory_snapshot_default PARTITION OF " ~ core ~ ".fact_inventory_snapshot DEFAULT") %}

    {% set create_indexes %}
        CREATE INDEX IF NOT EXISTS fact_sales_order_date_brin
            ON {{ core }}.fact_sales USING brin (order_date);
        CREATE INDEX IF NOT EXISTS fact_sales_date_sk_idx
            ON {{ core }}.fact_sales (date_sk);
        CREATE INDEX IF NOT EXISTS fact_sales_customer_sk_idx
            ON {{ core }}.fact_sales (customer_sk);
        CREATE INDEX IF NOT EXISTS fact_sales_product_sk_idx
            ON {{ core }}.fact_sales (product_sk);
        CREATE INDEX IF NOT EXISTS fact_sales_store_sk_order_date_idx
            ON {{ core }}.fact_sales (store_sk, order_date);
        CREATE INDEX IF NOT EXISTS fact_sales_order_id_idx
            ON {{ core }}.fact_sales (order_id);

        CREATE INDEX IF NOT EXISTS fact_payments_payment_date_brin
            ON {{ core }}.fact_payments USING brin (payment_date);
        CREATE INDEX IF NOT EXISTS fact_payments_date_sk_idx
            ON {{ core }}.fact_payments (date_sk);
        CREATE INDEX IF NOT EXISTS fact_payments_customer_sk_idx
            ON {{ core }}.fact_payments (customer_sk);
        CREATE INDEX IF NOT EXISTS fact_payments_order_id_idx
            ON {{ core }}.fact_payments (order_id);

        CREATE INDEX IF NOT EXISTS fact_inventory_snapshot_date_brin
            ON {{ core }}.fact_inventory_snapshot USING brin (snapshot_date);
        CREATE INDEX IF NOT EXISTS fact_inventory_snapshot_date_sk_idx
            ON {{ core }}.fact_inventory_snapshot (date_sk);
        CREATE INDEX IF NOT EXISTS fact_inventory_snapshot_product_store_idx
            ON {{ core }}.fact_inventory_snapshot (product_sk, store_sk, snapshot_date);
    {% endset %}
    {% do run_query(create_indexes) %}
{% endmacro %}

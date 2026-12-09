{{ config(
    materialized='incremental',
    incremental_strategy='delete+insert',
    unique_key=['order_line_id', 'order_date'],
    on_schema_change='append_new_columns',
    full_refresh=false
) }}

with orders as (

    select orders.* from {{ ref('stg_files__orders') }} as orders
    {% if is_incremental() %}
        where orders.order_date >= (
            select coalesce(max(existing.order_date) - 30, '1900-01-01'::date)
            from {{ this }} as existing
        )
    {% endif %}

),

customers as (

    select customer_sk, customer_id, valid_from, valid_to
    from {{ ref('dim_customer') }}
    where customer_id <> 'UNKNOWN'

),

products as (

    select product_sk, product_id, valid_from, valid_to, base_price, cost_price
    from {{ ref('dim_product') }}
    where product_id <> 'UNKNOWN'

),

stores as (

    select store_sk, store_id
    from {{ ref('dim_store') }}
    where store_id <> 'UNKNOWN'

),

currencies as (

    select currency_sk, currency_code
    from {{ ref('dim_currency') }}

),

fx as (

    select date, currency_code, rate_to_ars
    from {{ ref('stg_seed__exchange_rates_daily') }}

),

joined as (

    select
        o.order_line_id,
        o.order_id,
        o.line_number,
        o.order_date,
        to_char(o.order_date, 'YYYYMMDD')::integer as date_sk,
        coalesce(c.customer_sk, -1) as customer_sk,
        coalesce(p.product_sk, -1) as product_sk,
        coalesce(s.store_sk, -1) as store_sk,
        coalesce(cur.currency_sk, -1) as currency_sk,
        o.currency_code,
        o.quantity,
        o.unit_price,
        o.discount_pct,
        round(o.quantity * o.unit_price, 2) as gross_amount,
        round(o.quantity * o.unit_price * (1 - o.discount_pct / 100.0), 2) as net_amount,
        round(
            round(o.quantity * o.unit_price * (1 - o.discount_pct / 100.0), 2)
            * coalesce(fx.rate_to_ars, 1.0),
            2
        ) as amount_ars,
        round(o.quantity * coalesce(p.cost_price, 0), 2) as cost_amount,
        fx.rate_to_ars,
        o.is_negative_quantity,
        (
            p.base_price is not null
            and p.base_price > 0
            and abs(
                o.unit_price * coalesce(fx.rate_to_ars, 1.0) - p.base_price
            ) / p.base_price > 0.5
        ) as is_price_outlier,
        (c.customer_sk is null) as is_missing_customer,
        (p.product_sk is null) as is_missing_product,
        (fx.rate_to_ars is null) as is_missing_fx_rate
    from orders as o
    left join customers as c
        on
            o.customer_id = c.customer_id
            and o.order_date >= c.valid_from
            and o.order_date <= c.valid_to
    left join products as p
        on
            o.product_id = p.product_id
            and o.order_date >= p.valid_from
            and o.order_date <= p.valid_to
    left join stores as s
        on o.store_id = s.store_id
    left join currencies as cur
        on o.currency_code = cur.currency_code
    left join fx
        on
            o.order_date = fx.date
            and o.currency_code = fx.currency_code

),

final as (

    select
        joined.order_line_id,
        joined.order_id,
        joined.line_number,
        joined.order_date,
        joined.date_sk,
        joined.customer_sk,
        joined.product_sk,
        joined.store_sk,
        joined.currency_sk,
        joined.currency_code,
        joined.quantity,
        joined.unit_price,
        joined.discount_pct,
        joined.gross_amount,
        joined.net_amount,
        joined.cost_amount,
        round(joined.amount_ars - joined.cost_amount, 2) as margin_amount,
        coalesce(joined.rate_to_ars, 1.0) as fx_rate_to_ars,
        joined.amount_ars,
        round(
            joined.amount_ars / nullif(usd.rate_to_ars, 0),
            2
        ) as amount_usd,
        joined.is_negative_quantity,
        joined.is_price_outlier,
        joined.is_missing_customer,
        joined.is_missing_product,
        joined.is_missing_fx_rate,
        now() as _loaded_at
    from joined
    left join fx as usd
        on
            joined.order_date = usd.date
            and usd.currency_code = 'USD'

)

select * from final

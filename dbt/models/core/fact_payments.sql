{{ config(
    materialized='incremental',
    incremental_strategy='delete+insert',
    unique_key=['payment_id', 'payment_date'],
    on_schema_change='append_new_columns',
    full_refresh=false
) }}

with payments as (

    select payments.* from {{ ref('stg_files__payments') }} as payments
    {% if is_incremental() %}
        where payments.payment_date >= (
            select coalesce(max(existing.payment_date) - 30, '1900-01-01'::date)
            from {{ this }} as existing
        )
    {% endif %}

),

orders as (

    select
        order_id,
        min(customer_id) as customer_id
    from {{ ref('stg_files__orders') }}
    group by order_id

),

customers as (

    select customer_sk, customer_id, valid_from, valid_to
    from {{ ref('dim_customer') }}
    where customer_id <> 'UNKNOWN'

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
        p.payment_id,
        p.order_id,
        p.payment_date,
        to_char(p.payment_date, 'YYYYMMDD')::integer as date_sk,
        coalesce(c.customer_sk, -1) as customer_sk,
        coalesce(cur.currency_sk, -1) as currency_sk,
        p.currency_code,
        p.payment_method,
        p.status,
        p.amount,
        fx.rate_to_ars,
        (c.customer_sk is null) as is_missing_customer,
        (fx.rate_to_ars is null) as is_missing_fx_rate
    from payments as p
    left join orders as o
        on p.order_id = o.order_id
    left join customers as c
        on
            o.customer_id = c.customer_id
            and p.payment_date >= c.valid_from
            and p.payment_date <= c.valid_to
    left join currencies as cur
        on p.currency_code = cur.currency_code
    left join fx
        on
            p.payment_date = fx.date
            and p.currency_code = fx.currency_code

),

final as (

    select
        joined.payment_id,
        joined.order_id,
        joined.payment_date,
        joined.date_sk,
        joined.customer_sk,
        joined.currency_sk,
        joined.currency_code,
        joined.payment_method,
        joined.status,
        joined.amount,
        coalesce(joined.rate_to_ars, 1.0) as fx_rate_to_ars,
        round(joined.amount * coalesce(joined.rate_to_ars, 1.0), 2) as amount_ars,
        round(
            joined.amount * coalesce(joined.rate_to_ars, 1.0) / nullif(usd.rate_to_ars, 0),
            2
        ) as amount_usd,
        joined.is_missing_customer,
        joined.is_missing_fx_rate,
        now() as _loaded_at
    from joined
    left join fx as usd
        on
            joined.payment_date = usd.date
            and usd.currency_code = 'USD'

)

select * from final

with usd_rates as (

    select
        date,
        rate_to_ars
    from {{ ref('stg_seed__exchange_rates_daily') }}
    where currency_code = 'USD'

),

sales as (

    select
        'fact_sales' as source_model,
        f.order_line_id as row_id
    from {{ ref('fact_sales') }} as f
    left join usd_rates as u
        on f.order_date = u.date
    where
        abs(f.gross_amount - round(f.quantity * f.unit_price, 2)) > 0.01
        or abs(
            f.net_amount
            - round(f.quantity * f.unit_price * (1 - f.discount_pct / 100.0), 2)
        ) > 0.01
        or abs(f.amount_ars - round(f.net_amount * f.fx_rate_to_ars, 2)) > 0.01
        or abs(f.margin_amount - round(f.amount_ars - f.cost_amount, 2)) > 0.01
        or f.amount_usd is distinct from round(
            f.amount_ars / nullif(u.rate_to_ars, 0),
            2
        )
        or (
            f.currency_code = 'USD'
            and abs(f.amount_usd - f.net_amount) > 0.01
        )

),

payments as (

    select
        'fact_payments' as source_model,
        p.payment_id as row_id
    from {{ ref('fact_payments') }} as p
    left join usd_rates as u
        on p.payment_date = u.date
    where
        abs(p.amount_ars - round(p.amount * p.fx_rate_to_ars, 2)) > 0.01
        or p.amount_usd is distinct from round(
            p.amount_ars / nullif(u.rate_to_ars, 0),
            2
        )
        or (
            p.currency_code = 'USD'
            and abs(p.amount_usd - p.amount) > 0.01
        )

),

inventory as (

    select
        'fact_inventory_snapshot' as source_model,
        f.snapshot_date::text || ':' || f.product_sk::text || ':'
        || f.store_sk::text as row_id
    from {{ ref('fact_inventory_snapshot') }} as f
    where
        abs(
            f.inventory_value - round(f.quantity_on_hand * f.unit_cost, 2)
        ) > 0.01

),

currency_mart as (

    select
        'mart_sales_currency' as source_model,
        month_yyyymm as row_id
    from {{ ref('mart_sales_currency') }}
    where
        abs(
            revenue_ars_denominated
            + revenue_usd_denominated_ars
            - revenue_ars
        ) > 0.01
        or revenue_usd_denominated_ars > revenue_ars

)

select * from sales
union all
select * from payments
union all
select * from inventory
union all
select * from currency_mart

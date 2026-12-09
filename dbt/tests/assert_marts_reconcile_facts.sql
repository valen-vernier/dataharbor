with fact as (

    select
        round(sum(amount_ars), 2) as revenue,
        round(sum(margin_amount), 2) as margin,
        round(sum(amount_ars), 2) as revenue_ars,
        round(sum(amount_usd), 2) as revenue_usd
    from {{ ref('fact_sales') }}

),

daily as (

    select
        round(sum(revenue), 2) as revenue,
        round(sum(margin), 2) as margin,
        round(sum(revenue_ars), 2) as revenue_ars,
        round(sum(revenue_usd), 2) as revenue_usd
    from {{ ref('mart_sales_daily') }}

),

monthly as (

    select
        round(sum(revenue), 2) as revenue,
        round(sum(margin), 2) as margin,
        round(sum(revenue_ars), 2) as revenue_ars,
        round(sum(revenue_usd), 2) as revenue_usd
    from {{ ref('mart_sales_monthly') }}

),

currency as (

    select
        round(sum(revenue_ars), 2) as revenue_ars,
        round(sum(revenue_usd), 2) as revenue_usd
    from {{ ref('mart_sales_currency') }}

),

product as (

    select
        round(sum(revenue), 2) as revenue,
        round(sum(margin), 2) as margin
    from {{ ref('mart_product_margin') }}

)

select
    f.revenue as fact_revenue,
    d.revenue as daily_revenue,
    m.revenue as monthly_revenue,
    p.revenue as product_revenue,
    f.margin as fact_margin,
    d.margin as daily_margin,
    m.margin as monthly_margin,
    p.margin as product_margin,
    f.revenue_ars as fact_revenue_ars,
    d.revenue_ars as daily_revenue_ars,
    m.revenue_ars as monthly_revenue_ars,
    c.revenue_ars as currency_revenue_ars,
    f.revenue_usd as fact_revenue_usd,
    d.revenue_usd as daily_revenue_usd,
    m.revenue_usd as monthly_revenue_usd,
    c.revenue_usd as currency_revenue_usd
from fact as f
cross join daily as d
cross join monthly as m
cross join currency as c
cross join product as p
where
    f.revenue <> d.revenue
    or f.revenue <> m.revenue
    or f.revenue <> p.revenue
    or f.margin <> d.margin
    or f.margin <> m.margin
    or f.margin <> p.margin
    or f.revenue_ars <> d.revenue_ars
    or f.revenue_ars <> m.revenue_ars
    or f.revenue_ars <> c.revenue_ars
    or f.revenue_usd <> d.revenue_usd
    or f.revenue_usd <> m.revenue_usd
    or f.revenue_usd <> c.revenue_usd

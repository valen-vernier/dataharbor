{{ config(
    materialized='table',
    tags=['marts'],
    post_hook=[
        "drop index if exists {{ this.schema }}.mart_product_margin_product_month_idx",
        "create index mart_product_margin_product_month_idx on {{ this }} (product_id, month_yyyymm)"
    ]
) }}

with product_sales as (

    select
        p.product_id,
        d.month_yyyymm,
        d.year,
        d.month,
        d.month_name,
        count(distinct f.order_id) as order_count,
        sum(f.quantity) as units,
        round(sum(f.amount_ars), 2) as revenue,
        round(sum(f.cost_amount), 2) as cost,
        round(sum(f.margin_amount), 2) as margin
    from {{ ref('fact_sales') }} as f
    inner join {{ ref('dim_product') }} as p
        on f.product_sk = p.product_sk
    inner join {{ ref('dim_date') }} as d
        on f.date_sk = d.date_sk
    where p.product_id <> 'UNKNOWN'
    group by
        p.product_id,
        d.month_yyyymm,
        d.year,
        d.month,
        d.month_name

),

current_products as (

    select
        product_id,
        product_name,
        category
    from {{ ref('dim_product') }}
    where is_current and product_id <> 'UNKNOWN'

),

final as (

    select
        ps.product_id,
        cp.product_name,
        cp.category,
        ps.month_yyyymm,
        ps.year,
        ps.month,
        ps.month_name,
        ps.order_count,
        ps.units,
        ps.revenue,
        ps.cost,
        ps.margin,
        round(ps.margin / nullif(ps.revenue, 0), 4) as margin_pct,
        round(ps.cost / nullif(ps.units, 0), 2) as avg_unit_cost
    from product_sales as ps
    left join current_products as cp
        on ps.product_id = cp.product_id

)

select * from final

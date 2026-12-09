{{ config(
    materialized='table',
    tags=['marts'],
    post_hook=[
        "drop index if exists {{ this.schema }}.mart_sales_daily_store_order_date_idx",
        "create index mart_sales_daily_store_order_date_idx on {{ this }} (store_id, order_date)"
    ]
) }}

with sales as (

    select
        f.date_sk,
        f.order_date,
        f.store_sk,
        f.order_id,
        f.quantity,
        f.gross_amount,
        f.fx_rate_to_ars,
        f.margin_amount,
        f.amount_ars,
        f.amount_usd
    from {{ ref('fact_sales') }} as f

),

daily as (

    select
        s.date_sk,
        s.order_date,
        s.store_sk,
        count(distinct s.order_id) as order_count,
        count(*) as order_line_count,
        sum(s.quantity) as units,
        round(sum(s.gross_amount * s.fx_rate_to_ars), 2) as gross_revenue,
        round(sum(s.amount_ars), 2) as revenue,
        round(sum(s.margin_amount), 2) as margin,
        round(sum(s.amount_ars), 2) as revenue_ars,
        round(sum(s.amount_usd), 2) as revenue_usd
    from sales as s
    group by s.date_sk, s.order_date, s.store_sk

),

final as (

    select
        d.full_date,
        a.order_date,
        a.date_sk,
        a.store_sk,
        st.store_id,
        st.store_name,
        st.city,
        st.province,
        a.order_count,
        a.order_line_count,
        a.units,
        a.gross_revenue,
        a.revenue,
        a.margin,
        round(a.margin / nullif(a.revenue, 0), 4) as margin_pct,
        a.revenue_ars,
        a.revenue_usd
    from daily as a
    inner join {{ ref('dim_date') }} as d
        on a.date_sk = d.date_sk
    inner join {{ ref('dim_store') }} as st
        on a.store_sk = st.store_sk

)

select * from final

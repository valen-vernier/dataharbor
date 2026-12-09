{{ config(
    materialized='table',
    tags=['marts'],
    post_hook=[
        "drop index if exists {{ this.schema }}.mart_sales_monthly_store_month_idx",
        "create index mart_sales_monthly_store_month_idx on {{ this }} (store_id, month_yyyymm)"
    ]
) }}

with sales as (

    select
        d.month_yyyymm,
        d.year,
        d.month,
        d.month_name,
        date_trunc('month', f.order_date)::date as month_start,
        f.store_sk,
        f.order_id,
        f.quantity,
        f.margin_amount,
        f.amount_ars,
        f.amount_usd
    from {{ ref('fact_sales') }} as f
    inner join {{ ref('dim_date') }} as d
        on f.date_sk = d.date_sk

),

monthly as (

    select
        s.month_yyyymm,
        s.year,
        s.month,
        s.month_name,
        s.month_start,
        s.store_sk,
        count(distinct s.order_id) as order_count,
        sum(s.quantity) as units,
        round(sum(s.amount_ars), 2) as revenue,
        round(sum(s.margin_amount), 2) as margin,
        round(sum(s.amount_ars), 2) as revenue_ars,
        round(sum(s.amount_usd), 2) as revenue_usd
    from sales as s
    group by
        s.month_yyyymm,
        s.year,
        s.month,
        s.month_name,
        s.month_start,
        s.store_sk

),

final as (

    select
        m.month_start,
        m.month_yyyymm,
        m.year,
        m.month,
        m.month_name,
        (m.year * 100 + m.month) as month_sort,
        m.store_sk,
        st.store_id,
        st.store_name,
        st.city,
        st.province,
        m.order_count,
        m.units,
        m.revenue,
        m.margin,
        round(m.margin / nullif(m.revenue, 0), 4) as margin_pct,
        round(m.revenue / nullif(m.order_count, 0), 2) as avg_ticket,
        m.revenue_ars,
        m.revenue_usd
    from monthly as m
    inner join {{ ref('dim_store') }} as st
        on m.store_sk = st.store_sk

)

select * from final

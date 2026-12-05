{{ config(materialized='table', tags=['marts']) }}

with sales as (

    select
        d.month_yyyymm,
        d.year,
        d.month,
        d.month_name,
        f.currency_code,
        f.order_id,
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
        count(distinct s.order_id) as order_count,
        sum(case when s.currency_code = 'ARS' then s.amount_ars else 0 end)
            as revenue_ars_denominated,
        sum(case when s.currency_code = 'USD' then s.amount_ars else 0 end)
            as revenue_usd_denominated_ars,
        sum(s.amount_ars) as revenue_ars,
        sum(s.amount_usd) as revenue_usd
    from sales as s
    group by s.month_yyyymm, s.year, s.month, s.month_name

),

final as (

    select
        m.month_yyyymm,
        m.year,
        m.month,
        m.month_name,
        m.order_count,
        round(m.revenue_ars_denominated, 2) as revenue_ars_denominated,
        round(m.revenue_usd_denominated_ars, 2) as revenue_usd_denominated_ars,
        round(m.revenue_ars, 2) as revenue_ars,
        round(m.revenue_usd, 2) as revenue_usd,
        round(m.revenue_usd_denominated_ars / nullif(m.revenue_ars, 0), 4) as usd_share
    from monthly as m

)

select * from final

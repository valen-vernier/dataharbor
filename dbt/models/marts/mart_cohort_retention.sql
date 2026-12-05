{{ config(materialized='table', tags=['marts']) }}

with sales as (

    select
        c.customer_id,
        f.order_date
    from {{ ref('fact_sales') }} as f
    inner join {{ ref('dim_customer') }} as c
        on f.customer_sk = c.customer_sk
    where c.customer_id <> 'UNKNOWN'

),

activity as (

    select distinct
        s.customer_id,
        date_trunc('month', s.order_date)::date as activity_month
    from sales as s

),

cohorts as (

    select
        a.customer_id,
        min(a.activity_month) as cohort_month
    from activity as a
    group by a.customer_id

),

cohort_sizes as (

    select
        c.cohort_month,
        count(*) as cohort_size
    from cohorts as c
    group by c.cohort_month

),

offsets as (

    select generate_series(0, {{ var('cohort_months', 12) }})::integer as month_offset

),

retained as (

    select
        co.cohort_month,
        (
            extract(year from a.activity_month)::integer * 12
            + extract(month from a.activity_month)::integer
        ) - (
            extract(year from co.cohort_month)::integer * 12
            + extract(month from co.cohort_month)::integer
        ) as month_offset,
        count(distinct a.customer_id) as retained_customers
    from activity as a
    inner join cohorts as co
        on a.customer_id = co.customer_id
    group by co.cohort_month, month_offset

),

final as (

    select
        cs.cohort_month,
        cs.cohort_size,
        o.month_offset,
        coalesce(r.retained_customers, 0) as retained_customers,
        round(
            coalesce(r.retained_customers, 0)::numeric / nullif(cs.cohort_size, 0),
            4
        ) as retention_pct
    from cohort_sizes as cs
    cross join offsets as o
    left join retained as r
        on
            cs.cohort_month = r.cohort_month
            and o.month_offset = r.month_offset

)

select * from final
order by cohort_month, month_offset

{{ config(materialized='table', tags=['marts']) }}

with sales as (

    select
        f.customer_sk,
        f.order_id,
        f.order_date,
        f.amount_ars
    from {{ ref('fact_sales') }} as f

),

customers as (

    select
        customer_sk,
        customer_id,
        customer_name,
        segment,
        city,
        province
    from {{ ref('dim_customer') }}
    where is_current and customer_id <> 'UNKNOWN'

),

reference as (

    select max(s.order_date) as reference_date
    from sales as s

),

metrics as (

    select
        c.customer_id,
        c.customer_name,
        c.segment,
        c.city,
        c.province,
        r.reference_date,
        max(s.order_date) as last_order_date,
        (r.reference_date - max(s.order_date)) as recency_days,
        count(distinct s.order_id) as frequency,
        round(sum(s.amount_ars), 2) as monetary
    from sales as s
    inner join customers as c
        on s.customer_sk = c.customer_sk
    cross join reference as r
    group by
        c.customer_id,
        c.customer_name,
        c.segment,
        c.city,
        c.province,
        r.reference_date

),

scored as (

    select
        m.customer_id,
        m.customer_name,
        m.segment,
        m.city,
        m.province,
        m.reference_date,
        m.last_order_date,
        m.recency_days,
        m.frequency,
        m.monetary,
        ntile(5) over (order by m.recency_days desc, m.customer_id asc) as recency_score,
        ntile(5) over (order by m.frequency asc, m.customer_id asc) as frequency_score,
        ntile(5) over (order by m.monetary asc, m.customer_id asc) as monetary_score
    from metrics as m

),

final as (

    select
        s.customer_id,
        s.customer_name,
        s.segment,
        s.city,
        s.province,
        s.reference_date,
        s.last_order_date,
        s.recency_days,
        s.frequency,
        s.monetary,
        s.recency_score,
        s.frequency_score,
        s.monetary_score,
        concat(s.recency_score, s.frequency_score, s.monetary_score) as rfm_cell,
        (s.recency_score + s.frequency_score + s.monetary_score) as rfm_total,
        case
            when s.recency_score >= 4 and s.frequency_score >= 4 and s.monetary_score >= 4
                then 'Campeones'
            when s.recency_score >= 3 and s.frequency_score >= 3
                then 'Leales'
            when s.recency_score >= 4 and s.frequency_score <= 2
                then 'Recién llegados'
            when s.recency_score = 3 and s.frequency_score <= 2
                then 'Prometedores'
            when s.recency_score <= 2 and s.frequency_score >= 3 and s.monetary_score >= 3
                then 'En riesgo'
            when s.recency_score <= 2 and s.frequency_score >= 2
                then 'Necesitan atención'
            when s.recency_score <= 2 and s.frequency_score <= 1
                then 'Perdidos'
            else 'Otros'
        end as segment_label
    from scored as s

)

select * from final

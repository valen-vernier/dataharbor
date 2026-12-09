{{ config(materialized='table', tags=['marts']) }}

with product_revenue as (

    select
        p.product_id,
        count(distinct f.order_id) as order_count,
        sum(f.quantity) as units,
        round(sum(f.amount_ars), 2) as revenue
    from {{ ref('fact_sales') }} as f
    inner join {{ ref('dim_product') }} as p
        on f.product_sk = p.product_sk
    where p.product_id <> 'UNKNOWN'
    group by p.product_id

),

ranked as (

    select
        pr.product_id,
        pr.order_count,
        pr.units,
        pr.revenue,
        row_number() over (order by pr.revenue desc, pr.product_id asc) as revenue_rank,
        sum(pr.revenue) over () as total_revenue,
        sum(pr.revenue) over (
            order by pr.revenue desc, pr.product_id asc
            rows between unbounded preceding and current row
        ) as cumulative_revenue,
        sum(pr.revenue) over (
            order by pr.revenue desc, pr.product_id asc
            rows between unbounded preceding and current row
        ) - pr.revenue as preceding_revenue
    from product_revenue as pr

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
        r.product_id,
        cp.product_name,
        cp.category,
        r.revenue,
        r.units,
        r.order_count,
        r.revenue_rank,
        r.total_revenue,
        round(r.revenue / nullif(r.total_revenue, 0), 4) as revenue_share,
        greatest(
            least(round(r.cumulative_revenue / nullif(r.total_revenue, 0), 4), 1),
            0
        ) as cumulative_share,
        case
            when r.preceding_revenue / nullif(r.total_revenue, 0) < 0.80 then 'A'
            when r.preceding_revenue / nullif(r.total_revenue, 0) < 0.95 then 'B'
            else 'C'
        end as abc_class
    from ranked as r
    left join current_products as cp
        on r.product_id = cp.product_id

)

select * from final

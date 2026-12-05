with fact as (

    select
        count(*) as line_count,
        sum(quantity) as units,
        round(sum(gross_amount), 2) as gross_amount,
        round(sum(net_amount), 2) as net_amount
    from {{ ref('fact_sales') }}

),

staging as (

    select
        count(*) as line_count,
        sum(quantity) as units,
        round(sum(round(quantity * unit_price, 2)), 2) as gross_amount,
        round(
            sum(round(quantity * unit_price * (1 - discount_pct / 100.0), 2)),
            2
        ) as net_amount
    from {{ ref('stg_files__orders') }}

)

select
    f.line_count as fact_lines,
    s.line_count as staging_lines,
    f.units as fact_units,
    s.units as staging_units,
    f.gross_amount as fact_gross,
    s.gross_amount as staging_gross,
    f.net_amount as fact_net,
    s.net_amount as staging_net
from fact as f
cross join staging as s
where
    f.line_count <> s.line_count
    or f.units <> s.units
    or f.gross_amount <> s.gross_amount
    or f.net_amount <> s.net_amount

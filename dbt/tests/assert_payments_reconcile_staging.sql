with fact as (

    select
        count(*) as payment_count,
        round(sum(amount), 2) as amount
    from {{ ref('fact_payments') }}

),

staging as (

    select
        count(*) as payment_count,
        round(sum(amount), 2) as amount
    from {{ ref('stg_files__payments') }}

)

select
    f.payment_count as fact_count,
    s.payment_count as staging_count,
    f.amount as fact_amount,
    s.amount as staging_amount
from fact as f
cross join staging as s
where
    f.payment_count <> s.payment_count
    or f.amount <> s.amount

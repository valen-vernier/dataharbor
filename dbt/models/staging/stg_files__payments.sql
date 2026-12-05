with source as (

    select * from {{ source('raw', 'payments') }}

),

deduped as (

    select
        *,
        row_number() over (
            partition by payment_id
            order by _loaded_at desc, _row_hash asc
        ) as row_num
    from source

)

select
    trim(payment_id) as payment_id,
    trim(order_id) as order_id,
    payment_date::date as payment_date,
    lower(trim(payment_method)) as payment_method,
    amount::numeric(14, 2) as amount,
    upper(trim(currency)) as currency_code,
    lower(trim(status)) as status
from deduped
where row_num = 1

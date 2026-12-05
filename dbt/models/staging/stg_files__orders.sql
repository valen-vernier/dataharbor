with source as (

    select * from {{ source('raw', 'orders') }}

),

deduped as (

    select
        *,
        row_number() over (
            partition by order_id, line_number
            order by _loaded_at desc, _row_hash asc
        ) as row_num
    from source

),

typed as (

    select
        trim(order_id) as order_id,
        line_number::integer as line_number,
        order_date::date as order_date,
        trim(customer_id) as customer_id,
        trim(product_id) as product_id,
        trim(store_id) as store_id,
        quantity::integer as quantity,
        unit_price::numeric(14, 2) as unit_price,
        coalesce(discount_pct, '0')::numeric(5, 2) as discount_pct,
        upper(trim(currency)) as currency_code,
        lower(trim(channel)) as channel,
        quantity::integer < 0 as is_negative_quantity
    from deduped
    where row_num = 1

)

select
    order_id,
    line_number,
    order_id || ':' || line_number as order_line_id,
    order_date,
    customer_id,
    product_id,
    store_id,
    quantity,
    unit_price,
    discount_pct,
    currency_code,
    channel,
    is_negative_quantity
from typed

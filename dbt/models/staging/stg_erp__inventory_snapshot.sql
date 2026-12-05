with source as (

    select * from {{ source('raw', 'inventory_snapshot') }}

),

deduped as (

    select
        *,
        row_number() over (
            partition by snapshot_date, store_id, product_id
            order by _loaded_at desc
        ) as row_num
    from source

)

select
    snapshot_date::date as snapshot_date,
    trim(store_id) as store_id,
    trim(product_id) as product_id,
    quantity_on_hand::integer as quantity_on_hand,
    unit_cost::numeric(14, 2) as unit_cost
from deduped
where row_num = 1

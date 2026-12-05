with source as (

    select * from {{ source('raw', 'product_catalog') }}

),

deduped as (

    select
        *,
        row_number() over (
            partition by product_id, valid_from
            order by _loaded_at desc, _row_hash asc
        ) as row_num
    from source

)

select
    trim(product_id) as product_id,
    trim(sku) as sku,
    initcap(trim(name)) as product_name,
    initcap(trim(category)) as category,
    base_price::numeric(14, 2) as base_price,
    valid_from::date as valid_from
from deduped
where row_num = 1

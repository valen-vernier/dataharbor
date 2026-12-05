with source as (

    select * from {{ source('raw', 'stores') }}

),

deduped as (

    select
        *,
        row_number() over (
            partition by store_id
            order by _loaded_at desc
        ) as row_num
    from source

)

select
    trim(store_id) as store_id,
    initcap(trim(name)) as store_name,
    initcap(trim(city)) as city,
    initcap(trim(province)) as province,
    opened_at::date as opened_at,
    coalesce(is_active::boolean, true) as is_active
from deduped
where row_num = 1

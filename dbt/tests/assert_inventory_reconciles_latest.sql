with latest_fact as (

    select
        count(*) as snapshot_rows,
        round(sum(r.inventory_value), 2) as inventory_value
    from (
        select
            f.inventory_value,
            row_number() over (
                partition by p.product_id, st.store_id
                order by f.snapshot_date desc
            ) as row_num
        from {{ ref('fact_inventory_snapshot') }} as f
        inner join {{ ref('dim_product') }} as p
            on f.product_sk = p.product_sk
        inner join {{ ref('dim_store') }} as st
            on f.store_sk = st.store_sk
        where p.product_id <> 'UNKNOWN' and st.store_id <> 'UNKNOWN'
    ) as r
    where r.row_num = 1

),

mart as (

    select
        count(*) as snapshot_rows,
        round(sum(inventory_value), 2) as inventory_value
    from {{ ref('mart_inventory') }}

)

select
    f.snapshot_rows as fact_rows,
    m.snapshot_rows as mart_rows,
    f.inventory_value as fact_inventory_value,
    m.inventory_value as mart_inventory_value
from latest_fact as f
cross join mart as m
where
    f.snapshot_rows <> m.snapshot_rows
    or f.inventory_value <> m.inventory_value

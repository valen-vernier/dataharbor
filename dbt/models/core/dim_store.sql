select
    {{ surrogate_key_int(["'store'", "store_id"]) }} as store_sk,
    store_id,
    store_name,
    city,
    province,
    opened_at,
    is_active
from {{ ref('stg_erp__stores') }}

union all

select
    -1 as store_sk,
    'UNKNOWN' as store_id,
    'Unknown Store' as store_name,
    'Unknown' as city,
    'Unknown' as province,
    null::date as opened_at,
    false as is_active

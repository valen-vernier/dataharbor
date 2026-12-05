with versions as (

    select * from {{ ref('stg_files__customers') }}

),

ordered as (

    select
        customer_id,
        customer_name,
        email,
        cuit,
        cuit_valid,
        segment,
        city,
        province,
        valid_from,
        is_duplicate_identity,
        lead(valid_from) over (
            partition by customer_id
            order by valid_from
        ) as next_valid_from
    from versions

),

scd as (

    select
        {{ surrogate_key_int(["'customer'", "customer_id", "valid_from"]) }} as customer_sk,
        customer_id,
        customer_name,
        email,
        cuit,
        cuit_valid,
        segment,
        city,
        province,
        valid_from,
        case
            when next_valid_from is null then '9999-12-31'::date
            else (next_valid_from - interval '1 day')::date
        end as valid_to,
        next_valid_from is null as is_current,
        is_duplicate_identity
    from ordered

)

select * from scd

union all

select
    -1 as customer_sk,
    'UNKNOWN' as customer_id,
    'Unknown Customer' as customer_name,
    null as email,
    null as cuit,
    false as cuit_valid,
    'Unknown' as segment,
    'Unknown' as city,
    'Unknown' as province,
    '1900-01-01'::date as valid_from,
    '9999-12-31'::date as valid_to,
    true as is_current,
    false as is_duplicate_identity

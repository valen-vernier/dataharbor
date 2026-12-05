with source as (

    select * from {{ source('raw', 'customers') }}

),

deduped as (

    select
        *,
        row_number() over (
            partition by customer_id, updated_at
            order by _loaded_at desc, _row_hash asc
        ) as row_num
    from source

),

normalized as (

    select
        trim(customer_id) as customer_id,
        initcap(regexp_replace(trim(name), '\s+', ' ', 'g')) as customer_name,
        lower(trim(email)) as email,
        nullif(regexp_replace(coalesce(cuit, ''), '\D', '', 'g'), '') as cuit,
        initcap(trim(segment)) as segment,
        initcap(trim(city)) as city,
        initcap(trim(province)) as province,
        updated_at::date as valid_from
    from deduped
    where row_num = 1

),

typed as (

    select
        *,
        {{ cuit_is_valid('cuit') }} as cuit_valid
    from normalized

),

identity as (

    select
        coalesce(cuit, email, customer_id) as identity_key,
        count(distinct customer_id) as customer_count
    from typed
    group by 1

)

select
    typed.customer_id,
    typed.customer_name,
    typed.email,
    typed.cuit,
    typed.cuit_valid,
    typed.segment,
    typed.city,
    typed.province,
    typed.valid_from,
    identity.customer_count > 1 as is_duplicate_identity
from typed
inner join identity
    on coalesce(typed.cuit, typed.email, typed.customer_id) = identity.identity_key

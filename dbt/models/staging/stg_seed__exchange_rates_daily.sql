with calendar as (

    select generate_series(
        '{{ var("date_start") }}'::date,
        '{{ var("date_end") }}'::date,
        interval '1 day'
    )::date as calendar_date

),

rates as (

    select
        date,
        currency_code,
        rate_to_ars
    from {{ ref('exchange_rates') }}

),

usd_daily as (

    select
        calendar.calendar_date,
        (
            select rates.rate_to_ars
            from rates
            where
                rates.currency_code = 'USD'
                and rates.date <= calendar.calendar_date
            order by rates.date desc
            limit 1
        ) as rate_to_ars
    from calendar

)

select
    calendar_date as date,
    'ARS' as currency_code,
    1.0::numeric(18, 6) as rate_to_ars
from calendar

union all

select
    calendar_date as date,
    'USD' as currency_code,
    rate_to_ars
from usd_daily
where rate_to_ars is not null

select
    date::date as holiday_date,
    initcap(trim(holiday_name)) as holiday_name
from {{ ref('arg_holidays') }}

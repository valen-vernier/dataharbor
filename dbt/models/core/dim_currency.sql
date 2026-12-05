select
    {{ surrogate_key_int(["currency_code"]) }} as currency_sk,
    currency_code,
    currency_name,
    symbol
from {{ ref('currencies') }}

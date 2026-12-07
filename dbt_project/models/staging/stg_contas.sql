select
    conta_id,
    cliente_id,
    tipo_conta,
    iban_mascarado,
    moeda,
    cast(data_abertura as date) as data_abertura
from {{ source('raw', 'contas') }}
